-- ============================================================================
--  HASTA — Rooms & Equipment Seed (4-room clinic layout)
-- ============================================================================
--  Seeds the 4 clinic rooms (Consultation, Skin, Dental, Hair) and equipment
--  for branch PUNE01.
--
--  Equipment is "soft-pinned" to a room via the notes column — the schema
--  has no FK from equipment → rooms. Booking staff use the notes to know
--  which room to allocate alongside the equipment.
--
--  Idempotent — safe to run multiple times.
--
--  Run:
--      docker compose exec -T postgres psql -U hasta_user -d hasta \
--          < scripts/seed_rooms_equipment.sql
-- ============================================================================

\set ON_ERROR_STOP on

BEGIN;

-- ── Resolve branch_id once ──────────────────────────────────────────────────
CREATE TEMP TABLE _br ON COMMIT DROP AS
SELECT id AS branch_id FROM branches WHERE code = 'PUNE01';

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM _br WHERE branch_id IS NOT NULL) THEN
        RAISE EXCEPTION 'Branch PUNE01 not found. Run baseline seed first.';
    END IF;
END $$;


-- ════════════════════════════════════════════════════════════════════════════
--  ROOMS (4)
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO rooms (id, branch_id, name, code, floor, capacity, is_active, notes, created_at, updated_at)
SELECT gen_random_uuid(), b.branch_id, x.name, x.code, x.floor, x.cap, true, x.notes, now(), now()
  FROM _br b,
       (VALUES
           ('Consultation Room', 'CONSULT', 'Ground', 1, 'Patient consults, intake, treatment-plan discussions'),
           ('Skin Room',         'SKIN',    'Ground', 1, 'Lasers, facials, RF microneedling, peels'),
           ('Dental Room',       'DENTAL',  'First',  1, 'Dental chair, X-ray, scaling, restorations'),
           ('Hair Room',         'HAIR',    'First',  1, 'PRP, GFC, mesotherapy, dermaroller')
       ) AS x(name, code, floor, cap, notes)
 WHERE NOT EXISTS (
     SELECT 1 FROM rooms r WHERE r.branch_id = b.branch_id AND r.code = x.code
 );


-- ════════════════════════════════════════════════════════════════════════════
--  EQUIPMENT (soft-pinned to room via notes prefix "[ROOM] ...")
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO equipment (id, branch_id, name, code, category, is_active, notes, created_at, updated_at)
SELECT gen_random_uuid(), b.branch_id, x.name, x.code, x.cat, true, x.notes, now(), now()
  FROM _br b,
       (VALUES
           -- ── Consultation Room ────────────────────────────────────────
           ('BP Monitor',                'BP-01',      'Diagnostic',    '[CONSULT] Digital BP machine'),
           ('Weighing Scale',            'SCALE-01',   'Diagnostic',    '[CONSULT] Digital scale with BMI'),
           ('Dermatoscope',              'DERM-01',    'Diagnostic',    '[CONSULT] Handheld skin-lesion scope'),

           -- ── Skin Room ────────────────────────────────────────────────
           ('Q-Switched Nd:YAG Laser',   'LASER-NDYG', 'Laser',         '[SKIN] Tattoo + pigmentation laser'),
           ('IPL Photofacial',           'IPL-01',     'Laser',         '[SKIN] Hair reduction + photofacial'),
           ('HydraFacial Machine',       'HYDRA-01',   'Aesthetic',     '[SKIN] 7-step facial system'),
           ('RF Microneedling',          'RF-MN-01',   'Aesthetic',     '[SKIN] Morpheus8-class device'),

           -- ── Dental Room ──────────────────────────────────────────────
           ('Dental Chair',              'DEN-CHAIR',  'Dental',        '[DENTAL] Hydraulic chair with suction + compressor'),
           ('Autoclave Sterilizer',      'AUTOCLV',    'Sterilization', '[DENTAL] Class B, 18-litre'),
           ('Intraoral X-Ray',           'XRAY-IO',    'Imaging',       '[DENTAL] Digital RVG sensor'),
           ('Ultrasonic Scaler',         'SCALER-01',  'Dental',        '[DENTAL] Piezo scaler with LED'),

           -- ── Hair Room ────────────────────────────────────────────────
           ('PRP Centrifuge',            'PRP-CENT',   'Lab',           '[HAIR] 8-tube benchtop centrifuge'),
           ('Mesotherapy Gun',           'MESO-GUN',   'Injection',     '[HAIR] Programmable mesogun'),
           ('GFC Treatment Kit',         'GFC-KIT',    'Lab',           '[HAIR] Growth-factor concentrate kit'),
           ('Dermaroller Set',           'DERMAROLL',  'Consumable',    '[HAIR] 0.5/1.0/1.5/2.0 mm rollers')
       ) AS x(name, code, cat, notes)
 WHERE NOT EXISTS (
     SELECT 1 FROM equipment e WHERE e.branch_id = b.branch_id AND e.code = x.code
 );


-- ── Sanity report ───────────────────────────────────────────────────────────
DO $$
DECLARE
    n_rooms int;
    n_equip int;
BEGIN
    SELECT count(*) INTO n_rooms FROM rooms     WHERE branch_id = (SELECT branch_id FROM _br);
    SELECT count(*) INTO n_equip FROM equipment WHERE branch_id = (SELECT branch_id FROM _br);
    RAISE NOTICE 'Branch PUNE01: % rooms, % equipment items', n_rooms, n_equip;
END $$;

COMMIT;
