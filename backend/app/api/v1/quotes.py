"""
Quote API endpoints — S7.

Two routers in this module:

  staff_quotes_router    — authenticated staff. Mounted at /api/v1/quotes.
  public_quotes_router   — no auth, token-based. Mounted at /api/v1/public.

Endpoints:

  STAFF
    GET    /quotes                       list with filters
    POST   /quotes                       create DRAFT
    GET    /quotes/{id}                  full detail (items + events)
    PATCH  /quotes/{id}                  update DRAFT only
    POST   /quotes/{id}/send             DRAFT → SENT (mints token, enqueues PDF + WA)
    POST   /quotes/{id}/cancel           any non-converted → CANCELLED
    GET    /quotes/{id}/share-link       returns the public URL + token
    GET    /quotes/{id}/pdf              redirects to PDF (302) or 409 if not ready
    POST   /quotes/{id}/regenerate-pdf   manual re-render trigger
    POST   /quotes/{id}/convert-to-invoice   ACCEPTED → invoice (calls InvoiceService)

  PUBLIC (no auth — by token)
    GET    /public/quotes/{token}        customer view; marks VIEWED on first read
    POST   /public/quotes/{token}/accept customer accepts
    POST   /public/quotes/{token}/decline customer declines

The public routes are token-based and rate-limited at the nginx layer +
slowapi at the app layer.
"""
# Deliberately NOT using ``from __future__ import annotations`` here:
# FastAPI + Pydantic 2.9's forward-ref resolver fails during uvicorn's
# reload-subprocess route registration if all annotations are strings,
# even when every name is correctly imported at module top. Eager
# evaluation is safe because we import schemas at module level below.
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.limiter import limiter
from app.db.models.quote import Quote, QuoteStatus
from app.db.models.user import User
from app.schemas.quote import (
    QuoteAcceptPublicIn,
    QuoteCancelIn,
    QuoteConvertIn,
    QuoteCreate,
    QuoteDeclineIn,
    QuoteDetailOut,
    QuoteLineItemOut,
    QuoteOut,
    QuotePublicOut,
    QuoteSendIn,
    QuoteShareOut,
    QuoteUpdate,
)
from app.services.quote_service import (
    QuoteCustomerNotFound,
    QuoteError,
    QuoteInvalidTransition,
    QuoteNotFound,
    QuoteService,
)

PDF_DIR = Path("/app/uploads/quotes")


# ─── Helpers ────────────────────────────────────────────────────────────────


def _require_staff(current_user: User = Depends(get_current_user)) -> User:
    if current_user is None or not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return current_user


def _map_err(exc: QuoteError) -> HTTPException:
    if isinstance(exc, QuoteNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, exc.message)
    if isinstance(exc, QuoteInvalidTransition):
        return HTTPException(status.HTTP_409_CONFLICT, exc.message)
    if isinstance(exc, QuoteCustomerNotFound):
        return HTTPException(status.HTTP_400_BAD_REQUEST, exc.message)
    return HTTPException(status.HTTP_400_BAD_REQUEST, exc.message)


def _public_base_url() -> str:
    from app.core.config import settings
    origins = settings.cors_origins
    return origins[0] if origins else "http://localhost:3000"


async def _hydrate_detail(quote: Quote, db: AsyncSession) -> QuoteDetailOut:
    """Re-load with relationships so the detail response carries items
    and events without lazy-loading surprises."""
    stmt = (
        select(Quote)
        .where(Quote.id == quote.id)
        .options(
            selectinload(Quote.items),
            selectinload(Quote.events),
        )
    )
    fresh = (await db.execute(stmt)).scalar_one()
    return QuoteDetailOut.model_validate(fresh)


# ─── Staff router ───────────────────────────────────────────────────────────


staff_quotes_router = APIRouter(prefix="/quotes", tags=["quotes"])


