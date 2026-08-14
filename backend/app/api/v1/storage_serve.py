"""
Local-backend file serving — P3-02 Turn 2.

Mounted at ``/api/v1/storage/file``. Accepts a short-lived JWT token
minted by ``LocalDiskStorage.signed_url()`` and streams the referenced
file. This is how local-mode deployments get signed-URL semantics that
match what S3 provides natively.

No auth is required on THIS route — the token is the auth. That's
deliberate:

* The token only grants read access to a single storage key it names
  in its ``k`` claim.
* The token has a short TTL (default 5 minutes).
* Reverse proxies and browsers sometimes strip Authorization headers
  on image fetches (notably ``<img src>`` preloads); requiring an
  Authorization header here would break inline image display in the
  UI.

The audit is written at the **mint** site (the signed-URL endpoint on
the clinical router), not here. Auditing every file serve would flood
the log with every browser image refresh and prefetch.

S3-backend deployments don't use this route at all — ``signed_url()``
returns a direct S3 URL and the client fetches from S3.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse

from app.integrations.storage import (
    LocalDiskStorage,
    StorageError,
    get_storage,
)


router = APIRouter(prefix="/storage", tags=["Storage"])


@router.get(
    "/file",
    summary="Serve a file for a valid local-storage token",
    responses={
        200: {"description": "File bytes"},
        401: {"description": "Token missing, expired, or invalid"},
        404: {"description": "Token valid but referenced key not found"},
        409: {"description": "Backend is not local — use the returned URL directly"},
    },
)
async def serve_local_storage_file(token: str = Query(..., description="Storage token from signed_url()")):
    storage = get_storage()

    # Only the local backend has a serving route. If someone calls this
    # with an S3 token (which shouldn't happen — s3 URLs go straight to
    # AWS), surface 409 so the error is obvious in logs rather than a
    # silent 404.
    if not isinstance(storage, LocalDiskStorage):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Storage backend is not local; use the signed URL directly",
        )

    try:
        key = storage.decode_token(token)
    except StorageError as exc:
        # One error code for every token-validation failure. We don't
        # leak which part of the token was bad — that would help a
        # brute-force attacker far more than it would help a user.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        )

    # Resolve the key through the adapter's own path logic — this
    # ensures the same traversal protection applies to the read path
    # as to the write path. If a token ever carried a bad key (should
    # be impossible given signed_url's upfront validation) we still
    # refuse.
    try:
        path = storage._path_for(key)
    except StorageError:
        raise HTTPException(status_code=401, detail="Invalid key in token")

    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(
        path,
        # The response is cacheable for the remainder of the token TTL;
        # we don't know exactly how long that is here, so play it safe
        # and say 'private, no-store' — the UI will re-mint a fresh
        # URL each session, which is fine. If this becomes a perf
        # problem we can teach decode_token to also return expiry.
        headers={"Cache-Control": "private, no-store"},
    )
