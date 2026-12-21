# plsql-to-snowflake-agent

Converting Oracle PL/SQL to Snowflake and **proving** the converted code gives the same answers.

Work in progress. Current state: a small insurance-rating schema in a local Oracle Free
container, with a PL/SQL package that computes premiums, and a script that loads it, runs it and
dumps the output so it can later be compared with Snowflake.

## Run the Oracle side

```bash
docker run -d --name oracle -p 1521:1521 -e ORACLE_PASSWORD=Prep123 \
  -e APP_USER=prep -e APP_USER_PASSWORD=prep123 gvenzl/oracle-free:23-slim
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python scripts/run_oracle.py
```

Output lands in `out/oracle/`.
