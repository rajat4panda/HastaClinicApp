-- ============================================================================
--  HASTA — Comprehensive Demo Data Seed
-- ============================================================================
--  Populates every user-facing module with realistic demo data so every screen
--  in the staff app and customer app has something to render.
--
--  Idempotent — every insert is guarded, safe to run more than once.
--  Prerequisite: migrations 012 and 016 have already seeded the baseline
--  (branch MAIN01 + super-admin + demo staff). This is auto-true right after
--  `docker compose up` on a fresh DB.
--
--  Run from PowerShell (project root):
--      Get-Content scripts\seed_demo_data.sql -Raw `
--          | docker compose exec -T postgres psql -U hasta_user -d hasta
--  Or from bash:
--      docker compose exec -T postgres psql -U hasta_user -d hasta \
--          < scripts/seed_demo_data.sql
-- ============================================================================

\set ON_ERROR_STOP on

BEGIN;

-- ── Reference IDs (resolved once, reused throughout) ────────────────────────
CREATE TEMP TABLE _seed_refs ON COMMIT DROP AS
SELECT
    (SELECT id FROM branches WHERE code = 'MAIN01')                    AS branch_id,
    (SELECT id FROM users    WHERE email = 'admin@hasta.in')           AS admin_id,
    (SELECT id FROM users    WHERE email = 'doctor.dental@hasta.in')   AS dental_doc_id,
    (SELECT id FROM users    WHERE email = 'doctor.skin@hasta.in')     AS skin_doc_id,
    (SELECT id FROM users    WHERE email = 'frontdesk@hasta.in')       AS frontdesk_id,
    (SELECT id FROM users    WHERE email = 'cashier@hasta.in')         AS cashier_id;

DO $$
DECLARE missing text;
BEGIN
    SELECT string_agg(col, ', ')
      INTO missing
      FROM (
        SELECT 'branch MAIN01'               AS col FROM _seed_refs WHERE branch_id      IS NULL
        UNION ALL SELECT 'admin@hasta.in'          FROM _seed_refs WHERE admin_id       IS NULL
        UNION ALL SELECT 'doctor.dental@hasta.in'  FROM _seed_refs WHERE dental_doc_id  IS NULL
        UNION ALL SELECT 'doctor.skin@hasta.in'    FROM _seed_refs WHERE skin_doc_id    IS NULL
        UNION ALL SELECT 'frontdesk@hasta.in'      FROM _seed_refs WHERE frontdesk_id   IS NULL
        UNION ALL SELECT 'cashier@hasta.in'        FROM _seed_refs WHERE cashier_id     IS NULL
      ) x;
    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'Baseline seed missing: %. Run `docker compose up` first.', missing;
    END IF;
END $$;


-- ════════════════════════════════════════════════════════════════════════════
--  1. SERVICE CATEGORIES + SERVICES
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO service_categories (id, branch_id, name, description, sort_order, is_active, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, c.name, c.description, c.sort_order, true, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('Skin',     'Facials, peels, laser, pigmentation, anti-ageing',     1),
           ('Hair',     'Hair fall, PRP, transplants, scalp care',                2),
           ('Dental',   'Cleanings, implants, orthodontics, cosmetic dentistry',  3),
           ('Wellness', 'IV drips, detox, weight management, general care',      4)
       ) AS c(name, description, sort_order)
 WHERE NOT EXISTS (SELECT 1 FROM service_categories sc WHERE sc.branch_id = r.branch_id AND sc.name = c.name);

INSERT INTO services (
    id, branch_id, category_id, name, short_description, description,
    price, duration_minutes, gst_rate,
    preparation_notes, aftercare_notes,
    sort_order, is_active, is_bookable_online,
    deposit_type, deposit_value, created_at, updated_at
)
SELECT
    gen_random_uuid(), r.branch_id,
    (SELECT id FROM service_categories WHERE branch_id = r.branch_id AND name = s.category),
    s.name, s.short_desc, s.long_desc,
    s.price, s.duration, 18.00,
    s.prep, s.aftercare,
    s.sort_order, true, true,
    s.deposit_type::service_deposit_type, s.deposit_value,
    now(), now()
  FROM _seed_refs r,
       (VALUES
           ('Skin',     'HydraFacial',                   'Deep-clean hydrating facial',              'Multi-step facial: cleanse, exfoliate, extract, hydrate. Great for dullness and congestion.',  3500.00,  60,  'Avoid retinol 48 hours before.',                          'No makeup for 6 hours. SPF 50 daily.',                 1, 'NONE',    0),
           ('Skin',     'Chemical Peel — Glycolic',      'Brightening peel for pigmentation',        'Glycolic peel to even tone and improve texture. 4–6 sessions recommended.',                    2800.00,  45,  'No waxing or shaving 3 days prior.',                      'Avoid sun for 72 hours. Moisturise every 4 hours.',    2, 'NONE',    0),
           ('Skin',     'Laser Hair Removal — Full Face','Long-term hair reduction',                 'Diode laser, 6-session package recommended. Safe for Indian skin.',                            4500.00,  30,  'Shave the area 12 hours before. Do not wax.',             'Ice packs on redness. No hot showers for 24 hours.',   3, 'FIXED',   500),
           ('Skin',     'Anti-Ageing Botox Consultation','One-on-one assessment & plan',             'Doctor consultation, area mapping, and treatment plan. Botox not included.',                   1500.00,  30,  'No specific preparation.',                                '—',                                                    4, 'NONE',    0),
           ('Hair',     'PRP Hair Therapy',              'Platelet-rich plasma scalp therapy',       'Blood draw, centrifuge, scalp injection. 3 sessions at 4-week intervals.',                     6000.00,  75,  'Eat before appointment. No caffeine 4 hours prior.',     'No shampoo for 24 hours. Avoid gym 48 hours.',         1, 'PERCENT', 25),
           ('Hair',     'Hair Loss Consultation',        'Trichology consultation + scalp scan',     'Scalp analysis, blood panel review, personalised plan.',                                       1200.00,  45,  'Bring recent blood reports if available.',                '—',                                                    2, 'NONE',    0),
           ('Dental',   'Dental Cleaning & Polish',      'Scaling, root planing, polish',            'Ultrasonic scaling and polish. Plaque and tartar removal.',                                    1800.00,  45,  'Brush and floss as normal.',                              'Avoid staining foods for 6 hours.',                    1, 'NONE',    0),
           ('Dental',   'Root Canal Treatment',          'Endodontic therapy',                       'Single-visit RCT for most cases. Multi-visit for complex molars.',                             5500.00,  90,  'Eat a small meal 1 hour before.',                         'Soft diet for 48 hours. Painkillers as prescribed.',   2, 'FIXED',   1000),
           ('Wellness', 'IV Glutathione Drip',           'Antioxidant + skin-brightening infusion',  '600mg glutathione IV push with vitamin C. Single session every 2–4 weeks.',                    4800.00,  60,  'Stay hydrated. Eat a small meal before.',                 'Drink 2L water over next 24 hours.',                   1, 'FIXED',   1000),
           ('Wellness', 'Weight Management — Intro',     'Body composition + diet consultation',     'InBody scan, dietitian review, 4-week plan. Does not include supplements.',                    2200.00,  60,  'Fast for 4 hours prior for accurate scan.',               'Log meals in the app daily for first week.',           2, 'NONE',    0)
       ) AS s(category, name, short_desc, long_desc, price, duration, prep, aftercare, sort_order, deposit_type, deposit_value)
 WHERE NOT EXISTS (SELECT 1 FROM services sv WHERE sv.branch_id = r.branch_id AND sv.name = s.name);


-- ════════════════════════════════════════════════════════════════════════════
--  2. PATIENTS
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO patients (
    id, branch_id, hac_code,
    first_name, last_name, dob, gender,
    phone, email, address,
    medical_history,
    is_active, created_by, created_at, updated_at
)
SELECT
    gen_random_uuid(), r.branch_id, p.hac_code,
    p.first_name, p.last_name, p.dob::date, p.gender,
    p.phone, p.email, p.address,
    p.medical_history::jsonb,
    true, r.frontdesk_id, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('HAC-2026-00001', 'Priya',   'Sharma',    '1992-03-14', 'FEMALE', '9876500001', 'priya.sharma@example.in', 'Flat 12, Koregaon Park, Pune',  '{"allergies":["sulfa drugs"],"conditions":[],"medications":[],"surgical_history":[],"notes":"Prefers afternoon slots."}'),
           ('HAC-2026-00002', 'Rahul',   'Deshpande', '1988-11-02', 'MALE',   '9876500002', 'rahul.d@example.in',      'B-402, Baner Road, Pune',        '{"allergies":[],"conditions":["mild hypertension"],"medications":["telmisartan 40mg"],"surgical_history":[],"notes":""}'),
           ('HAC-2026-00003', 'Aisha',   'Patel',     '1995-07-21', 'FEMALE', '9876500003', 'aisha.patel@example.in',  'Row House 8, Aundh, Pune',       '{"allergies":[],"conditions":[],"medications":[],"surgical_history":["appendectomy 2015"],"notes":""}'),
           ('HAC-2026-00004', 'Vikram',  'Iyer',      '1979-01-30', 'MALE',   '9876500004', 'vikram.iyer@example.in',  '21 Sahakar Nagar, Pune',         '{"allergies":[],"conditions":["diabetes type 2"],"medications":["metformin 500mg bd"],"surgical_history":[],"notes":"Diet-controlled since 2020."}'),
           ('HAC-2026-00005', 'Neha',    'Kulkarni',  '2000-09-12', 'FEMALE', '9876500005', 'neha.k@example.in',       'Flat 7, Kothrud, Pune',          '{"allergies":["latex"],"conditions":[],"medications":[],"surgical_history":[],"notes":""}'),
           ('HAC-2026-00006', 'Arjun',   'Rao',       '1985-06-05', 'MALE',   '9876500006', 'arjun.rao@example.in',    '3 Lane 6, Kalyani Nagar, Pune',  '{"allergies":[],"conditions":[],"medications":[],"surgical_history":[],"notes":"Referred by Dr. Mehra."}'),
           ('HAC-2026-00007', 'Meera',   'Joshi',     '1990-12-28', 'FEMALE', '9876500007', 'meera.j@example.in',      'Villa 22, Wakad, Pune',          '{"allergies":[],"conditions":[],"medications":[],"surgical_history":[],"notes":""}'),
           ('HAC-2026-00008', 'Karan',   'Singh',     '1998-04-17', 'MALE',   '9876500008', 'karan.s@example.in',      'Flat 5, Viman Nagar, Pune',      '{"allergies":[],"conditions":[],"medications":[],"surgical_history":[],"notes":""}')
       ) AS p(hac_code, first_name, last_name, dob, gender, phone, email, address, medical_history)
 WHERE NOT EXISTS (SELECT 1 FROM patients pt WHERE pt.hac_code = p.hac_code);


-- ════════════════════════════════════════════════════════════════════════════
--  3. CUSTOMERS + CUSTOMER↔PATIENT LINKS
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO customers (id, phone, country_code, full_name, email, is_active, is_verified, created_at, updated_at)
SELECT gen_random_uuid(), c.phone, '+91', c.full_name, c.email, true, c.is_verified, now(), now()
  FROM (VALUES
      ('9876500001', 'Priya Sharma',    'priya.sharma@example.in', true),
      ('9876500002', 'Rahul Deshpande', 'rahul.d@example.in',      false)
  ) AS c(phone, full_name, email, is_verified)
 WHERE NOT EXISTS (SELECT 1 FROM customers WHERE phone = c.phone);

INSERT INTO customer_patients (customer_id, patient_id, link_source, linked_at)
SELECT c.id, pt.id, 'phone_backfill', now()
  FROM customers c
  JOIN patients  pt ON pt.phone = c.phone
 WHERE NOT EXISTS (
     SELECT 1 FROM customer_patients cp
      WHERE cp.customer_id = c.id AND cp.patient_id = pt.id
 );


-- ════════════════════════════════════════════════════════════════════════════
--  4. APPOINTMENTS
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO appointments (
    id, branch_id, patient_id, doctor_id,
    appointment_date, start_time, end_time, duration_minutes,
    treatment_type, department,
    channel, status,
    deposit_amount, deposit_paid,
    created_at, updated_at
)
SELECT
    gen_random_uuid(), r.branch_id,
    (SELECT id FROM patients WHERE hac_code = a.hac_code),
    CASE a.doctor_key WHEN 'dental' THEN r.dental_doc_id WHEN 'skin' THEN r.skin_doc_id END,
    a.appt_date::date, a.start_time::time, a.end_time::time, a.duration,
    a.treatment, a.department,
    a.channel::booking_channel_enum, a.status::appointment_status_enum,
    a.deposit_amount, a.deposit_paid,
    now(), now()
  FROM _seed_refs r,
       (VALUES
           ('HAC-2026-00001', 'skin',   (CURRENT_DATE - INTERVAL  '7 days')::text, '10:00', '11:00', 60, 'HydraFacial',                    'Skin',     'WALK_IN',  'COMPLETED',    0,    false),
           ('HAC-2026-00002', 'skin',   (CURRENT_DATE - INTERVAL '14 days')::text, '11:30', '12:15', 45, 'Chemical Peel — Glycolic',       'Skin',     'WEB',      'COMPLETED',    0,    false),
           ('HAC-2026-00004', 'skin',   (CURRENT_DATE - INTERVAL  '3 days')::text, '16:00', '16:30', 30, 'Anti-Ageing Botox Consultation', 'Skin',     'WALK_IN',  'COMPLETED',    0,    false),
           ('HAC-2026-00007', 'dental', (CURRENT_DATE - INTERVAL  '5 days')::text, '14:00', '14:45', 45, 'Dental Cleaning & Polish',       'Dental',   'WHATSAPP', 'NO_SHOW',      0,    false),
           ('HAC-2026-00008', 'skin',   (CURRENT_DATE - INTERVAL  '2 days')::text, '10:00', '11:00', 60, 'HydraFacial',                    'Skin',     'WEB',      'CANCELLED',    0,    false),
           ('HAC-2026-00002', 'skin',    CURRENT_DATE::text,                        '15:30', '16:15', 45, 'Chemical Peel — Glycolic',       'Skin',     'WEB',      'CONFIRMED',    0,    false),
           ('HAC-2026-00006', 'dental',  CURRENT_DATE::text,                        '11:00', '12:30', 90, 'Root Canal Treatment',           'Dental',   'WALK_IN',  'CHECKED_IN',   1000, true),
           ('HAC-2026-00003', 'skin',   (CURRENT_DATE + INTERVAL  '2 days')::text, '11:00', '11:30', 30, 'Laser Hair Removal — Full Face', 'Skin',     'WEB',      'CONFIRMED',    500,  true),
           ('HAC-2026-00005', 'dental', (CURRENT_DATE + INTERVAL  '5 days')::text, '17:00', '18:15', 75, 'PRP Hair Therapy',               'Hair',     'WHATSAPP', 'BOOKED',       1500, false),
           ('HAC-2026-00001', 'skin',   (CURRENT_DATE + INTERVAL  '9 days')::text, '09:30', '10:30', 60, 'HydraFacial',                    'Skin',     'WEB',      'CONFIRMED',    0,    false)
       ) AS a(hac_code, doctor_key, appt_date, start_time, end_time, duration, treatment, department, channel, status, deposit_amount, deposit_paid)
 WHERE NOT EXISTS (
    SELECT 1 FROM appointments ap
     WHERE ap.patient_id      = (SELECT id FROM patients WHERE hac_code = a.hac_code)
       AND ap.appointment_date = a.appt_date::date
       AND ap.start_time       = a.start_time::time
 );


-- ════════════════════════════════════════════════════════════════════════════
--  5. CLINICAL NOTES (SOAP)
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO clinical_notes (
    id, appointment_id, patient_id, doctor_id,
    subjective, objective, assessment, plan,
    prescription, follow_up_days, follow_up_date,
    before_photos, after_photos,
    created_at, updated_at
)
SELECT
    gen_random_uuid(), a.id, a.patient_id, a.doctor_id,
    n.subjective, n.objective, n.assessment, n.plan,
    n.prescription, n.follow_up_days,
    (a.appointment_date + (n.follow_up_days || ' days')::interval)::date,
    '[]'::jsonb, '[]'::jsonb,
    now(), now()
  FROM appointments a
  JOIN patients pt ON pt.id = a.patient_id
  JOIN (VALUES
      ('HAC-2026-00001', 'HydraFacial',                    'Patient reports dull, congested skin. Had a minor breakout 10 days ago.',         'Clear skin, mild comedones forehead & nose. No active inflammation.',    'Dehydrated, congested skin. Mild T-zone oiliness.',                                       'HydraFacial performed (3 steps). Vitamin C booster. Sunscreen recommendation.',                   'SPF 50 daily. Niacinamide 5% serum AM/PM.',                                          30),
      ('HAC-2026-00002', 'Chemical Peel — Glycolic',       'Follow-up for post-acne pigmentation on cheeks. No new lesions.',                 'Post-inflammatory hyperpigmentation 40% improved since last visit.',     'Responding well to glycolic peel series. Session 3 of 6.',                                'Continue glycolic 30% peel bi-weekly. Start kojic acid topical nightly.',                         'Kojic acid 2% cream — apply thin layer at night. SPF 50 AM.',                        14),
      ('HAC-2026-00004', 'Anti-Ageing Botox Consultation', 'Patient concerned about forehead lines and glabellar frown on photos.',           'Moderate dynamic rhytides forehead, glabella. Static lines minimal.',    'Good candidate for Botox 20 units forehead + 15 units glabella.',                         'Scheduled Botox administration in 7 days. Discussed aftercare and expectations.',                 '—',                                                                                  7)
  ) AS n(hac_code, treatment, subjective, objective, assessment, plan, prescription, follow_up_days)
    ON n.hac_code = pt.hac_code AND n.treatment = a.treatment_type
 WHERE a.status = 'COMPLETED'
   AND NOT EXISTS (SELECT 1 FROM clinical_notes cn WHERE cn.appointment_id = a.id);


-- ════════════════════════════════════════════════════════════════════════════
--  6. TREATMENT PLANS + ITEMS
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO treatment_plans (
    id, patient_id, doctor_id, branch_id, title, description, department,
    status, total_sessions, completed_sessions, created_at, updated_at
)
SELECT gen_random_uuid(), pt.id, r.skin_doc_id, r.branch_id,
       'Pigmentation Treatment — Glycolic Peel x 6', 'Six-session glycolic peel series with topical adjuncts.', 'Skin',
       'ACTIVE', 6, 2, now(), now()
  FROM _seed_refs r, patients pt
 WHERE pt.hac_code = 'HAC-2026-00003'
   AND NOT EXISTS (SELECT 1 FROM treatment_plans tp WHERE tp.patient_id = pt.id AND tp.title = 'Pigmentation Treatment — Glycolic Peel x 6');

INSERT INTO treatment_plan_items (plan_id, service_name, quantity, unit_price, status, session_number, notes)
SELECT tp.id, x.svc, 1, x.price, x.status, x.seq, x.note
  FROM treatment_plans tp
  JOIN patients pt ON pt.id = tp.patient_id
  JOIN (VALUES
      ('Chemical Peel — Glycolic', 2800, 'COMPLETED', 1, 'Session 1 — mild frosting, no complications.'),
      ('Chemical Peel — Glycolic', 2800, 'COMPLETED', 2, 'Session 2 — patient tolerated well.'),
      ('Chemical Peel — Glycolic', 2800, 'PENDING',   3, NULL),
      ('Chemical Peel — Glycolic', 2800, 'PENDING',   4, NULL),
      ('Chemical Peel — Glycolic', 2800, 'PENDING',   5, NULL),
      ('Chemical Peel — Glycolic', 2800, 'PENDING',   6, NULL)
  ) AS x(svc, price, status, seq, note) ON true
 WHERE pt.hac_code = 'HAC-2026-00003' AND tp.title = 'Pigmentation Treatment — Glycolic Peel x 6'
   AND NOT EXISTS (SELECT 1 FROM treatment_plan_items ti WHERE ti.plan_id = tp.id AND ti.session_number = x.seq);


-- ════════════════════════════════════════════════════════════════════════════
--  7. DENTAL COURSES + MILESTONES + SITTINGS
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO dental_courses (
    id, branch_id, patient_id, doctor_id,
    course_name, protocol_name,
    status, total_planned_sittings, completed_sittings,
    current_phase, start_date, target_end_date, next_visit_date,
    reminder_enabled, progress_notes,
    created_at, updated_at
)
SELECT gen_random_uuid(), r.branch_id, pt.id, r.dental_doc_id,
       'RCT + Crown — tooth 36', 'Single-visit RCT protocol + 2-visit crown',
       'ACTIVE'::dental_course_status_enum, 4, 1,
       'Phase 2 — Obturation & post',
       (CURRENT_DATE - INTERVAL '14 days')::date,
       (CURRENT_DATE + INTERVAL '28 days')::date,
       (CURRENT_DATE + INTERVAL  '7 days')::date,
       true, 'Patient responding well. No post-op pain after sitting 1.',
       now(), now()
  FROM _seed_refs r, patients pt
 WHERE pt.hac_code = 'HAC-2026-00006'
   AND NOT EXISTS (SELECT 1 FROM dental_courses dc WHERE dc.patient_id = pt.id AND dc.course_name = 'RCT + Crown — tooth 36');

INSERT INTO dental_course_milestones (course_id, seq_no, title, description, sitting_number, due_date, completed_at, status)
SELECT dc.id, m.seq, m.title, m.descr, m.sitting, m.due::date, m.done::date, m.status::dental_milestone_status_enum
  FROM dental_courses dc
  JOIN patients pt ON pt.id = dc.patient_id
  JOIN (VALUES
      (1, 'Access opening & pulpectomy',      'Rubber dam, access, initial debridement',  1, (CURRENT_DATE - INTERVAL '14 days')::text, (CURRENT_DATE - INTERVAL '14 days')::text, 'COMPLETED'),
      (2, 'Obturation & core build-up',       'GP obturation + composite core',            2, (CURRENT_DATE + INTERVAL  '7 days')::text, NULL::text,                                'PENDING'),
      (3, 'Crown preparation & impression',   'Full-coverage zirconia crown prep',         3, (CURRENT_DATE + INTERVAL '14 days')::text, NULL::text,                                'PENDING'),
      (4, 'Crown cementation',                'Final cementation + bite adjustment',       4, (CURRENT_DATE + INTERVAL '28 days')::text, NULL::text,                                'PENDING')
  ) AS m(seq, title, descr, sitting, due, done, status) ON true
 WHERE pt.hac_code = 'HAC-2026-00006' AND dc.course_name = 'RCT + Crown — tooth 36'
   AND NOT EXISTS (SELECT 1 FROM dental_course_milestones mi WHERE mi.course_id = dc.id AND mi.seq_no = m.seq);

INSERT INTO dental_sittings (
    id, patient_id, treatment_plan_id, doctor_id, branch_id,
    sitting_number, sitting_date, duration_mins, status,
    chief_complaint, procedure, material_used, clinical_notes, next_sitting_notes,
    tooth_numbers, x_ray_urls,
    created_at, updated_at
)
SELECT
    gen_random_uuid(), pt.id, NULL, r.dental_doc_id, r.branch_id,
    1, (CURRENT_DATE - INTERVAL '14 days')::date, 90, 'COMPLETED',
    'Severe pain on lower-left molar for 5 days. Sensitivity to hot and cold.',
    'Access opening, pulpectomy, canal shaping (three canals MB, ML, D). Calcium hydroxide dressing.',
    'Calcium hydroxide, zinc-oxide eugenol temporary',
    'Rubber dam isolation. All three canals negotiated to WL. Apical patency achieved.',
    'Return in 2 weeks for obturation. Analgesics prescribed. Soft diet 48h.',
    '["36"]'::jsonb, '[]'::jsonb,
    now(), now()
  FROM _seed_refs r, patients pt
 WHERE pt.hac_code = 'HAC-2026-00006'
   AND NOT EXISTS (SELECT 1 FROM dental_sittings ds WHERE ds.patient_id = pt.id AND ds.sitting_number = 1);


-- ════════════════════════════════════════════════════════════════════════════
--  8. PACKAGES (catalogue) + PACKAGE ITEMS
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO packages (id, branch_id, name, description, category, total_sessions, validity_days, price, gst_rate, is_active, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, p.name, p.description, p.category::package_category_enum, p.total, p.validity, p.price, 18.00, true, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('Laser Hair Removal — Full Face (6 sessions)', '6-session laser package at 10% discount vs pay-as-you-go', 'SKIN',    6, 365, 24300),
           ('Glow & Brighten (3 HydraFacials)',            'Three HydraFacial sessions. Valid 90 days.',                'SKIN',    3,  90,  9450),
           ('PRP Hair Restoration (3 sessions)',           'Three PRP scalp sessions spaced 4 weeks apart.',            'HAIR',    3, 180, 16200),
           ('Dental Maintenance (2 cleanings/year)',       'Twice-yearly scaling and polish — valid 12 months.',        'DENTAL',  2, 365,  3200),
           ('Wellness Boost (4 IV drips)',                 'Four glutathione + vitamin drips. Valid 180 days.',         'WELLNESS',4, 180, 17280)
       ) AS p(name, description, category, total, validity, price)
 WHERE NOT EXISTS (SELECT 1 FROM packages pk WHERE pk.branch_id = r.branch_id AND pk.name = p.name);

INSERT INTO package_items (id, package_id, service_name, sessions_included, sort_order, created_at, updated_at)
SELECT gen_random_uuid(), pk.id, i.svc, i.sessions, i.sort_order, now(), now()
  FROM packages pk
  JOIN (VALUES
      ('Laser Hair Removal — Full Face (6 sessions)', 'Laser Hair Removal — Full Face', 6, 1),
      ('Glow & Brighten (3 HydraFacials)',            'HydraFacial',                    3, 1),
      ('PRP Hair Restoration (3 sessions)',           'PRP Hair Therapy',               3, 1),
      ('Dental Maintenance (2 cleanings/year)',       'Dental Cleaning & Polish',       2, 1),
      ('Wellness Boost (4 IV drips)',                 'IV Glutathione Drip',            4, 1)
  ) AS i(package_name, svc, sessions, sort_order) ON i.package_name = pk.name
 WHERE NOT EXISTS (SELECT 1 FROM package_items pi WHERE pi.package_id = pk.id AND pi.service_name = i.svc);


-- ════════════════════════════════════════════════════════════════════════════
--  9. PATIENT PACKAGE + SESSION LOG
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO patient_packages (
    id, patient_id, package_id, branch_id,
    purchase_date, expiry_date,
    sessions_total, sessions_used, sessions_remaining,
    status, notes, created_at, updated_at
)
SELECT gen_random_uuid(), pt.id, pk.id, r.branch_id,
       (CURRENT_DATE - INTERVAL '30 days')::date,
       (CURRENT_DATE + INTERVAL '335 days')::date,
       pk.total_sessions, 2, pk.total_sessions - 2,
       'ACTIVE'::package_status_enum,
       'Purchased after trial hydrafacial. Customer very satisfied.',
       now(), now()
  FROM _seed_refs r
  JOIN patients pt ON pt.hac_code = 'HAC-2026-00001'
  JOIN packages pk ON pk.branch_id = r.branch_id AND pk.name = 'Laser Hair Removal — Full Face (6 sessions)'
 WHERE NOT EXISTS (SELECT 1 FROM patient_packages pp WHERE pp.patient_id = pt.id AND pp.package_id = pk.id);

INSERT INTO patient_package_sessions (id, patient_package_id, branch_id, session_number, consumed_at, service_name, notes, created_at, updated_at)
SELECT gen_random_uuid(), pp.id, pp.branch_id, x.seq,
       (CURRENT_DATE - INTERVAL '30 days' + (x.offset_days || ' days')::interval)::date,
       'Laser Hair Removal — Full Face', x.note, now(), now()
  FROM patient_packages pp
  JOIN patients pt ON pt.id = pp.patient_id
  JOIN (VALUES
      (1,  0, 'Session 1 — baseline settings.'),
      (2, 28, 'Session 2 — reduced density noted.')
  ) AS x(seq, offset_days, note) ON true
 WHERE pt.hac_code = 'HAC-2026-00001'
   AND NOT EXISTS (SELECT 1 FROM patient_package_sessions ps WHERE ps.patient_package_id = pp.id AND ps.session_number = x.seq);


-- ════════════════════════════════════════════════════════════════════════════
--  10. MEMBERSHIP TIERS + PATIENT MEMBERSHIP
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO membership_tiers (id, branch_id, name, description, billing_cycle, price, gst_rate, discount_pct, free_consultations, perks_json, is_active, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, t.name, t.descr, t.cycle, t.price, 18.00, t.disc, t.free_c, t.perks::jsonb, true, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('HASTA Silver',   'Monthly, 10% off, 2 free consultations',             'MONTHLY', 999.00,   10.00, 2,  '["10% off all services","2 free consultations/mo","Priority slot booking"]'),
           ('HASTA Gold',     'Annual, 15% off, 6 free consults + 1 free facial/q', 'ANNUAL',  11999.00, 15.00, 6,  '["15% off all services","6 free consultations/yr","1 free HydraFacial per quarter","Dedicated care coordinator"]'),
           ('HASTA Platinum', 'Annual, 20% off, unlimited consults + quarterly IV', 'ANNUAL',  24999.00, 20.00, 99, '["20% off all services","Unlimited consultations","Complimentary IV drip per quarter","VIP lounge access"]')
       ) AS t(name, descr, cycle, price, disc, free_c, perks)
 WHERE NOT EXISTS (SELECT 1 FROM membership_tiers mt WHERE mt.branch_id = r.branch_id AND mt.name = t.name);

INSERT INTO patient_memberships (id, patient_id, tier_id, branch_id, start_date, end_date, status, auto_renew, consultations_used, created_at, updated_at)
SELECT gen_random_uuid(), pt.id, mt.id, r.branch_id,
       (CURRENT_DATE - INTERVAL '60 days')::date,
       (CURRENT_DATE + INTERVAL '305 days')::date,
       'ACTIVE', true, 1, now(), now()
  FROM _seed_refs r
  JOIN patients pt ON pt.hac_code = 'HAC-2026-00002'
  JOIN membership_tiers mt ON mt.branch_id = r.branch_id AND mt.name = 'HASTA Gold'
 WHERE NOT EXISTS (SELECT 1 FROM patient_memberships pm WHERE pm.patient_id = pt.id AND pm.tier_id = mt.id);


-- ════════════════════════════════════════════════════════════════════════════
--  11. GIFT CARDS
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO gift_cards (id, branch_id, code, initial_amount, balance, issued_to_patient_id, issued_by_user_id, expiry_date, is_active, notes, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, g.code, g.initial, g.balance,
       (SELECT id FROM patients WHERE hac_code = g.hac_code),
       r.frontdesk_id, (CURRENT_DATE + INTERVAL '365 days')::date,
       true, g.notes, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('HASTA-GC-1001', 5000, 5000, 'HAC-2026-00004', 'Gifted by spouse — anniversary.'),
           ('HASTA-GC-1002', 3000, 1200, 'HAC-2026-00005', 'Partially redeemed on HydraFacial.'),
           ('HASTA-GC-1003', 2500, 2500, NULL,             'Issued for walk-in promotion — unclaimed.')
       ) AS g(code, initial, balance, hac_code, notes)
 WHERE NOT EXISTS (SELECT 1 FROM gift_cards gc WHERE gc.code = g.code);


-- ════════════════════════════════════════════════════════════════════════════
--  12. PROMO CODES
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO promo_codes (id, branch_id, code, description, discount_type, discount_value, min_order_amount, max_discount_amount, usage_limit, usage_count, per_patient_limit, valid_from, valid_until, is_active, applicable_to, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, p.code, p.descr, p.dtype, p.dval, p.min_amt, p.max_disc, p.limit_tot, 0, p.limit_pp,
       (CURRENT_DATE - INTERVAL '15 days')::date,
       (CURRENT_DATE + INTERVAL '60 days')::date,
       true, p.applic, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('WELCOME10',  '10% off first visit (new customers)',  'PCT',   10,  0,    1000, 500, 1, 'ALL'),
           ('DIWALI500',  'Flat ₹500 off on orders above ₹3000',  'FIXED', 500, 3000,  500, 100, 1, 'SERVICES'),
           ('PRPFLAT20',  '20% off PRP Hair Therapy series',        'PCT',   20,  0,    2000,  50, 1, 'SERVICES')
       ) AS p(code, descr, dtype, dval, min_amt, max_disc, limit_tot, limit_pp, applic)
 WHERE NOT EXISTS (SELECT 1 FROM promo_codes pc WHERE pc.branch_id = r.branch_id AND pc.code = p.code);


-- ════════════════════════════════════════════════════════════════════════════
--  13. INVENTORY — categories, items, GRNs with batches, draft PO
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO inventory_categories (branch_id, name, description)
SELECT r.branch_id, c.name, c.descr
  FROM _seed_refs r,
       (VALUES
           ('Injectables',  'Botox, fillers, PRP tubes'),
           ('Consumables',  'Gloves, syringes, gauze, aprons'),
           ('Topicals',     'Creams, gels, serums used in-clinic'),
           ('Dental',       'Burs, files, cements, local anaesthetics')
       ) AS c(name, descr)
 WHERE NOT EXISTS (SELECT 1 FROM inventory_categories ic WHERE ic.branch_id = r.branch_id AND ic.name = c.name);

INSERT INTO inventory_items (id, branch_id, category_id, name, sku, unit, reorder_level, current_stock, unit_cost, is_active, notes, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id,
       (SELECT id FROM inventory_categories WHERE branch_id = r.branch_id AND name = i.category),
       i.name, i.sku, i.unit, i.reorder, i.stock, i.cost, true, i.notes, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('Injectables', 'Botox 100u (Allergan)',   'INJ-BOT-100', 'vial',     5,  8,   11000, 'Refrigerated 2–8°C'),
           ('Injectables', 'Hyaluronic Filler 1ml',    'INJ-FIL-1ML', 'syringe', 10,  22,  6500,  'Check expiry at dispensing'),
           ('Injectables', 'PRP Collection Tubes',     'INJ-PRP-TUB', 'tube',    20,  45,  180,   '8.5ml ACD-A'),
           ('Consumables', 'Nitrile Gloves (M)',       'CON-GLV-M',   'box',      4,  12,  450,   '100 gloves per box'),
           ('Consumables', 'Syringe 5ml',              'CON-SYR-5ML', 'unit',    50, 120,  8,     'Disposable'),
           ('Consumables', 'Gauze Pads 4x4',           'CON-GAU-4X4', 'pack',     6,   9,  120,   'Sterile, 100/pack'),
           ('Topicals',    'Glycolic 30% Peel',        'TOP-GLYC-30', 'bottle',   2,   4, 2200,   '500ml'),
           ('Topicals',    'HydraFacial Solution Set', 'TOP-HYD-SET', 'set',      3,   5, 3800,   'Monthly re-order typical'),
           ('Dental',      'Composite Resin A2',       'DEN-CMP-A2',  'syringe',  4,   7,  900,   'Shade A2'),
           ('Dental',      'GP Points (size 30)',      'DEN-GP-030',  'pack',     5,  10,  220,   '100 points/pack')
       ) AS i(category, name, sku, unit, reorder, stock, cost, notes)
 WHERE NOT EXISTS (SELECT 1 FROM inventory_items ii WHERE ii.sku = i.sku);

INSERT INTO goods_received_notes (id, branch_id, created_by_id, grn_number, supplier_name, supplier_invoice_no, received_date, total_value, notes, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, r.admin_id, 'GRN-2026-0001', 'MedSupply Pune Pvt Ltd',   'MSP/2026/4821',  (CURRENT_DATE - INTERVAL '20 days')::date,  28400, 'Monthly injectable top-up.', now(), now() FROM _seed_refs r
 WHERE NOT EXISTS (SELECT 1 FROM goods_received_notes WHERE grn_number = 'GRN-2026-0001');

INSERT INTO goods_received_notes (id, branch_id, created_by_id, grn_number, supplier_name, supplier_invoice_no, received_date, total_value, notes, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, r.admin_id, 'GRN-2026-0002', 'ClinicWare Suppliers LLP', 'CWS/2026/1098',  (CURRENT_DATE - INTERVAL  '9 days')::date,  9870,  'Consumable restock.',        now(), now() FROM _seed_refs r
 WHERE NOT EXISTS (SELECT 1 FROM goods_received_notes WHERE grn_number = 'GRN-2026-0002');

INSERT INTO grn_items (grn_id, inventory_item_id, quantity_received, unit_cost, total_cost, batch_number, expiry_date, qty_available)
SELECT g.id, ii.id, x.qty, x.cost, x.qty * x.cost, x.batch, x.expiry::date, x.available
  FROM goods_received_notes g
  JOIN (VALUES
      ('GRN-2026-0001', 'INJ-BOT-100',  2,   11000, 'BOT-2026-04-A', (CURRENT_DATE + INTERVAL '240 days')::text, 2),
      ('GRN-2026-0001', 'INJ-FIL-1ML',  5,    6500, 'FIL-2026-03',   (CURRENT_DATE + INTERVAL '180 days')::text, 4),
      ('GRN-2026-0001', 'INJ-PRP-TUB', 50,     180, 'PRP-2026-B',    (CURRENT_DATE + INTERVAL '540 days')::text, 45),
      ('GRN-2026-0002', 'CON-GLV-M',    6,     450, 'GLV-2026-Q1',   (CURRENT_DATE + INTERVAL '720 days')::text, 5),
      ('GRN-2026-0002', 'CON-SYR-5ML',100,       8, 'SYR-2026-F',    (CURRENT_DATE + INTERVAL '900 days')::text, 85),
      ('GRN-2026-0002', 'TOP-GLYC-30', 2,    2200, 'GLYC-2026-04',  (CURRENT_DATE + INTERVAL  '25 days')::text, 2)
  ) AS x(grn, sku, qty, cost, batch, expiry, available) ON x.grn = g.grn_number
  JOIN inventory_items ii ON ii.branch_id = g.branch_id AND ii.sku = x.sku
 WHERE NOT EXISTS (SELECT 1 FROM grn_items gi WHERE gi.grn_id = g.id AND gi.batch_number = x.batch);

INSERT INTO purchase_orders (id, branch_id, created_by_id, po_number, supplier_name, supplier_contact, expected_date, status, total_value, notes, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, r.admin_id, 'PO-2026-0001', 'MedSupply Pune Pvt Ltd',
       'orders@medsupply.example.in / +91-20-26123400',
       (CURRENT_DATE + INTERVAL '7 days')::date, 'DRAFT', 35100,
       'Auto-raised by reorder sweep. Awaiting manager approval.', now(), now()
  FROM _seed_refs r
 WHERE NOT EXISTS (SELECT 1 FROM purchase_orders WHERE po_number = 'PO-2026-0001');

INSERT INTO purchase_order_items (po_id, inventory_item_id, quantity_ordered, unit_cost, total_cost)
SELECT po.id, ii.id, x.qty, x.cost, x.qty * x.cost
  FROM purchase_orders po
  JOIN (VALUES
      ('INJ-BOT-100', 2, 11000),
      ('INJ-FIL-1ML', 1,  6500),
      ('TOP-GLYC-30', 3,  2200)
  ) AS x(sku, qty, cost) ON true
  JOIN inventory_items ii ON ii.branch_id = po.branch_id AND ii.sku = x.sku
 WHERE po.po_number = 'PO-2026-0001'
   AND NOT EXISTS (
       SELECT 1 FROM purchase_order_items poi
        WHERE poi.po_id = po.id AND poi.inventory_item_id = ii.id
   );


-- ════════════════════════════════════════════════════════════════════════════
--  14. ROOMS, EQUIPMENT, STAFF SCHEDULES
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO rooms (id, branch_id, name, code, floor, capacity, is_active, notes, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, x.name, x.code, x.floor, x.cap, true, x.notes, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('Consult Room 1',  'R01',     'Ground', 1, 'Primary consult, quiet zone'),
           ('Consult Room 2',  'R02',     'Ground', 1, 'Secondary consult'),
           ('Laser Suite',     'LASER-1', 'First',  1, 'Houses CO2 + diode laser'),
           ('Dental Chair 1',  'DEN-1',   'First',  1, 'Main dental chair'),
           ('IV Therapy Bay',  'IV-1',    'First',  4, 'Four-recliner bay')
       ) AS x(name, code, floor, cap, notes)
 WHERE NOT EXISTS (SELECT 1 FROM rooms rm WHERE rm.branch_id = r.branch_id AND rm.code = x.code);

INSERT INTO equipment (id, branch_id, name, code, category, is_active, notes, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, x.name, x.code, x.cat, true, x.notes, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('CO2 Fractional Laser', 'LASER-CO2',  'Laser',     'Annual maintenance: Nov 2026'),
           ('Diode Laser 808nm',    'LASER-DIOD', 'Laser',     'Primary hair removal unit'),
           ('HydraFacial Machine',  'HYDRA-01',   'Aesthetic', 'Two tip sets'),
           ('Dental Chair Unit A',  'DEN-CHAIR-A','Dental',    'Includes suction + compressor'),
           ('PRP Centrifuge',       'PRP-CENT',   'Lab',       '8-tube capacity')
       ) AS x(name, code, cat, notes)
 WHERE NOT EXISTS (SELECT 1 FROM equipment eq WHERE eq.branch_id = r.branch_id AND eq.code = x.code);

-- Both doctors work Mon–Sat, 09:30–19:00 (Postgres dow: 0=Sun)
INSERT INTO staff_schedules (id, user_id, branch_id, day_of_week, start_time, end_time, is_active, created_at, updated_at)
SELECT gen_random_uuid(), u.uid, r.branch_id, d.dow, '09:30'::time, '19:00'::time, true, now(), now()
  FROM _seed_refs r
  CROSS JOIN (VALUES (1),(2),(3),(4),(5),(6)) AS d(dow)
  CROSS JOIN LATERAL (VALUES (r.dental_doc_id),(r.skin_doc_id)) AS u(uid)
 WHERE NOT EXISTS (
     SELECT 1 FROM staff_schedules s
      WHERE s.user_id = u.uid AND s.branch_id = r.branch_id AND s.day_of_week = d.dow
 );


-- ════════════════════════════════════════════════════════════════════════════
--  15. INVOICES + LINE ITEMS
-- ════════════════════════════════════════════════════════════════════════════

-- Invoice 1 — PAID, HydraFacial for Priya. 3500 + 9% CGST + 9% SGST = 4130.
INSERT INTO invoices (
    id, branch_id, patient_id, appointment_id, doctor_id,
    invoice_number, invoice_date, due_date,
    subtotal, taxable_amount,
    cgst_amount, sgst_amount, total_tax,
    total_amount, amount_paid, balance_due,
    status, zoho_sync_status, finalized_at,
    created_at, updated_at
)
SELECT gen_random_uuid(), r.branch_id, a.patient_id, a.id, a.doctor_id,
       'INV-2026-00001', (a.appointment_date)::text, (a.appointment_date)::text,
       3500, 3500, 315, 315, 630, 4130, 4130, 0,
       'PAID'::invoice_status_enum, 'PENDING'::zoho_sync_status_enum, now(),
       now(), now()
  FROM _seed_refs r
  JOIN appointments a ON a.branch_id = r.branch_id
                      AND a.status = 'COMPLETED'
                      AND a.treatment_type = 'HydraFacial'
                      AND a.patient_id = (SELECT id FROM patients WHERE hac_code = 'HAC-2026-00001')
 WHERE NOT EXISTS (SELECT 1 FROM invoices WHERE invoice_number = 'INV-2026-00001');

INSERT INTO invoice_items (invoice_id, appointment_id, item_type, description, hsn_sac, quantity, unit_price, taxable_amt, gst_rate, cgst_rate, sgst_rate, cgst_amount, sgst_amount)
SELECT inv.id, inv.appointment_id, 'SERVICE'::invoice_item_type_enum, 'HydraFacial — 60 min', '999723', 1, 3500, 3500, 18, 9, 9, 315, 315
  FROM invoices inv WHERE inv.invoice_number = 'INV-2026-00001'
   AND NOT EXISTS (SELECT 1 FROM invoice_items WHERE invoice_id = inv.id);

-- Invoice 2 — PARTIALLY_PAID, chemical peel for Rahul. 2800 + 504 tax = 3304. Paid 1500.
INSERT INTO invoices (
    id, branch_id, patient_id, appointment_id, doctor_id,
    invoice_number, invoice_date, due_date,
    subtotal, taxable_amount,
    cgst_amount, sgst_amount, total_tax,
    total_amount, amount_paid, balance_due,
    status, zoho_sync_status, finalized_at, notes,
    created_at, updated_at
)
SELECT gen_random_uuid(), r.branch_id, a.patient_id, a.id, a.doctor_id,
       'INV-2026-00002', (a.appointment_date)::text, (CURRENT_DATE + INTERVAL '15 days')::text,
       2800, 2800, 252, 252, 504, 3304, 1500, 1804,
       'PARTIALLY_PAID'::invoice_status_enum, 'PENDING'::zoho_sync_status_enum, now(),
       'Patient paid 1500 on visit, balance due in 15 days.', now(), now()
  FROM _seed_refs r
  JOIN appointments a ON a.branch_id = r.branch_id
                      AND a.status = 'COMPLETED'
                      AND a.treatment_type = 'Chemical Peel — Glycolic'
                      AND a.patient_id = (SELECT id FROM patients WHERE hac_code = 'HAC-2026-00002')
 WHERE NOT EXISTS (SELECT 1 FROM invoices WHERE invoice_number = 'INV-2026-00002');

INSERT INTO invoice_items (invoice_id, appointment_id, item_type, description, hsn_sac, quantity, unit_price, taxable_amt, gst_rate, cgst_rate, sgst_rate, cgst_amount, sgst_amount)
SELECT inv.id, inv.appointment_id, 'SERVICE'::invoice_item_type_enum, 'Chemical Peel — Glycolic (session 2 of 6)', '999723', 1, 2800, 2800, 18, 9, 9, 252, 252
  FROM invoices inv WHERE inv.invoice_number = 'INV-2026-00002'
   AND NOT EXISTS (SELECT 1 FROM invoice_items WHERE invoice_id = inv.id);

-- Invoice 3 — DRAFT, today's RCT (not finalised, deposit 1000 paid).
INSERT INTO invoices (
    id, branch_id, patient_id, appointment_id, doctor_id,
    invoice_number, invoice_date, due_date,
    subtotal, taxable_amount,
    cgst_amount, sgst_amount, total_tax,
    total_amount, amount_paid, balance_due,
    status, zoho_sync_status,
    created_at, updated_at
)
SELECT gen_random_uuid(), r.branch_id, a.patient_id, a.id, a.doctor_id,
       'INV-2026-00003', (a.appointment_date)::text, (CURRENT_DATE + INTERVAL '7 days')::text,
       5500, 5500, 495, 495, 990, 6490, 1000, 5490,
       'DRAFT'::invoice_status_enum, 'PENDING'::zoho_sync_status_enum,
       now(), now()
  FROM _seed_refs r
  JOIN appointments a ON a.branch_id = r.branch_id
                      AND a.status = 'CHECKED_IN'
                      AND a.treatment_type = 'Root Canal Treatment'
 WHERE NOT EXISTS (SELECT 1 FROM invoices WHERE invoice_number = 'INV-2026-00003');

INSERT INTO invoice_items (invoice_id, appointment_id, item_type, description, hsn_sac, quantity, unit_price, taxable_amt, gst_rate, cgst_rate, sgst_rate, cgst_amount, sgst_amount)
SELECT inv.id, inv.appointment_id, 'SERVICE'::invoice_item_type_enum, 'Root Canal Treatment — tooth 36 (sitting 1)', '999723', 1, 5500, 5500, 18, 9, 9, 495, 495
  FROM invoices inv WHERE inv.invoice_number = 'INV-2026-00003'
   AND NOT EXISTS (SELECT 1 FROM invoice_items WHERE invoice_id = inv.id);

-- Invoice 4 — PAID, package purchase. 24300 + 4374 tax = 28674. Split-tender.
INSERT INTO invoices (
    id, branch_id, patient_id,
    invoice_number, invoice_date,
    subtotal, taxable_amount,
    cgst_amount, sgst_amount, total_tax,
    total_amount, amount_paid, balance_due,
    status, zoho_sync_status, finalized_at,
    created_at, updated_at
)
SELECT gen_random_uuid(), r.branch_id, pt.id,
       'INV-2026-00004', (CURRENT_DATE - INTERVAL '30 days')::text,
       24300, 24300, 2187, 2187, 4374, 28674, 28674, 0,
       'PAID'::invoice_status_enum, 'PENDING'::zoho_sync_status_enum, now(),
       now(), now()
  FROM _seed_refs r JOIN patients pt ON pt.hac_code = 'HAC-2026-00001'
 WHERE NOT EXISTS (SELECT 1 FROM invoices WHERE invoice_number = 'INV-2026-00004');

INSERT INTO invoice_items (invoice_id, item_type, description, hsn_sac, quantity, unit_price, taxable_amt, gst_rate, cgst_rate, sgst_rate, cgst_amount, sgst_amount)
SELECT inv.id, 'PACKAGE_PURCHASE'::invoice_item_type_enum, 'Laser Hair Removal — Full Face (6 sessions)', '999723', 1, 24300, 24300, 18, 9, 9, 2187, 2187
  FROM invoices inv WHERE inv.invoice_number = 'INV-2026-00004'
   AND NOT EXISTS (SELECT 1 FROM invoice_items WHERE invoice_id = inv.id);


-- ════════════════════════════════════════════════════════════════════════════
--  16. PAYMENTS + SPLITS
-- ════════════════════════════════════════════════════════════════════════════

-- Payment 1 — full UPI
INSERT INTO payments (id, invoice_id, branch_id, posted_by_user_id, payment_mode, status, amount, total_amount, payment_date, business_date, receipt_number, reference_number, is_split_payment, created_at, updated_at)
SELECT gen_random_uuid(), inv.id, inv.branch_id, r.cashier_id,
       'UPI'::payment_mode_enum, 'SUCCESS'::payment_status_enum,
       4130, 4130, (CURRENT_DATE - INTERVAL '7 days')::text, (CURRENT_DATE - INTERVAL '7 days')::date,
       'RCT-2026-0001', 'UPI/8734219823', false, now(), now()
  FROM _seed_refs r JOIN invoices inv ON inv.invoice_number = 'INV-2026-00001'
 WHERE NOT EXISTS (SELECT 1 FROM payments WHERE receipt_number = 'RCT-2026-0001');

-- Payment 2 — partial cash
INSERT INTO payments (id, invoice_id, branch_id, posted_by_user_id, payment_mode, status, amount, total_amount, payment_date, business_date, receipt_number, reference_number, is_split_payment, notes, created_at, updated_at)
SELECT gen_random_uuid(), inv.id, inv.branch_id, r.cashier_id,
       'CASH'::payment_mode_enum, 'SUCCESS'::payment_status_enum,
       1500, 1500, (CURRENT_DATE - INTERVAL '14 days')::text, (CURRENT_DATE - INTERVAL '14 days')::date,
       'RCT-2026-0002', 'COUNTER-CASH', false, 'Partial — balance of 1804 due by statement date.',
       now(), now()
  FROM _seed_refs r JOIN invoices inv ON inv.invoice_number = 'INV-2026-00002'
 WHERE NOT EXISTS (SELECT 1 FROM payments WHERE receipt_number = 'RCT-2026-0002');

-- Payment 3 — split: 20000 card + 8674 UPI
INSERT INTO payments (id, invoice_id, branch_id, posted_by_user_id, payment_mode, status, amount, total_amount, payment_date, business_date, receipt_number, reference_number, is_split_payment, created_at, updated_at)
SELECT gen_random_uuid(), inv.id, inv.branch_id, r.cashier_id,
       'CARD'::payment_mode_enum, 'SUCCESS'::payment_status_enum,
       28674, 28674, (CURRENT_DATE - INTERVAL '30 days')::text, (CURRENT_DATE - INTERVAL '30 days')::date,
       'RCT-2026-0003', 'SPLIT: CARD+UPI', true, now(), now()
  FROM _seed_refs r JOIN invoices inv ON inv.invoice_number = 'INV-2026-00004'
 WHERE NOT EXISTS (SELECT 1 FROM payments WHERE receipt_number = 'RCT-2026-0003');

INSERT INTO payment_splits (id, payment_id, payment_mode, amount, reference_number, created_at, updated_at)
SELECT gen_random_uuid(), p.id, x.mode::payment_mode_enum, x.amount, x.ref, now(), now()
  FROM payments p
  JOIN (VALUES
      ('RCT-2026-0003', 'CARD', 20000, 'HDFC-CARD-VISA-1234'),
      ('RCT-2026-0003', 'UPI',   8674, 'GPAY/A8734199812')
  ) AS x(receipt, mode, amount, ref) ON x.receipt = p.receipt_number
 WHERE NOT EXISTS (
     SELECT 1 FROM payment_splits ps
      WHERE ps.payment_id = p.id AND ps.payment_mode = x.mode::payment_mode_enum AND ps.reference_number = x.ref
 );


-- ════════════════════════════════════════════════════════════════════════════
--  17. AUTOMATION RULES
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO automation_rules (id, branch_id, created_by_id, name, description, is_active, trigger_event, conditions, action_type, action_config, cooldown_hours, execution_count, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, r.admin_id, x.name, x.descr, true,
       x.trigger, x.cond::jsonb, x.action, x.cfg::jsonb, x.cooldown, 0, now(), now()
  FROM _seed_refs r,
       (VALUES
           ('24h pre-visit reminder',       'Send WhatsApp reminder 24 hours before every confirmed appointment.',                 'appointment.confirmed',  '[]',                                         'SEND_WHATSAPP',  '{"template":"reminder_24h"}',              24),
           ('No-show → rebook nudge',       'When an appointment is marked NO_SHOW, send a rebooking link.',                       'appointment.no_show',    '[]',                                         'SEND_WHATSAPP',  '{"template":"no_show_rebook"}',            12),
           ('Package 80% used → upsell',    'When a patient consumes 80% of a package, send a renewal offer.',                     'package.80_used',        '[]',                                         'SEND_WHATSAPP',  '{"template":"package_renew"}',            168),
           ('Stock below par → draft PO',   'When any inventory item falls below reorder level, create a DRAFT purchase order.',   'stock.below_par',        '[{"field":"qty","operator":"<=","value":0}]','CREATE_DRAFT_PO','{"notify_role":"BRANCH_MGR"}',              24),
           ('Daily close digest @21:00 IST','Send DSR to branch manager and cashier every night at 21:00 IST.',                    'schedule.daily_2100',    '[]',                                         'SEND_EMAIL',     '{"recipients":["branch_mgr","cashier"]}',    1)
       ) AS x(name, descr, trigger, cond, action, cfg, cooldown)
 WHERE NOT EXISTS (SELECT 1 FROM automation_rules ar WHERE ar.branch_id = r.branch_id AND ar.name = x.name);


-- ════════════════════════════════════════════════════════════════════════════
--  18. WAITLIST ENTRIES
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO waitlist_entries (id, branch_id, patient_id, doctor_id, preferred_date, preferred_time, treatment_type, notes, status, expires_at, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, pt.id,
       CASE w.doctor_key WHEN 'skin' THEN r.skin_doc_id WHEN 'dental' THEN r.dental_doc_id END,
       w.pref_date::date, w.pref_time::time, w.treatment, w.notes,
       'WAITING'::waitlist_status,
       (now() + INTERVAL '30 days'),
       now(), now()
  FROM _seed_refs r
  CROSS JOIN (VALUES
      ('HAC-2026-00007', 'skin',   (CURRENT_DATE + INTERVAL '3 days')::text, '14:00', 'HydraFacial',              'Prefers afternoon.'),
      ('HAC-2026-00008', 'dental', (CURRENT_DATE + INTERVAL '6 days')::text, '10:00', 'Dental Cleaning & Polish', 'Evening preferred but will take morning.'),
      ('HAC-2026-00004', 'skin',   (CURRENT_DATE + INTERVAL '4 days')::text, '16:30', 'Chemical Peel — Glycolic', NULL)
  ) AS w(hac_code, doctor_key, pref_date, pref_time, treatment, notes)
  JOIN patients pt ON pt.hac_code = w.hac_code
 WHERE NOT EXISTS (
     SELECT 1 FROM waitlist_entries we
      WHERE we.patient_id = pt.id AND we.preferred_date = w.pref_date::date
 );


-- ════════════════════════════════════════════════════════════════════════════
--  19. CALLBACK REQUESTS
-- ════════════════════════════════════════════════════════════════════════════

INSERT INTO callback_requests (id, branch_id, name, phone, preferred_time, notes, status, source, created_at, updated_at)
SELECT gen_random_uuid(), r.branch_id, x.name, x.phone, x.pref, x.notes, x.status::callback_status, 'customer_app', now(), now()
  FROM _seed_refs r,
       (VALUES
           ('Ananya Gupta',      '+919876511001', 'Morning',   'Interested in Botox consult.',                   'PENDING'),
           ('Prakash Jadhav',    '+919876511002', 'Evening',   'Wants package details for laser hair removal.',  'PENDING'),
           ('Shraddha Kale',     '+919876511003', 'Afternoon', 'Called earlier — front desk followed up.',       'CONTACTED'),
           ('Rohan Mishra',      '+919876511004', 'Morning',   'Booked appointment — resolved.',                 'RESOLVED')
       ) AS x(name, phone, pref, notes, status)
 WHERE NOT EXISTS (SELECT 1 FROM callback_requests cr WHERE cr.phone = x.phone);


COMMIT;


-- ════════════════════════════════════════════════════════════════════════════
--  FINAL SUMMARY
-- ════════════════════════════════════════════════════════════════════════════
\echo ''
\echo '──────────────────────────────────────────────────────────'
\echo '  HASTA demo data seeded — row counts:'
\echo '──────────────────────────────────────────────────────────'
SELECT table_name, rows
  FROM (
    SELECT 'service_categories'          AS table_name, count(*)::int AS rows, 1  AS ord FROM service_categories
    UNION ALL SELECT 'services',                 count(*)::int,  2 FROM services
    UNION ALL SELECT 'patients',                 count(*)::int,  3 FROM patients
    UNION ALL SELECT 'customers',                count(*)::int,  4 FROM customers
    UNION ALL SELECT 'customer_patients',        count(*)::int,  5 FROM customer_patients
    UNION ALL SELECT 'appointments',             count(*)::int,  6 FROM appointments
    UNION ALL SELECT 'clinical_notes',           count(*)::int,  7 FROM clinical_notes
    UNION ALL SELECT 'treatment_plans',          count(*)::int,  8 FROM treatment_plans
    UNION ALL SELECT 'treatment_plan_items',     count(*)::int,  9 FROM treatment_plan_items
    UNION ALL SELECT 'dental_courses',           count(*)::int, 10 FROM dental_courses
    UNION ALL SELECT 'dental_course_milestones', count(*)::int, 11 FROM dental_course_milestones
    UNION ALL SELECT 'dental_sittings',          count(*)::int, 12 FROM dental_sittings
    UNION ALL SELECT 'packages',                 count(*)::int, 13 FROM packages
    UNION ALL SELECT 'package_items',            count(*)::int, 14 FROM package_items
    UNION ALL SELECT 'patient_packages',         count(*)::int, 15 FROM patient_packages
    UNION ALL SELECT 'patient_package_sessions', count(*)::int, 16 FROM patient_package_sessions
    UNION ALL SELECT 'membership_tiers',         count(*)::int, 17 FROM membership_tiers
    UNION ALL SELECT 'patient_memberships',      count(*)::int, 18 FROM patient_memberships
    UNION ALL SELECT 'gift_cards',               count(*)::int, 19 FROM gift_cards
    UNION ALL SELECT 'promo_codes',              count(*)::int, 20 FROM promo_codes
    UNION ALL SELECT 'inventory_categories',     count(*)::int, 21 FROM inventory_categories
    UNION ALL SELECT 'inventory_items',          count(*)::int, 22 FROM inventory_items
    UNION ALL SELECT 'goods_received_notes',     count(*)::int, 23 FROM goods_received_notes
    UNION ALL SELECT 'grn_items',                count(*)::int, 24 FROM grn_items
    UNION ALL SELECT 'purchase_orders',          count(*)::int, 25 FROM purchase_orders
    UNION ALL SELECT 'rooms',                    count(*)::int, 26 FROM rooms
    UNION ALL SELECT 'equipment',                count(*)::int, 27 FROM equipment
    UNION ALL SELECT 'staff_schedules',          count(*)::int, 28 FROM staff_schedules
    UNION ALL SELECT 'invoices',                 count(*)::int, 29 FROM invoices
    UNION ALL SELECT 'invoice_items',            count(*)::int, 30 FROM invoice_items
    UNION ALL SELECT 'payments',                 count(*)::int, 31 FROM payments
    UNION ALL SELECT 'payment_splits',           count(*)::int, 32 FROM payment_splits
    UNION ALL SELECT 'automation_rules',         count(*)::int, 33 FROM automation_rules
    UNION ALL SELECT 'waitlist_entries',         count(*)::int, 34 FROM waitlist_entries
    UNION ALL SELECT 'callback_requests',        count(*)::int, 35 FROM callback_requests
  ) t
 ORDER BY ord;
