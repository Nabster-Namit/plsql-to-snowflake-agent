"""Load Oracle's source data into Snowflake, deploy a converted procedure file, run it, dump output.

Usage:
  python scripts/run_snowflake.py                                    # hand conversion -> out/snowflake/hand/
  python scripts/run_snowflake.py snowflake/procs/naive_rating.sql naive   # -> out/snowflake/naive/
"""

import csv
import os
import pathlib
import re
import sys

import snowflake.connector

from run_oracle import ROOT, OUT as ORACLE_OUT, load_dotenv  # noqa: F401  (loads .env)

OUT = ROOT / "out" / "snowflake"
SOURCE_TABLES = ["COUNTRY_RATES", "POLICIES"]   # loaded from Oracle's extract
OUTPUT_TABLE = "PREMIUM_RESULTS"


def connect():
    args = dict(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        role=os.environ.get("SNOWFLAKE_ROLE", "ACCOUNTADMIN"),
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH"),
    )
    if os.environ.get("SNOWFLAKE_PRIVATE_KEY_FILE"):
        args["private_key_file"] = os.environ["SNOWFLAKE_PRIVATE_KEY_FILE"]
    else:
        args["password"] = os.environ["SNOWFLAKE_PASSWORD"]
    conn = snowflake.connector.connect(**args)
    db, schema = os.environ.get("SNOWFLAKE_DATABASE", "MIGRATION_DEMO"), os.environ.get("SNOWFLAKE_SCHEMA", "RATING")
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS {db}")
    cur.execute(f"CREATE SCHEMA IF NOT EXISTS {db}.{schema}")
    cur.execute(f"USE SCHEMA {db}.{schema}")
    return conn


def run_statements(cur, path, sep):
    text = pathlib.Path(path).read_text()
    chunks = re.split(r"^\s*/\s*$", text, flags=re.M) if sep == "/" else text.split(";")
    for chunk in chunks:
        body = "\n".join(l for l in chunk.splitlines() if not l.strip().startswith("--")).strip()
        if body:
            cur.execute(body)


def load_source(cur, table):
    """Load from Oracle's extract. Oracle has no empty strings, so '' in the extract means NULL."""
    with open(ORACLE_OUT / f"{table.lower()}.csv") as f:
        rows = list(csv.reader(f))
    header, data = rows[0], rows[1:]
    data = [[None if v == "" else v for v in row] for row in data]
    cur.execute(f"TRUNCATE TABLE {table}")
    placeholders = ", ".join(["%s"] * len(header))
    cur.executemany(f"INSERT INTO {table} ({', '.join(header)}) VALUES ({placeholders})", data)
    print(f"loaded {len(data)} rows into {table}")


def dump(cur, query, name, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    cur.execute(query)
    cols = [d[0].lower() for d in cur.description]
    with open(out_dir / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(cur.fetchall())
    print(f"wrote {out_dir.relative_to(ROOT)}/{name}.csv")


def main(proc_file=None, label="hand"):
    proc_file = proc_file or ROOT / "snowflake" / "procs" / "rating.sql"
    with connect() as conn:
        cur = conn.cursor()
        run_statements(cur, ROOT / "snowflake" / "ddl.sql", ";")
        for t in SOURCE_TABLES:
            load_source(cur, t)
        run_statements(cur, proc_file, "/")
        cur.execute("CALL RATING_CALC_PREMIUMS(1, 0.18)")
        dump(cur, f"SELECT * FROM {OUTPUT_TABLE} ORDER BY POLICY_ID", "premium_results", OUT / label)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None, sys.argv[2] if len(sys.argv) > 2 else "hand")