@staff_quotes_router.get(
    "",
    response_model=list[QuoteOut],
    summary="List quotes (filter: branch, status, patient_id, lead_id)",
)
async def list_quotes(
    branch_id:  Optional[UUID] = Query(default=None),
    status_q:   Optional[str]  = Query(default=None, alias="status"),
    patient_id: Optional[UUID] = Query(default=None),
    lead_id:    Optional[UUID] = Query(default=None),
    limit:      int = Query(default=50, ge=1, le=200),
    offset:     int = Query(default=0, ge=0),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> list[QuoteOut]:
    stmt = select(Quote).order_by(desc(Quote.created_at)).limit(limit).offset(offset)
    if branch_id  is not None: stmt = stmt.where(Quote.branch_id == branch_id)
    if patient_id is not None: stmt = stmt.where(Quote.patient_id == patient_id)
    if lead_id    is not None: stmt = stmt.where(Quote.lead_id == lead_id)
    if status_q   is not None:
        try:
            stmt = stmt.where(Quote.status == QuoteStatus(status_q))
        except ValueError:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"Invalid status — must be one of {[s.value for s in QuoteStatus]}",
            )
    rows = (await db.execute(stmt)).scalars().all()
    return [QuoteOut.model_validate(q) for q in rows]


@staff_quotes_router.post(
    "",
    response_model=QuoteDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a DRAFT quote",
)
async def create_quote(
    body: QuoteCreate,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> QuoteDetailOut:
    svc = QuoteService(db)
    # Branch is taken from the authenticated user unless they explicitly
    # pass a different one (super-admin only). For S7 we always use the
    # current user's branch — the cross-branch case is uncommon and the
    # API can be extended later.
    branch_id = current_user.branch_id
    if branch_id is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Cannot create a quote for a user with no branch assignment",
        )
    try:
        quote = await svc.create_quote(
            branch_id         = branch_id,
            title             = body.title,
            items             = [it.model_dump() for it in body.items],
            patient_id        = body.patient_id,
            lead_id           = body.lead_id,
            doctor_id         = body.doctor_id or current_user.id,
            treatment_plan_id = body.treatment_plan_id,
            notes             = body.notes,
            terms             = body.terms,
            valid_days        = body.valid_days,
            actor_user_id     = current_user.id,
            deposit_pct       = body.deposit_pct,
            allow_emi         = body.allow_emi,
        )
    except QuoteError as exc:
        raise _map_err(exc)
    return await _hydrate_detail(quote, db)


