"""Compare Oracle output (expected) with a Snowflake conversion's output.

Row counts, missing keys, numeric column sums, per-row hash on the key, and for mismatched rows
the column, both values and a diagnosis. Values are normalised first (1274.4 == 1274.4000000000).

Usage:
  python harness/compare.py out/oracle/premium_results.csv out/snowflake/hand/premium_results.csv
Exit code 0 = equivalent, 1 = differences found. The JSON report goes next to the Snowflake file.
"""

import csv
import hashlib
import json
import pathlib
import sys
from decimal import Decimal, InvalidOperation

KEY = "policy_id"


def norm(v):
    """Canonical form for comparing/hashing."""
    if v is None or v == "":
        return None if v is None else ""
    try:
        d = Decimal(v)
        return format(d.normalize(), "f") if d == d else v
    except InvalidOperation:
        return v


def read(path):
    with open(path) as f:
        rows = list(csv.DictReader(f))
    out = {}
    for r in rows:
        # CSV can't distinguish '' from NULL; treat both as NULL (Oracle has no '' anyway)
        r = {k: (None if v == "" else v) for k, v in r.items()}
        out[norm(r[KEY])] = {k: norm(v) for k, v in r.items()}
    return out


def row_hash(row):
    payload = "\x1f".join("\x00" if row[c] is None else str(row[c]) for c in sorted(row))
    return hashlib.sha256(payload.encode()).hexdigest()


def diagnose(a, b):
    if a is None or b is None:
        return "EMPTY_STRING_VS_NULL" if "" in (a, b) else "NULL_VS_VALUE"
    try:
        da, db = Decimal(a), Decimal(b)
        if round(da, 2) == round(db, 2):
            return "ROUNDING_BELOW_CENT"
        if abs(da - db) < 1:
            return "ROUNDING_OR_SCALE"
        return "NUMERIC_VALUE"
    except InvalidOperation:
        pass
    if a[:10] == b[:10] and len(a) >= 10 and (b.endswith("00:00:00") or a.endswith("00:00:00")):
        return "TIME_PART_LOST"
    if a.strip() == b.strip():
        return "WHITESPACE"
    return "TEXT_VALUE"


def numeric_sum(rows, col):
    total = Decimal(0)
    for r in rows.values():
        try:
            total += Decimal(r[col]) if r[col] is not None else 0
        except InvalidOperation:
            return None
    return total


def compare(oracle_csv, snowflake_csv):
    ora, snow = read(oracle_csv), read(snowflake_csv)
    cols = sorted(next(iter(ora.values())).keys()) if ora else []
    report = {
        "oracle_file": str(oracle_csv), "snowflake_file": str(snowflake_csv),
        "row_count": {"oracle": len(ora), "snowflake": len(snow)},
        "missing_in_snowflake": sorted(set(ora) - set(snow), key=str),
        "missing_in_oracle": sorted(set(snow) - set(ora), key=str),
        "column_sums": {}, "rows_compared": 0, "rows_matching": 0, "differences": [],
    }
    for c in cols:
        so, ss = numeric_sum(ora, c), numeric_sum(snow, c)
        if so is not None and ss is not None and c != KEY:
            report["column_sums"][c] = {"oracle": str(so), "snowflake": str(ss), "match": so == ss}
    for k in sorted(set(ora) & set(snow), key=str):
        report["rows_compared"] += 1
        if row_hash(ora[k]) == row_hash(snow[k]):
            report["rows_matching"] += 1
            continue
        for c in cols:
            if ora[k][c] != snow[k].get(c):
                report["differences"].append({
                    KEY: k, "column": c, "oracle": ora[k][c], "snowflake": snow[k].get(c),
                    "diagnosis": diagnose(ora[k][c], snow[k].get(c))})
    report["equivalent"] = (not report["differences"] and not report["missing_in_snowflake"]
                            and not report["missing_in_oracle"]
                            and report["row_count"]["oracle"] == report["row_count"]["snowflake"])
    return report


def summary(r):
    lines = [f"rows: oracle {r['row_count']['oracle']}, snowflake {r['row_count']['snowflake']}",
             f"rows matching by hash: {r['rows_matching']}/{r['rows_compared']}"]
    if r["missing_in_snowflake"]:
        lines.append(f"missing in snowflake: {r['missing_in_snowflake']}")
    if r["missing_in_oracle"]:
        lines.append(f"missing in oracle: {r['missing_in_oracle']}")
    for c, s in r["column_sums"].items():
        lines.append(f"sum({c}): oracle {s['oracle']} vs snowflake {s['snowflake']} {'OK' if s['match'] else 'DIFF'}")
    for d in r["differences"]:
        lines.append(f"  {KEY}={d[KEY]} {d['column']}: oracle={d['oracle']!r} snowflake={d['snowflake']!r} -> {d['diagnosis']}")
    lines.append("RESULT: EQUIVALENT" if r["equivalent"] else "RESULT: DIFFERENT")
    return "\n".join(lines)


def main():
    oracle_csv, snowflake_csv = map(pathlib.Path, sys.argv[1:3])
    r = compare(oracle_csv, snowflake_csv)
    (snowflake_csv.parent / "comparison.json").write_text(json.dumps(r, indent=2) + "\n")
    print(summary(r))
    sys.exit(0 if r["equivalent"] else 1)


if __name__ == "__main__":
    main()
