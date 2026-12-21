"""Read Oracle's data dictionary and write a catalog of tables, columns, keys and PL/SQL
dependencies.

Outputs:
  docs/catalog.json   - machine-readable; the agent and the DDL generator read it
  docs/data_model.md  - human-readable design doc with an ER diagram for Snowflake users

Why: the agent should never guess a column name or type, conversion has to follow dependency
order, and Snowflake does not enforce primary/foreign keys, so the relationships need to be
written down somewhere people can see them.
"""

import decimal
import json
import pathlib

from run_oracle import ROOT, connect

DOCS = ROOT / "docs"


def fetch(cur, sql, **binds):
    cur.execute(sql, binds)
    cols = [d[0].lower() for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def oracle_type(c):
    t = c["data_type"]
    if t == "NUMBER":
        if c["data_precision"] is None:
            return "NUMBER"
        return f"NUMBER({c['data_precision']},{c['data_scale'] or 0})"
    if t in ("VARCHAR2", "CHAR", "NVARCHAR2"):
        return f"{t}({c['char_length']})"
    return t


def build_catalog(cur):
    tables = {}
    for t in fetch(cur, "SELECT table_name FROM user_tables ORDER BY table_name"):
        name = t["table_name"]
        cols = fetch(cur, """
            SELECT column_name, data_type, data_precision, data_scale, char_length, nullable
            FROM user_tab_columns WHERE table_name = :t ORDER BY column_id""", t=name)
        tables[name] = {
            "columns": [
                {"name": c["column_name"], "oracle_type": oracle_type(c),
                 "data_type": c["data_type"], "precision": c["data_precision"],
                 "scale": c["data_scale"], "length": c["char_length"],
                 "nullable": c["nullable"] == "Y"}
                for c in cols
            ],
            "primary_key": [],
            "foreign_keys": [],
        }

    keys = fetch(cur, """
        SELECT c.table_name, c.constraint_name, c.constraint_type,
               cc.column_name, cc.position,
               rc.table_name AS ref_table, rcc.column_name AS ref_column
        FROM user_constraints c
        JOIN user_cons_columns cc ON cc.constraint_name = c.constraint_name
        LEFT JOIN user_constraints rc ON rc.constraint_name = c.r_constraint_name
        LEFT JOIN user_cons_columns rcc ON rcc.constraint_name = c.r_constraint_name
                                       AND rcc.position = cc.position
        WHERE c.constraint_type IN ('P', 'R')
        ORDER BY c.table_name, c.constraint_name, cc.position""")
    fks = {}
    for k in keys:
        if k["table_name"] not in tables:
            continue
        if k["constraint_type"] == "P":
            tables[k["table_name"]]["primary_key"].append(k["column_name"])
        else:
            fk = fks.setdefault(k["constraint_name"], {
                "table": k["table_name"], "columns": [],
                "references_table": k["ref_table"], "references_columns": []})
            fk["columns"].append(k["column_name"])
            fk["references_columns"].append(k["ref_column"])
    for name, fk in fks.items():
        tables[fk["table"]]["foreign_keys"].append({
            "name": name, "columns": fk["columns"],
            "references_table": fk["references_table"],
            "references_columns": fk["references_columns"]})

    plsql = {}
    for o in fetch(cur, """
            SELECT object_name, object_type FROM user_objects
            WHERE object_type IN ('PACKAGE', 'PROCEDURE', 'FUNCTION')
            ORDER BY object_name"""):
        deps = fetch(cur, """
            SELECT DISTINCT referenced_name FROM user_dependencies
            WHERE name = :n AND referenced_type = 'TABLE' AND referenced_owner = USER
            ORDER BY referenced_name""", n=o["object_name"])
        plsql[o["object_name"]] = {
            "type": o["object_type"],
            "depends_on_tables": [d["referenced_name"] for d in deps]}

    return {"tables": tables, "plsql_objects": plsql,
            "table_load_order": load_order(tables)}


def load_order(tables):
    """Parents before children (topological sort on foreign keys)."""
    order, done = [], set()

    def visit(t, path=()):
        if t in done:
            return
        if t in path:
            raise ValueError(f"foreign key cycle through {t}")
        for fk in tables[t]["foreign_keys"]:
            if fk["references_table"] in tables:
                visit(fk["references_table"], path + (t,))
        done.add(t)
        order.append(t)

    for t in sorted(tables):
        visit(t)
    return order


def data_model_md(cat):
    lines = ["# Data model", "",
             "Generated from Oracle's data dictionary by `scripts/extract_catalog.py`. Do not edit by hand.", "",
             "> Snowflake accepts PRIMARY KEY and FOREIGN KEY constraints but does **not enforce** them",
             "> (only NOT NULL is enforced). This page and the harness checks are what keep the",
             "> relationships honest after migration.", "",
             "```mermaid", "erDiagram"]
    for name, t in cat["tables"].items():
        for fk in t["foreign_keys"]:
            lines.append(f"  {fk['references_table']} ||--o{{ {name} : \"{', '.join(fk['columns'])}\"")
    for name, t in cat["tables"].items():
        lines.append(f"  {name} {{")
        for c in t["columns"]:
            tag = " PK" if c["name"] in t["primary_key"] else (
                " FK" if any(c["name"] in fk["columns"] for fk in t["foreign_keys"]) else "")
            lines.append(f"    {c['data_type']} {c['name']}{tag}")
        lines.append("  }")
    lines += ["```", "", "## Tables (in load order)", ""]
    for name in cat["table_load_order"]:
        t = cat["tables"][name]
        lines += [f"### {name}", "", "| Column | Oracle type | Nullable |", "|---|---|---|"]
        lines += [f"| {c['name']} | {c['oracle_type']} | {'yes' if c['nullable'] else 'no'} |" for c in t["columns"]]
        lines.append("")
    lines += ["## PL/SQL objects", "", "| Object | Type | Reads/writes tables |", "|---|---|---|"]
    lines += [f"| {n} | {o['type']} | {', '.join(o['depends_on_tables']) or '-'} |" for n, o in cat["plsql_objects"].items()]
    return "\n".join(lines) + "\n"


def to_json(v):
    if isinstance(v, decimal.Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return str(v)


def main():
    DOCS.mkdir(exist_ok=True)
    with connect() as conn:
        cat = build_catalog(conn.cursor())
    (DOCS / "catalog.json").write_text(json.dumps(cat, indent=2, default=to_json) + "\n")
    (DOCS / "data_model.md").write_text(data_model_md(cat))
    print(f"catalog: {len(cat['tables'])} tables, {len(cat['plsql_objects'])} PL/SQL objects")
    print("load order:", " -> ".join(cat["table_load_order"]))


if __name__ == "__main__":
    main()
