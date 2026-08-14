"""Patch instructions: publish events from ``consume_session`` (P5-06).

Wires the existing ``PackageService.consume_session`` to publish:

  * ``package.session_redeemed`` — every redemption (analytics +
    future automation hooks).
  * ``package.80_used``          — only when this redemption is the
    one that first crosses 80% (P5-06 trigger).

The events were already declared in ``EventName`` (P5-01) but had no
publisher until this patch — see PR_P5_06.md for why.

Where this patch goes
---------------------
``backend/app/packages/service.py``, inside the existing
``async def consume_session(...)`` method. Two edits:

1. Capture ``sessions_used_before`` *before* the increment.
2. After the existing ``await self.repo.save(entity)``, publish the
   event(s) inside the same DB session — the publisher writes a
   ``domain_events`` row that commits with the consumption.

Why publish AFTER repo.save and BEFORE the final refresh
--------------------------------------------------------
The publisher ``publish_event`` writes the ``domain_events`` row to
the same SQLAlchemy session. If we publish *before* save, a later
``raise`` on save rolls back both — but the consumption is the
side-effect we want the event to mirror, so this ordering is right.

If we publish *after* the final refresh + return, the event row
goes into a different session/transaction and we lose atomicity.
"""

# In backend/app/packages/service.py, inside consume_session(...):
"""
    async def consume_session(
        self, patient_package_id: UUID, branch_id: UUID,
        body: PatientPackageSessionConsumeRequest,
    ) -> PatientPackageResponse:
        entity = await self.repo.get_patient_package(patient_package_id, branch_id)
        if not entity:
            raise HTTPException(status_code=404, detail='Patient package not found')
        today = body.consumedAt or date.today()
        self._refresh_status(entity, today)
        if entity.status != PackageStatus.ACTIVE:
            raise HTTPException(status_code=422,
                                detail=f'Package is not active. Current status: {entity.status.value}')
        if int(entity.sessions_remaining or 0) <= 0:
            entity.status = PackageStatus.EXHAUSTED
            raise HTTPException(status_code=422,
                                detail='No sessions remaining for this package')

        # ── P5-06: capture pre-redemption state for event publishing ─────
        sessions_used_before  = int(entity.sessions_used or 0)
        sessions_total_value  = int(entity.sessions_total or 0)

        session = PatientPackageSession(
            patient_package_id=entity.id, branch_id=branch_id,
            session_number=await self.repo.next_session_number(entity.id),
            consumed_at=today, consultation_id=body.consultationId,
            service_name=body.serviceName or entity.package.name,
            notes=body.notes,
        )
        await self.repo.create_session(session)
        entity.sessions_used = sessions_used_before + 1
        entity.sessions_remaining = max(
            sessions_total_value - entity.sessions_used, 0,
        )
        if entity.sessions_remaining <= 0:
            entity.status = PackageStatus.EXHAUSTED
        await self.repo.save(entity)

        # ── P5-06: publish events ───────────────────────────────────────
        # session_redeemed always; 80_used only on first crossing.
        from app.events import publish_event, EventName
        from app.packages.threshold import (
            crosses_upsell_threshold, percent_used,
        )
        from app.core.utils import iso_now   # if not present, use datetime.utcnow().isoformat()+'Z'

        sessions_used_after = entity.sessions_used
        await publish_event(
            self._session,
            EventName.PACKAGE_SESSION_REDEEMED,
            branch_id   = entity.branch_id,
            entity_id   = entity.id,
            entity_type = 'PatientPackage',
            payload = {
                'patient_package_id': str(entity.id),
                'package_id':         str(entity.package_id),
                'patient_id':         str(entity.patient_id),
                'branch_id':          str(entity.branch_id),
                'sessions_used':      sessions_used_after,
                'sessions_total':     sessions_total_value,
            },
        )

        if crosses_upsell_threshold(
            sessions_used_before  = sessions_used_before,
            sessions_used_after   = sessions_used_after,
            sessions_total        = sessions_total_value,
        ):
            pct = percent_used(sessions_used_after, sessions_total_value)
            await publish_event(
                self._session,
                EventName.PACKAGE_80_USED,
                branch_id   = entity.branch_id,
                entity_id   = entity.id,
                entity_type = 'PatientPackage',
                payload = {
                    'patient_package_id': str(entity.id),
                    'package_id':         str(entity.package_id),
                    'patient_id':         str(entity.patient_id),
                    'branch_id':          str(entity.branch_id),
                    'sessions_used':      sessions_used_after,
                    'sessions_total':     sessions_total_value,
                    'percent_used':       float(pct),
                },
            )

        # Existing return path — refresh and respond.
        entity = await self.repo.get_patient_package(entity.id, branch_id)
        return self._to_patient_package_response(entity)
"""

# Required imports at the top of service.py (most likely already present;
# add only the missing ones):
"""
from app.events import publish_event, EventName
from app.packages.threshold import crosses_upsell_threshold, percent_used
"""

# A note on session ownership
# ---------------------------
# ``self._session`` (the AsyncSession the service was constructed with)
# is what the publisher writes to. If your version of PackageService
# uses a different attribute name (e.g. ``self.db`` or ``self.session``),
# adjust the publish_event calls accordingly. The code above assumes
# ``self._session`` to match the convention in app/services/no_show_fee_service.py.
#
# If the service does NOT carry a session attribute, add one in the
# constructor — required for the publisher to participate in the same
# unit of work.
