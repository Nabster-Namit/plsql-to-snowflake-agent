-- Seed data. Each row is there for a reason: the comments say which edge case it covers.

INSERT INTO country_rates VALUES ('IN', 10);
INSERT INTO country_rates VALUES ('AE', 5);
INSERT INTO country_rates VALUES ('US', 0);

-- plain case
INSERT INTO policies VALUES (1, 'Asha',  'K',  'Rao',    'IN', 1000,    1.2,    TO_DATE('2026-01-15 00:00:00', 'YYYY-MM-DD HH24:MI:SS'));
-- empty middle name: Oracle stores '' as NULL
INSERT INTO policies VALUES (2, 'Omar',  '',   'Khan',   'AE', 1249.75, 1.0375, TO_DATE('2026-03-01 14:30:00', 'YYYY-MM-DD HH24:MI:SS'));
-- NULL middle name + time part on the date
INSERT INTO policies VALUES (3, 'Lena',  NULL, 'Fischer','US', 980.5,   1.1,    TO_DATE('2026-02-10 09:05:30', 'YYYY-MM-DD HH24:MI:SS'));
-- country with no rate row: hits NO_DATA_FOUND, falls back to 0% discount
INSERT INTO policies VALUES (4, 'Jean',  'P',  'Martin', 'FR', 1500,    0.95,   TO_DATE('2026-04-20 23:59:59', 'YYYY-MM-DD HH24:MI:SS'));
-- bad risk factor: raises the package's custom exception
INSERT INTO policies VALUES (5, 'Ravi',  'S',  'Menon',  'IN', 800,     -1,     TO_DATE('2026-05-05 08:00:00', 'YYYY-MM-DD HH24:MI:SS'));
-- NULL risk factor: same exception path
INSERT INTO policies VALUES (6, 'Sara',  NULL, 'Ali',    'AE', 1100,    NULL,   TO_DATE('2026-06-30 12:00:00', 'YYYY-MM-DD HH24:MI:SS'));
-- values that only round correctly if decimals are kept all the way through
INSERT INTO policies VALUES (7, 'Mei',   'L',  'Wong',   'US', 333.33,  1.333,  TO_DATE('2026-07-01 00:00:01', 'YYYY-MM-DD HH24:MI:SS'));
INSERT INTO policies VALUES (8, 'Tom',   '',   'Baker',  'IN', 2500.555,1.0001, TO_DATE('2026-08-15 18:45:00', 'YYYY-MM-DD HH24:MI:SS'));

COMMIT;
