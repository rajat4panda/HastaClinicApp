-- ─────────────────────────────────────────────────────────────────────────────
--  HASTA Platform — PostgreSQL initialisation script
--  Runs once on container first start via docker-entrypoint-initdb.d/
-- ─────────────────────────────────────────────────────────────────────────────

-- Extensions (idempotent)
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

-- ── Audit trigger function ───────────────────────────────────────────────────
-- Defined in migration 032_audit_log_triggers (as ``fn_audit_row``). Not
-- created here because the trigger target (the ``audit_logs`` table) doesn't
-- exist yet at init-db time — Alembic creates it in migration 011 and the
-- triggers attach in 032. Keeping it out of init-db.sql avoids ordering
-- hazards.

-- ── HAC patient code sequence ─────────────────────────────────────────────────
-- Format: HAC-YYYY-NNNNN  (auto-incremented per year)
CREATE SEQUENCE IF NOT EXISTS hac_seq START 1 INCREMENT 1 CACHE 10;

-- Helper function to generate HAC codes
CREATE OR REPLACE FUNCTION generate_hac_code() RETURNS TEXT AS $$
BEGIN
  RETURN 'HAC-' || TO_CHAR(NOW(), 'YYYY') || '-' || LPAD(nextval('hac_seq')::TEXT, 5, '0');
END;
$$ LANGUAGE plpgsql;

-- ── Invoice number sequence ───────────────────────────────────────────────────
CREATE SEQUENCE IF NOT EXISTS invoice_seq START 1 INCREMENT 1 CACHE 10;
