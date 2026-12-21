-- Hand conversion of oracle/procs/rating_pkg.sql (reference for the agent).
--   package state            -> procedure parameters
--   cursor loop              -> set-based INSERT ... SELECT
--   SELECT INTO/NO_DATA_FOUND -> LEFT JOIN + COALESCE(discount, 0)
--   e_bad_risk exception     -> CASE -> NULL premium + 'BAD_RISK'
--   || with NULLs            -> COALESCE each part (matches Oracle, double space included)
--   COMMIT                   -> removed

CREATE OR REPLACE FUNCTION RATING_HOLDER_NAME(P_FIRST VARCHAR, P_MIDDLE VARCHAR, P_LAST VARCHAR)
RETURNS VARCHAR
AS
$$
  COALESCE(P_FIRST, '') || ' ' || COALESCE(P_MIDDLE, '') || ' ' || COALESCE(P_LAST, '')
$$
/

CREATE OR REPLACE PROCEDURE RATING_CALC_PREMIUMS(P_RUN_ID NUMBER(38,0), P_TAX_RATE NUMBER(9,4))
RETURNS VARCHAR
LANGUAGE SQL
AS
$$
BEGIN
  DELETE FROM PREMIUM_RESULTS WHERE RUN_ID = :P_RUN_ID;

  INSERT INTO PREMIUM_RESULTS (POLICY_ID, HOLDER_NAME, FINAL_PREMIUM, START_DATE, RUN_ID, STATUS)
  SELECT p.POLICY_ID,
         RATING_HOLDER_NAME(p.FIRST_NAME, p.MIDDLE_NAME, p.LAST_NAME),
         CASE WHEN p.RISK_FACTOR IS NULL OR p.RISK_FACTOR <= 0 THEN NULL
              ELSE ROUND(p.BASE_PREMIUM * p.RISK_FACTOR
                         * (1 - COALESCE(r.DISCOUNT_PCT, 0) / 100)
                         * (1 + :P_TAX_RATE), 2)
         END,
         p.START_DATE,
         :P_RUN_ID,
         CASE WHEN p.RISK_FACTOR IS NULL OR p.RISK_FACTOR <= 0 THEN 'BAD_RISK' ELSE 'OK' END
  FROM POLICIES p
  LEFT JOIN COUNTRY_RATES r ON r.COUNTRY = p.COUNTRY;

  RETURN 'OK';
END;
$$
/
