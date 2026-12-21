"""Load the schema, seed data and PL/SQL into the local Oracle container, run the rating
package, and write the results to out/oracle/ so they can be compared with Snowflake later."""

import csv
import os
import pathlib
import re

import oracledb
from dotenv import load_dotenv

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "out" / "oracle"
load_dotenv(ROOT / ".env")

# Return NUMBER columns as Decimal, not float: money must not pick up float rounding noise.
oracledb.defaults.fetch_decimals = True


def connect():
    return oracledb.connect(
        user=os.environ["ORACLE_USER"],
        password=os.environ["ORACLE_PASSWORD"],
        dsn=os.environ["ORACLE_DSN"],
    )


def strip_comments(sql):
    return "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))


def run_sql_file(cur, path):
    """Plain SQL file: one statement per ';'."""
    for stmt in strip_comments(path.read_text()).split(";"):
        if stmt.strip():
            cur.execute(stmt)


def run_plsql_file(cur, path):
    """PL/SQL file: blocks separated by a line holding only '/'. Blocks keep their own ';'."""
    for block in re.split(r"^\s*/\s*$", path.read_text(), flags=re.M):
        if strip_comments(block).strip():
            cur.execute(block.strip())
            check_compiled(cur)


def check_compiled(cur):
    cur.execute("SELECT name, type, line, text FROM user_errors ORDER BY name, sequence")
    errors = cur.fetchall()
    if errors:
        raise RuntimeError("PL/SQL compile errors:\n" + "\n".join(map(str, errors)))


def dump(cur, query, name):
    OUT.mkdir(parents=True, exist_ok=True)
    cur.execute(query)
    cols = [d[0].lower() for d in cur.description]
    with open(OUT / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(cur.fetchall())
    print(f"wrote out/oracle/{name}.csv")


def main():
    with connect() as conn:
        cur = conn.cursor()
        run_sql_file(cur, ROOT / "oracle" / "schema.sql")
        run_sql_file(cur, ROOT / "oracle" / "seed.sql")
        for proc in sorted((ROOT / "oracle" / "procs").glob("*.sql")):
            run_plsql_file(cur, proc)
            print(f"compiled {proc.name}")

        cur.callproc("rating_pkg.start_run", [1, 0.18])
        cur.callproc("rating_pkg.calc_premiums")

        # Source tables: these are what gets loaded into Snowflake, so both sides start from the same data.
        dump(cur, "SELECT * FROM country_rates ORDER BY country", "country_rates")
        dump(cur, "SELECT * FROM policies ORDER BY policy_id", "policies")
        # Output of the PL/SQL: the golden answers Snowflake has to reproduce.
        dump(cur, "SELECT * FROM premium_results ORDER BY policy_id", "premium_results")


if __name__ == "__main__":
    main()
