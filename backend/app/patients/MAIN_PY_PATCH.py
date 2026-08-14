"""
HASTA — main.py patch for Step 5.

Add these lines to your existing app/main.py exactly as shown:

─── IMPORT (add after auth imports) ────────────────────────────────────────────

    from app.patients import patients_router

─── ROUTER REGISTRATION (add inside create_app() after auth router) ────────────

    app.include_router(patients_router, prefix="/api/v1")

─── Example result ─────────────────────────────────────────────────────────────

    from app.auth import auth_router
    from app.patients import patients_router           # ← NEW

    def create_app() -> FastAPI:
        app = FastAPI(
            title="HASTA Platform API",
            version="1.0.0",
            lifespan=lifespan,
        )

        app.include_router(auth_router, prefix="/api/v1")
        app.include_router(patients_router, prefix="/api/v1")   # ← NEW

        return app

─── Resulting routes ────────────────────────────────────────────────────────────

    POST   /api/v1/patients/                            Register patient
    GET    /api/v1/patients/                            List patients
    GET    /api/v1/patients/duplicate-check             Duplicate pre-check
    GET    /api/v1/patients/{patient_id}                Patient detail
    PUT    /api/v1/patients/{patient_id}                Update demographics
    POST   /api/v1/patients/{patient_id}/consent        Record consent
    PUT    /api/v1/patients/{patient_id}/medical-history Medical history
    PATCH  /api/v1/patients/{patient_id}/status         Activate / deactivate
"""
