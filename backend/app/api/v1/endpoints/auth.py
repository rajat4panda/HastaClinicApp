"""
Backward-compatible re-export.
The canonical auth router lives at app.api.v1.auth.
This file exists because the Step-1 router.py imports from here.
"""
from app.api.v1.auth import router  # noqa: F401
