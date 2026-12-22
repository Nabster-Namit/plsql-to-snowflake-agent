"""Lessons memory: agent_context/lessons.md.

A lesson is written only after a failed attempt is followed by a passing one, so the file
never holds an unverified fix. Lessons are matched to new work by construct tags.
"""

import datetime
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]

LESSONS = ROOT / "agent_context" / "lessons.md"

# PL/SQL constructs we know cause conversion trouble -> tag
CONSTRUCTS = {
    "CURSOR_LOOP": r"\bCURSOR\b|\bFOR\s+\w+\s+IN\b",
    "NO_DATA_FOUND": r"\bNO_DATA_FOUND\b",
    "PACKAGE_STATE": r"\bPACKAGE\b",
    "CONCAT_NULL": r"\|\|",
    "EXECUTE_IMMEDIATE": r"\bEXECUTE\s+IMMEDIATE\b",
    "CUSTOM_EXCEPTION": r"\bEXCEPTION\s*;",
}


def tags_for(plsql):
    return sorted(t for t, pattern in CONSTRUCTS.items() if re.search(pattern, plsql, re.I))


def relevant(tags):
    """Lesson blocks whose header shares at least one tag."""
    if not LESSONS.exists():
        return []
    blocks = re.split(r"(?m)^## ", LESSONS.read_text())[1:]
    out = []
    for b in blocks:
        header = b.splitlines()[0]
        if header.startswith("<"):          # the format example in the file header
            continue
        block_tags = {t.strip() for t in header.split("|")[0].split(",")}
        if block_tags & set(tags):
            out.append("## " + b.strip())
    return out


def save_lesson(tags, obj, symptom, fix):
    """Append one lesson to LESSONS.

    Block format (see agent_context/lessons.md):
        ## <tags joined by ', '> | <obj> | <today as YYYY-MM-DD>
        symptom: <symptom>
        fix: <fix>
    followed by a blank line.
    """
    with open(LESSONS, "a") as f:
        f.write(f"## {', '.join(tags)} | {obj} | {today()}\n")
        f.write(f"symptom: {symptom}\n")
        f.write(f"fix: {fix}\n\n")


def today():
    return datetime.date.today().isoformat()
