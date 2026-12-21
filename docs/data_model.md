# Data model

Generated from Oracle's data dictionary by `scripts/extract_catalog.py`. Do not edit by hand.

> Snowflake accepts PRIMARY KEY and FOREIGN KEY constraints but does **not enforce** them
> (only NOT NULL is enforced). This page and the harness checks are what keep the
> relationships honest after migration.

```mermaid
erDiagram
  POLICIES ||--o{ PREMIUM_RESULTS : "POLICY_ID"
  COUNTRY_RATES {
    VARCHAR2 COUNTRY PK
    NUMBER DISCOUNT_PCT
  }
  POLICIES {
    NUMBER POLICY_ID PK
    VARCHAR2 FIRST_NAME
    VARCHAR2 MIDDLE_NAME
    VARCHAR2 LAST_NAME
    VARCHAR2 COUNTRY
    NUMBER BASE_PREMIUM
    NUMBER RISK_FACTOR
    DATE START_DATE
  }
  PREMIUM_RESULTS {
    NUMBER POLICY_ID FK
    VARCHAR2 HOLDER_NAME
    NUMBER FINAL_PREMIUM
    DATE START_DATE
    NUMBER RUN_ID
    VARCHAR2 STATUS
  }
```

## Tables (in load order)

### COUNTRY_RATES

| Column | Oracle type | Nullable |
|---|---|---|
| COUNTRY | VARCHAR2(2) | no |
| DISCOUNT_PCT | NUMBER(5,2) | no |

### POLICIES

| Column | Oracle type | Nullable |
|---|---|---|
| POLICY_ID | NUMBER | no |
| FIRST_NAME | VARCHAR2(50) | yes |
| MIDDLE_NAME | VARCHAR2(50) | yes |
| LAST_NAME | VARCHAR2(50) | yes |
| COUNTRY | VARCHAR2(2) | yes |
| BASE_PREMIUM | NUMBER | yes |
| RISK_FACTOR | NUMBER | yes |
| START_DATE | DATE | yes |

### PREMIUM_RESULTS

| Column | Oracle type | Nullable |
|---|---|---|
| POLICY_ID | NUMBER | yes |
| HOLDER_NAME | VARCHAR2(160) | yes |
| FINAL_PREMIUM | NUMBER | yes |
| START_DATE | DATE | yes |
| RUN_ID | NUMBER | yes |
| STATUS | VARCHAR2(20) | yes |

## PL/SQL objects

| Object | Type | Reads/writes tables |
|---|---|---|
| RATING_PKG | PACKAGE | COUNTRY_RATES, POLICIES, PREMIUM_RESULTS |
