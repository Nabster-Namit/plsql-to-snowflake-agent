# Snowflake standards for converted code

Every conversion follows these rules. The agent gets this file in its context, and
`scripts/generate_snowflake_ddl.py` applies the type rules in code, so table definitions
never depend on the model getting them right.

## Naming
- Unquoted identifiers only, UPPER_SNAKE_CASE. Never use double-quoted names.
- Tables keep their Oracle names.
- Package members become `<PACKAGE>_<MEMBER>`, e.g. `RATING_PKG.CALC_PREMIUMS` → `RATING_CALC_PREMIUMS`.
- Standalone procedures keep their names.

## Type mapping (Oracle → Snowflake)
| Oracle | Snowflake | Why |
|---|---|---|
| `VARCHAR2(n)`, `NVARCHAR2(n)` | `VARCHAR(n)` | |
| `CHAR(n)` | `VARCHAR(n)` | Snowflake does not blank-pad CHAR; comparisons can change |
| `NUMBER(p,s)` | `NUMBER(p,s)` | |
| `NUMBER(p)` | `NUMBER(p,0)` | |
| `NUMBER` (no precision), name ends in `_ID` | `NUMBER(38,0)` | identifiers are integers |
| `NUMBER` (no precision), anything else | `NUMBER(38,10)` + `REVIEW_SCALE` flag | Snowflake `NUMBER` alone means scale 0 and would silently drop decimals |
| `DATE` | `TIMESTAMP_NTZ(0)` | Oracle DATE carries a time; Snowflake DATE does not |
| `TIMESTAMP(n)` | `TIMESTAMP_NTZ(n)` | |
| `CLOB` | `VARCHAR` | |
| anything else | stop and flag `MANUAL_REVIEW` | never guess a type |

## Semantics that must be preserved
- **Empty string vs NULL.** Oracle stores `''` as NULL. Any extract from Oracle has no empty
  strings, so loaders turn `''` into NULL.
- **String concatenation.** Oracle `||` ignores NULLs; Snowflake `||` returns NULL. Wrap every
  nullable operand in `COALESCE(x, '')` so the result matches Oracle exactly, including any
  double spaces. Fixing the output format is a business decision, not a migration one.
- **Variables.** Declare every numeric variable with an explicit scale.
- **Ordering.** Any `ORDER BY` that feeds `ROW_NUMBER`, `ROWNUM` or "first row" logic gets a
  unique tiebreaker (the primary key).
- **Current time.** Never `SYSDATE` / `CURRENT_TIMESTAMP` inside logic that is compared; pass the
  run timestamp in as a parameter.

## Converting PL/SQL constructs
| PL/SQL | Snowflake |
|---|---|
| cursor loop doing row-by-row DML | one set-based `INSERT ... SELECT` / `MERGE` |
| `SELECT ... INTO` + `WHEN NO_DATA_FOUND` default | `LEFT JOIN` + `COALESCE(value, default)` |
| custom exception per row | `CASE` expression producing the status column |
| package variables (session state) | procedure parameters, or a config table keyed by run |
| `EXECUTE IMMEDIATE` on an object name | `IDENTIFIER(:name)` (safe binding, no string building) |
| `COMMIT` inside the procedure | remove; Snowflake Scripting runs statements in autocommit unless a transaction is opened |

## Output rules for the agent
- Return exactly one SQL script in a single ```sql fenced block and nothing else.
- The script must start with `CREATE OR REPLACE`.
- Do not create or alter tables; they already exist.
