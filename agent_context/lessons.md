# Lessons

Written by the agent harness, not by hand. A lesson is added only when a conversion **failed,
was retried, and then passed** the Oracle-vs-Snowflake comparison, so nothing unverified is
ever remembered. Before each conversion the harness includes the lessons whose error type
matches the procedure's constructs.

Format, one block per lesson:

```
## <error_type> | <object> | <date>
symptom: what the comparison showed
fix: what changed in the converted code
```
