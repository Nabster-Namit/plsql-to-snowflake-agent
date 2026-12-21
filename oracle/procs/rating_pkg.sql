-- PL/SQL blocks are separated by a line containing only '/'.

CREATE OR REPLACE PACKAGE rating_pkg AS
  -- Package state: lives for the whole database session and is shared by every call in it.
  g_run_id   NUMBER := 0;
  g_tax_rate NUMBER := 0.18;

  PROCEDURE start_run(p_run_id NUMBER, p_tax_rate NUMBER DEFAULT 0.18);
  FUNCTION  holder_name(p_first VARCHAR2, p_middle VARCHAR2, p_last VARCHAR2) RETURN VARCHAR2;
  PROCEDURE calc_premiums;
END rating_pkg;
/

CREATE OR REPLACE PACKAGE BODY rating_pkg AS

  e_bad_risk EXCEPTION;

  PROCEDURE start_run(p_run_id NUMBER, p_tax_rate NUMBER DEFAULT 0.18) IS
  BEGIN
    g_run_id   := p_run_id;
    g_tax_rate := p_tax_rate;
    DELETE FROM premium_results WHERE run_id = p_run_id;   -- make re-runs idempotent
  END start_run;

  FUNCTION holder_name(p_first VARCHAR2, p_middle VARCHAR2, p_last VARCHAR2) RETURN VARCHAR2 IS
  BEGIN
    -- In Oracle, || treats NULL as an empty string.
    RETURN p_first || ' ' || p_middle || ' ' || p_last;
  END holder_name;

  PROCEDURE calc_premiums IS
    CURSOR c_pol IS
      SELECT policy_id, first_name, middle_name, last_name, country,
             base_premium, risk_factor, start_date
      FROM policies
      ORDER BY policy_id;
    v_discount NUMBER;
    v_final    NUMBER;
  BEGIN
    FOR r IN c_pol LOOP
      BEGIN
        IF r.risk_factor IS NULL OR r.risk_factor <= 0 THEN
          RAISE e_bad_risk;
        END IF;

        BEGIN
          SELECT discount_pct INTO v_discount
          FROM country_rates
          WHERE country = r.country;
        EXCEPTION
          WHEN NO_DATA_FOUND THEN
            v_discount := 0;
        END;

        v_final := ROUND(r.base_premium * r.risk_factor
                         * (1 - v_discount / 100)
                         * (1 + g_tax_rate), 2);

        INSERT INTO premium_results
        VALUES (r.policy_id, holder_name(r.first_name, r.middle_name, r.last_name),
                v_final, r.start_date, g_run_id, 'OK');

      EXCEPTION
        WHEN e_bad_risk THEN
          INSERT INTO premium_results
          VALUES (r.policy_id, holder_name(r.first_name, r.middle_name, r.last_name),
                  NULL, r.start_date, g_run_id, 'BAD_RISK');
      END;
    END LOOP;
    COMMIT;
  END calc_premiums;

END rating_pkg;
/
