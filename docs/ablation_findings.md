# Context ablation: what the context files are worth

Same procedure (`oracle/procs/rating_pkg.sql`), same model (claude-sonnet-4-5 via Cortex
`AI_COMPLETE`), same harness, same 3-attempt budget. Only the prompt changes.

| Mode | Runs | Passed | Attempts per run | Completion tokens per run | Time per run |
|---|---|---|---|---|---|
| **context** (standards + catalog + lessons + construct tags) | 2 (+ first run) | 3 / 3, all on attempt 1 | 1 | ~507 | ~5 s |
| **no_context** (bare "convert this PL/SQL" prompt) | 2 | 0 / 2, both ended `MANUAL_REVIEW` | 3 | ~2,100 | ~20 s |

Full numbers: [results.md](results.md).

## What went wrong without context

Both baseline runs failed the same way, which suggests a systematic gap rather than bad luck:

1. **Attempt 1: line-by-line translation.** The model kept the Oracle shape: an explicit cursor,
   `OPEN / FETCH / EXIT WHEN c_pol%NOTFOUND`, which is not valid Snowflake Scripting.
   → compile error (`unexpected 'c_pol'`).
2. **Attempt 2: fixed the cursor syntax, kept the exception.** It switched to `FOR r IN c_pol DO`
   but still caught `WHEN NO_DATA_FOUND`, which does not exist in Snowflake.
   → compile error (`invalid identifier 'NO_DATA_FOUND'`).
3. **Attempt 3: emulated the exception, broke the scoping.** `WHEN OTHER THEN IF SQLCODE = 100`,
   with the cursor record referenced inside an embedded SQL statement.
   → runtime error (`invalid identifier 'R.COUNTRY'` / `'R.POLICY_ID'`).

The harness never got to compare data, because no attempt ran. But reading the attempts shows
**silent bugs waiting behind the compile errors**, which is why compiling is not the test:

- **Holder name:** `TRIM(CONCAT_WS(' ', first, middle, last))` reads as a faithful port, but Oracle
  returns `'Omar  Khan'` (two spaces) for a NULL middle name and this returns `'Omar Khan'`.
  The harness would flag it as `TEXT_VALUE` on 4 of 8 rows.
- **Scale:** `v_discount NUMBER; v_final NUMBER;` is `NUMBER(38,0)` in Snowflake, so every premium
  would be rounded to a whole number.

With the standards file the model went straight to the set-based shape (`INSERT ... SELECT`,
`LEFT JOIN` + `COALESCE` for the missing-rate default, `CASE` for the bad-risk status, `COALESCE`
on each name part) and matched Oracle on the first attempt.

## Takeaways

- The standards file encodes migration knowledge the model does not apply by default: prefer
  set-based rewrites, map `NO_DATA_FOUND` to joins, declare scale, keep Oracle's NULL semantics.
- Retries with error feedback fix **syntax** one error at a time; they did not discover the
  better design. Context changes the approach; feedback only patches it.
- The context run was ~4x cheaper in output tokens and time than the failed baseline.
- No lesson was saved: a lesson is written only when a failure is followed by a **verified pass**,
  and the baseline never passed. That is the intended behaviour.

## Caveats

One small package, one model, two runs per mode. It shows the direction, not a rate. A real
evaluation needs a regression set of procedures covering each construct.