@staff_quotes_router.get(
    "/{quote_id}",
    response_model=QuoteDetailOut,
    summary="Quote detail with line items and event timeline",
)
async def get_quote(
    quote_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> QuoteDetailOut:
    stmt = (
        select(Quote)
        .where(Quote.id == quote_id)
        .options(
            selectinload(Quote.items),
            selectinload(Quote.events),
        )
    )
    quote = (await db.execute(stmt)).scalar_one_or_none()
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    return QuoteDetailOut.model_validate(quote)


@staff_quotes_router.patch(
    "/{quote_id}",
    response_model=QuoteDetailOut,
    summary="Update a DRAFT quote (rejects any other status)",
)
async def update_quote(
    quote_id: UUID,
    body: QuoteUpdate,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> QuoteDetailOut:
    svc = QuoteService(db)
    try:
        quote = await svc.update_quote(
            quote_id,
            title        = body.title,
            notes        = body.notes,
            terms        = body.terms,
            valid_until  = body.valid_until,
            items        = ([it.model_dump() for it in body.items]
                            if body.items is not None else None),
            actor_user_id = current_user.id,
        )
    except QuoteError as exc:
        raise _map_err(exc)
    return await _hydrate_detail(quote, db)


@staff_quotes_router.post(
    "/{quote_id}/send",
    response_model=QuoteDetailOut,
    summary="DRAFT → SENT. Mints accept_token and enqueues PDF + WhatsApp.",
)
async def send_quote(
    quote_id: UUID,
    body: QuoteSendIn,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> QuoteDetailOut:
    svc = QuoteService(db)
    try:
        quote = await svc.send_quote(quote_id, actor_user_id=current_user.id)
    except QuoteError as exc:
        raise _map_err(exc)
    # Enqueue PDF generation + WhatsApp share. Both tasks are tolerant to
    # the WhatsApp arriving before the PDF — the WA task waits for it.
    # We import inside the function to keep the API module testable
    # without Celery wired up.
    from app.tasks.quote_tasks import generate_quote_pdf, send_quote_whatsapp
    generate_quote_pdf.delay(str(quote.id))
    send_quote_whatsapp.delay(str(quote.id), body.message_override)
    return await _hydrate_detail(quote, db)


@staff_quotes_router.post(
    "/{quote_id}/cancel",
    response_model=QuoteDetailOut,
    summary="Cancel a quote (any non-converted status)",
)
async def cancel_quote(
    quote_id: UUID,
    body: QuoteCancelIn,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> QuoteDetailOut:
    svc = QuoteService(db)
    try:
        quote = await svc.cancel_quote(
            quote_id,
            actor_user_id = current_user.id,
            reason        = body.reason,
        )
    except QuoteError as exc:
        raise _map_err(exc)
    return await _hydrate_detail(quote, db)


@staff_quotes_router.get(
    "/{quote_id}/share-link",
    response_model=QuoteShareOut,
    summary="Return the public accept URL + token for manual sharing",
)
async def share_link(
    quote_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> QuoteShareOut:
    quote = await db.get(Quote, quote_id)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    if not quote.accept_token:
        # Not sent yet — no token to share. Easy fix: send first.
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Quote has not been SENT yet — token will be issued on send",
        )
    return QuoteShareOut(
        accept_token = quote.accept_token,
        public_url   = f"{_public_base_url()}/quote/accept/{quote.accept_token}",
        pdf_url      = quote.pdf_url,
    )


@staff_quotes_router.get(
    "/{quote_id}/pdf",
    summary="Redirect (302) to the generated PDF; 409 if not ready",
)
async def get_quote_pdf(
    quote_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    quote = await db.get(Quote, quote_id)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    if not quote.pdf_url:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "PDF not yet generated. Try /regenerate-pdf or retry in a few seconds.",
        )
    return RedirectResponse(quote.pdf_url, status_code=status.HTTP_302_FOUND)


@staff_quotes_router.get(
    "/{quote_id}/pdf-file",
    summary="Serve the raw PDF bytes (used by the redirect target)",
    response_class=FileResponse,
    include_in_schema=False,
)
async def get_quote_pdf_file(
    quote_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    quote = await db.get(Quote, quote_id)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    path = PDF_DIR / f"{quote_id}.pdf"
    if not path.exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "PDF file not on disk")
    return FileResponse(
        str(path),
        media_type="application/pdf",
        filename=f"{quote.quote_number}.pdf",
    )


@staff_quotes_router.post(
    "/{quote_id}/regenerate-pdf",
    summary="Force re-render the PDF (e.g. after manual updates)",
)
async def regenerate_pdf(
    quote_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    quote = await db.get(Quote, quote_id)
    if quote is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quote not found")
    from app.tasks.quote_tasks import generate_quote_pdf
    generate_quote_pdf.delay(str(quote_id))
    return {"enqueued": True, "quote_id": str(quote_id)}


@staff_quotes_router.post(
    "/{quote_id}/convert-to-invoice",
    summary="Create an invoice from an ACCEPTED quote",
)
async def convert_quote_to_invoice(
    quote_id: UUID,
    body: QuoteConvertIn,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Hand-off to the InvoiceService. The payload it accepts is dict-shaped
    to keep the two services decoupled.

    Returns ``{ "quote_id", "invoice_id", "invoice_number" }``.

    NOTE: The InvoiceService creation method may require fields we don't
    have on the quote (invoiceDate, dueDate). We default both to today
    unless overridden. The InvoiceService then runs its own number-
    generation and Zoho sync.
    """
    svc = QuoteService(db)
    try:
        payload = await svc.convert_to_invoice_payload(quote_id)
    except QuoteError as exc:
        raise _map_err(exc)

    # Layer in dates supplied by the caller (or default to today).
    from datetime import date as _date
    today = _date.today().isoformat()
    payload["invoice_date"] = (body.invoice_date.isoformat()
                                if body.invoice_date else today)
    payload["due_date"]     = (body.due_date.isoformat()
                                if body.due_date else today)

    # Call into the BillingService — adapt to its real signature.
    # We use a thin wrapper rather than a hard import so a refactor of
    # BillingService.create_invoice doesn't break this endpoint silently.
    from app.billing.service import BillingService
    billing = BillingService(db)
    try:
        from app.billing.schemas import (
            CreateInvoiceRequest,
            InvoiceItemRequest,
        )
        req = CreateInvoiceRequest(
            patientId        = UUID(payload["patient_id"]),
            doctorId         = UUID(payload["doctor_id"]) if payload["doctor_id"] else None,
            treatmentPlanId  = UUID(payload["treatment_plan_id"]) if payload["treatment_plan_id"] else None,
            invoiceDate      = payload["invoice_date"],
            dueDate          = payload["due_date"],
            notes            = payload["notes"],
            termsConditions  = payload["terms_conditions"],
            items = [
                InvoiceItemRequest(
                    description = it["description"],
                    quantity    = it["quantity"],
                    unitPrice   = it["unitPrice"],
                    discountPct = it["discountPct"],
                    gstPct      = it["gstPct"],
                    hsnSac      = it["hsnSac"],
                )
                for it in payload["items"]
            ],
        )
        invoice = await billing.create_invoice(req, branch_id=UUID(payload["branch_id"]))
    except Exception as exc:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            f"Failed to create invoice from quote: {exc}",
        )

    # Update the quote with the back-link.
    await svc.mark_converted(quote_id, UUID(invoice.id),
                              actor_user_id=current_user.id)

    return {
        "quote_id":       str(quote_id),
        "invoice_id":     invoice.id,
        "invoice_number": invoice.invoiceNumber,
    }


# ─── Public router (no auth, token-based) ───────────────────────────────────


public_quotes_router = APIRouter(prefix="/public", tags=["public-quotes"])


def _public_quote_to_out(quote: Quote, branch_name: str,
                          customer_name: str | None) -> QuotePublicOut:
    return QuotePublicOut(
        quote_number    = quote.quote_number,
        title           = quote.title,
        notes           = quote.notes,
        terms           = quote.terms,
        status          = quote.status.value,
        subtotal        = quote.subtotal,
        discount_amount = quote.discount_amount,
        tax_amount      = quote.tax_amount,
        total           = quote.total,
        currency        = quote.currency,
        valid_until     = quote.valid_until,
        items = [QuoteLineItemOut.model_validate(it) for it in quote.items],
        clinic_name     = branch_name,
        customer_name   = customer_name,
        deposit_pct          = quote.deposit_pct,
        deposit_amount       = quote.deposit_amount,
        deposit_collected_at = quote.deposit_collected_at,
        paid_at              = quote.paid_at,
        allow_emi            = bool(quote.allow_emi),
    )


async def _resolve_friendly(quote: Quote, db: AsyncSession) -> tuple[str, str | None]:
    from app.db.models.branch import Branch
    from app.db.models.lead import Lead
    from app.db.models.patient import Patient
    branch = await db.get(Branch, quote.branch_id)
    branch_name = branch.name if branch else "HASTA"
    customer_name = None
    if quote.patient_id:
        p = await db.get(Patient, quote.patient_id)
        if p:
            customer_name = f"{p.first_name} {p.last_name}".strip()
    if not customer_name and quote.lead_id:
        le = await db.get(Lead, quote.lead_id)
        if le:
            customer_name = le.full_name
    return branch_name, customer_name


@public_quotes_router.get(
    "/quotes/{token}",
    response_model=QuotePublicOut,
    summary="Customer-side view of a quote. Marks VIEWED on first read.",
)
@limiter.limit("60/minute")
async def public_view_quote(
    request: Request,
    token: str,
    db: AsyncSession = Depends(get_db),
) -> QuotePublicOut:
    svc = QuoteService(db)
    try:
        quote = await svc.public_view(token)
    except QuoteError as exc:
        raise _map_err(exc)
    branch_name, customer_name = await _resolve_friendly(quote, db)
    return _public_quote_to_out(quote, branch_name, customer_name)


@public_quotes_router.post(
    "/quotes/{token}/accept",
    response_model=QuotePublicOut,
    summary="Customer accepts the quote",
)
@limiter.limit("10/minute")
async def public_accept_quote(
    request: Request,
    token: str,
    body: QuoteAcceptPublicIn,
    db: AsyncSession = Depends(get_db),
) -> QuotePublicOut:
    svc = QuoteService(db)
    try:
        quote = await svc.public_accept(token, customer_note=body.customer_note)
    except QuoteError as exc:
        raise _map_err(exc)
    branch_name, customer_name = await _resolve_friendly(quote, db)
    return _public_quote_to_out(quote, branch_name, customer_name)


@public_quotes_router.post(
    "/quotes/{token}/decline",
    response_model=QuotePublicOut,
    summary="Customer declines the quote",
)
@limiter.limit("10/minute")
async def public_decline_quote(
    request: Request,
    token: str,
    body: QuoteDeclineIn,
    db: AsyncSession = Depends(get_db),
) -> QuotePublicOut:
    svc = QuoteService(db)
    try:
        quote = await svc.public_decline(token, reason=body.reason)
    except QuoteError as exc:
        raise _map_err(exc)
    branch_name, customer_name = await _resolve_friendly(quote, db)
    return _public_quote_to_out(quote, branch_name, customer_name)


# ─── S8: Public payment endpoints ──────────────────────────────────────────


@public_quotes_router.get(
    "/quotes/{token}/emi-options",
    summary="EMI plan options available for this quote's total or deposit",
)
@limiter.limit("60/minute")
async def public_emi_options(
    request: Request,
    token: str,
    scope: str = "full",     # "full" or "deposit"
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Returns the list of EMI plans the customer can choose from for the
    given payment scope. Pure read; doesn't mint an order.

    ``scope=full``     → check eligibility against quote.total
    ``scope=deposit``  → check eligibility against quote.deposit_amount

    Returns an empty list if EMI is not allowed for this quote, the
    adapter is disabled, or no provider has plans for the amount.
    """
    from app.integrations.emi_affordability import default_emi_adapter

    svc = QuoteService(db)
    try:
        quote = await svc._get_by_token(token)
    except QuoteError as exc:
        raise _map_err(exc)

    if not quote.allow_emi:
        return {"enabled": False, "reason": "emi_not_allowed_on_quote", "options": []}
    if not default_emi_adapter.enabled:
        return {"enabled": False, "reason": "emi_disabled_globally",  "options": []}

    if scope == "deposit":
        if quote.deposit_amount is None:
            return {"enabled": False, "reason": "no_deposit_configured", "options": []}
        amount = quote.deposit_amount
    else:
        amount = quote.total

    options = default_emi_adapter.check_eligibility(amount)
    return {
        "enabled": True,
        "scope":   scope,
        "amount":  str(amount),
        "options": [o.as_dict() for o in options],
    }


@public_quotes_router.post(
    "/quotes/{token}/pay-intent",
    summary="Mint a Razorpay order for the quote (deposit, full, or EMI)",
)
@limiter.limit("10/minute")
async def public_quote_pay_intent(
    request: Request,
    token: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Create a PaymentIntent for the quote and return the Razorpay order
    metadata the Checkout widget needs. Idempotent by idempotency_key
    (the frontend sends the same key on retry).

    Body shape:
        {
          "scope":           "full" | "deposit",
          "is_emi":          bool,                # optional
          "emi_plan_id":     str | null,          # required if is_emi
          "idempotency_key": str | null,
        }

    The customer's choice of EMI plan is verified server-side against
    the same fixture catalogue used by /emi-options. Tampering with the
    plan_id in the request body is rejected.

    The order amount is *exactly* the quote's deposit_amount or total —
    EMI interest is charged by the bank to the customer's card, not
    added to the merchant's order amount.
    """
    from app.core.config import settings
    from app.db.models.payment_intent import PaymentIntentPurpose
    from app.integrations.emi_affordability import default_emi_adapter
    from app.services.payment_intent_service import PaymentIntentService

    scope = (body.get("scope") or "full").lower()
    if scope not in ("full", "deposit"):
        raise HTTPException(400, "scope must be 'full' or 'deposit'")
    is_emi = bool(body.get("is_emi"))
    emi_plan_id = body.get("emi_plan_id")
    idempotency_key = body.get("idempotency_key")

    svc = QuoteService(db)
    try:
        quote = await svc._get_by_token(token)
    except QuoteError as exc:
        raise _map_err(exc)

    # ── Guards ──────────────────────────────────────────────────────────────
    # Must be in a state where payment is meaningful: SENT / VIEWED /
    # ACCEPTED. Terminal states block.
    blocked = (QuoteStatus.DECLINED, QuoteStatus.EXPIRED, QuoteStatus.CANCELLED)
    if quote.status in blocked:
        raise HTTPException(409, f"Quote is {quote.status.value}; payment not possible")
    # DRAFT shouldn't have a token, but guard anyway.
    if quote.status == QuoteStatus.DRAFT:
        raise HTTPException(409, "Quote is DRAFT")
    # If already fully paid, refuse.
    if quote.paid_at is not None:
        raise HTTPException(409, "Quote has already been paid in full")
    # If deposit already collected and scope is deposit, refuse.
    if scope == "deposit" and quote.deposit_collected_at is not None:
        raise HTTPException(409, "Deposit has already been collected")

    # ── Resolve amount ──────────────────────────────────────────────────────
    if scope == "full":
        amount  = quote.total
        purpose = PaymentIntentPurpose.QUOTE_FULL
    else:
        if quote.deposit_amount is None:
            raise HTTPException(400, "Quote has no deposit configured")
        amount  = quote.deposit_amount
        purpose = PaymentIntentPurpose.QUOTE_DEPOSIT

    # ── EMI plan verification (anti-tamper) ─────────────────────────────────
    emi_tenure  = None
    emi_monthly = None
    if is_emi:
        if not quote.allow_emi:
            raise HTTPException(403, "EMI not allowed on this quote")
        if not default_emi_adapter.enabled:
            raise HTTPException(503, "EMI temporarily unavailable")
        if not emi_plan_id:
            raise HTTPException(400, "emi_plan_id required when is_emi=true")
        verified = default_emi_adapter.find_plan(emi_plan_id, amount)
        if verified is None:
            raise HTTPException(
                400,
                f"EMI plan {emi_plan_id} not eligible for ₹{amount}",
            )
        emi_tenure  = verified.tenure_months
        emi_monthly = verified.monthly_amount

    # ── Patient context for the intent ──────────────────────────────────────
    pi_svc = PaymentIntentService(db)
    receipt = f"qt-{quote.quote_number}-{scope}"
    try:
        intent = await pi_svc.create_for_quote(
            branch_id          = quote.branch_id,
            quote_id           = quote.id,
            customer_id        = None,
            patient_id         = quote.patient_id,
            amount             = amount,
            purpose            = purpose,
            receipt            = receipt,
            idempotency_key    = idempotency_key,
            is_emi             = is_emi,
            emi_tenure_months  = emi_tenure,
            emi_monthly_amount = emi_monthly,
            emi_provider_plan_id = emi_plan_id if is_emi else None,
        )
    except Exception as exc:
        raise HTTPException(500, f"Failed to create payment intent: {exc}")
    await db.commit()

    return {
        "intent_id":         str(intent.id),
        "razorpay_order_id": intent.gateway_order_id,
        "razorpay_key_id":   settings.RAZORPAY_KEY_ID,
        "amount":            str(intent.amount),
        "amount_paise":      intent.amount_paise,
        "currency":          intent.currency,
        "purpose":           intent.purpose.value,
        "is_emi":            intent.is_emi,
        "emi_tenure_months": intent.emi_tenure_months,
        "emi_monthly_amount": (
            str(intent.emi_monthly_amount)
            if intent.emi_monthly_amount is not None else None
        ),
        "emi_provider_plan_id": intent.emi_provider_plan_id,
    }
