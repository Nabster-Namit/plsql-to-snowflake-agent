-- Small insurance-rating schema. Plain SQL: statements end with ';'.
-- Some columns are left without precision/scale on purpose: that is how many real Oracle
-- schemas look, and it is exactly what breaks when they are copied to Snowflake as-is.

DROP TABLE IF EXISTS premium_results;
DROP TABLE IF EXISTS policies;
DROP TABLE IF EXISTS country_rates;

CREATE TABLE country_rates (
  country      VARCHAR2(2) PRIMARY KEY,
  discount_pct NUMBER(5,2) NOT NULL
);

CREATE TABLE policies (
  policy_id    NUMBER PRIMARY KEY,
  first_name   VARCHAR2(50),
  middle_name  VARCHAR2(50),
  last_name    VARCHAR2(50),
  country      VARCHAR2(2),
  base_premium NUMBER,
  risk_factor  NUMBER,
  start_date   DATE
);

CREATE TABLE premium_results (
  policy_id     NUMBER,
  holder_name   VARCHAR2(160),
  final_premium NUMBER,
  start_date    DATE,
  run_id        NUMBER,
  status        VARCHAR2(20),
  CONSTRAINT fk_results_policy FOREIGN KEY (policy_id) REFERENCES policies (policy_id)
);
