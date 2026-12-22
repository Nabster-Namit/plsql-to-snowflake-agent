"""Convert a PL/SQL file to Snowflake with an LLM, verify it against Oracle, retry on failure.

Loop per object:
  build context (standards + catalog + matching lessons) -> LLM (Cortex / Ollama / Anthropic) -> extract SQL
  -> deploy + run on Snowflake -> harness compare with Oracle output
  -> pass: done (and save a lesson if an earlier attempt failed)
  -> fail: feed errors/differences back, up to MAX_ATTEMPTS, then MANUAL_REVIEW

Usage:
  python -m agent.convert oracle/procs/rating_pkg.sql               # with context files
  python -m agent.convert oracle/procs/rating_pkg.sql --no-context  # baseline: bare prompt
"""

import json
import os
import pathlib
import re
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))   # scripts/ modules import each other by bare name

import run_snowflake  # noqa: E402
from agent import lessons  # noqa: E402
from harness.compare import compare, summary  # noqa: E402

MAX_ATTEMPTS = 3
OUT = ROOT / "out" / "agent"
ORACLE_RESULT = ROOT / "out" / "oracle" / "premium_results.csv"
# LLM_PROVIDER: cortex (default) | ollama (local, free) | anthropic (API key)
PROVIDER = os.environ.get("LLM_PROVIDER", "cortex")
# Cortex models tried in order until one works in this account/region
MODELS = [m for m in [os.environ.get("CORTEX_MODEL")] if m] + [
    "claude-sonnet-4-5", "claude-4-sonnet", "claude-3-7-sonnet", "claude-3-5-sonnet",
    "snowflake-llama-3.3-70b", "llama3.1-70b", "mistral-large2"]

INTERFACE = """Target interface (the test calls exactly this):
- FUNCTION RATING_HOLDER_NAME(P_FIRST VARCHAR, P_MIDDLE VARCHAR, P_LAST VARCHAR) RETURNS VARCHAR
- PROCEDURE RATING_CALC_PREMIUMS(P_RUN_ID NUMBER(38,0), P_TAX_RATE NUMBER(9,4)) RETURNS VARCHAR, LANGUAGE SQL
  It must replace rows for P_RUN_ID in PREMIUM_RESULTS.
Separate statements with a line containing only '/'.
If this is a retry, the first line of the script must be a comment: -- FIX: <one line on what you changed>"""


BARE_SYSTEM = "You convert Oracle PL/SQL to Snowflake SQL / Snowflake Scripting. The tables already exist."


def system_prompt():
    # stable content first so the prefix can be cached across attempts
    standards = (ROOT / "agent_context" / "standards.md").read_text()
    catalog = (ROOT / "docs" / "catalog.json").read_text()
    return ("You convert Oracle PL/SQL to Snowflake SQL / Snowflake Scripting. The tables already exist.\n\n"
            f"# Standards\n{standards}\n\n# Catalog (Oracle schema)\n{catalog}")


def user_prompt(plsql, tags, lesson_blocks, feedback):
    parts = [INTERFACE]
    if tags:
        parts.append(f"\n# Constructs detected: {', '.join(tags)}")
    if lesson_blocks:
        parts.append("\n# Lessons from earlier conversions (verified)\n" + "\n\n".join(lesson_blocks))
    parts.append(f"\n# Oracle PL/SQL to convert\n```sql\n{plsql}\n```")
    if feedback:
        parts.append("\n# Your previous attempt failed. Fix exactly these problems:\n" + feedback)
    return "\n".join(parts)


def call_llm(cur, system, user):
    """Returns (model, text, usage, latency_ms). One function, so the provider is swappable."""
    t0 = time.time()
    if PROVIDER == "ollama":
        model, text, usage = call_ollama(system, user)
    elif PROVIDER == "anthropic":
        model, text, usage = call_anthropic(system, user)
    else:
        model, text, usage = call_cortex(cur, system, user)
    return model, text, usage, int((time.time() - t0) * 1000)


def call_cortex(cur, system, user):
    # Legacy CORTEX.COMPLETE is blocked on new accounts. AI_COMPLETE with model_parameters/
    # show_details is blocked on trial accounts, so fall back to the plain (model, prompt) form.
    prompt = f"{system}\n\n---\n\n{user}"
    forms = [
        ("detailed", """SELECT AI_COMPLETE(model => %s, prompt => %s,
                           model_parameters => {'temperature': 0, 'max_tokens': 4096},
                           show_details => TRUE)"""),
        ("plain", "SELECT AI_COMPLETE(%s, %s)"),
    ]
    last_error = None
    for model in MODELS:
        for name, sql in forms:
            try:
                cur.execute(sql, (model, prompt))
                raw = cur.fetchone()[0]
                if raw is None:
                    raise RuntimeError("empty response")
                if name == "detailed":
                    raw = json.loads(raw) if isinstance(raw, str) else raw
                    return model, raw["choices"][0]["messages"], raw.get("usage", {})
                return model, raw, {"prompt_chars": len(prompt)}
            except Exception as e:
                last_error = e
                print(f"  {model} ({name}): {str(e).splitlines()[0][:110]}")
    raise RuntimeError(f"no Cortex model available: {last_error}")


def call_ollama(system, user):
    model = os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:7b")
    body = {"model": model, "stream": False, "options": {"temperature": 0, "num_ctx": 16384},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    req = urllib.request.Request("http://localhost:11434/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        out = json.load(r)
    return model, out["message"]["content"], {"prompt_tokens": out.get("prompt_eval_count"),
                                               "completion_tokens": out.get("eval_count")}


def call_anthropic(system, user):
    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    body = {"model": model, "max_tokens": 4096, "temperature": 0, "system": system,
            "messages": [{"role": "user", "content": user}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "anthropic-version": "2023-06-01",
                                  "x-api-key": os.environ["ANTHROPIC_API_KEY"]})
    with urllib.request.urlopen(req, timeout=600) as r:
        out = json.load(r)
    return model, out["content"][0]["text"], out.get("usage", {})


def extract_sql(text):
    """Lenient: models often add prose or several fences. Take the largest ```sql block."""
    blocks = re.findall(r"```(?:sql)?\s*\n(.*?)```", text, re.S | re.I)
    sql = max(blocks, key=len) if blocks else text
    sql = sql.strip()
    if "\n/\n" not in f"\n{sql}\n":
        # no '/' separators: split before each top-level CREATE
        sql = re.sub(r"(?m)^(?=CREATE\s+OR\s+REPLACE)", "/\n", sql).lstrip("/\n")
    if not re.search(r"RATING_CALC_PREMIUMS", sql, re.I):
        raise ValueError("output does not define RATING_CALC_PREMIUMS")
    return sql + "\n/\n"


def fix_note(sql):
    m = re.match(r"\s*--\s*FIX:\s*(.+)", sql)
    return m.group(1).strip() if m else "(no FIX note)"


def symptom_of(feedback):
    """Short symptom for the lessons file: the first few diff lines, or the error."""
    lines = [l.strip() for l in (feedback or "").splitlines()]
    diffs = [l for l in lines if l.startswith("policy_id=")] or [l for l in lines if l.startswith("Error")]
    return "; ".join(diffs[:3])[:300] or "unknown"


def trace(record):
    with open(OUT / "traces.jsonl", "a") as f:
        f.write(json.dumps(record) + "\n")


def convert(plsql_path, use_context=True):
    OUT.mkdir(parents=True, exist_ok=True)
    plsql = (ROOT / plsql_path).read_text()
    obj = os.path.basename(plsql_path).replace(".sql", "").upper()
    run_id = time.strftime("%Y%m%d-%H%M%S")
    mode = "context" if use_context else "no_context"
    tags = lessons.tags_for(plsql)
    # baseline run: no standards, no catalog, no lessons, no construct hints
    lesson_blocks = lessons.relevant(tags) if use_context else []
    system = system_prompt() if use_context else BARE_SYSTEM
    prompt_tags = tags if use_context else []
    feedback, failures = None, []

    for attempt in range(1, MAX_ATTEMPTS + 1):
        record = {"run_id": run_id, "mode": mode, "object": obj, "attempt": attempt,
                  "tags": tags, "lessons_used": len(lesson_blocks)}
        with run_snowflake.connect() as conn:
            model, reply, usage, ms = call_llm(conn.cursor(), system, user_prompt(plsql, prompt_tags, lesson_blocks, feedback))
        record.update(model=model, latency_ms=ms, usage=usage)
        label = f"{run_id}_{mode}_attempt{attempt}"
        attempt_file = OUT / f"{obj.lower()}_{label}.sql"
        try:
            sql = extract_sql(reply)
            attempt_file.write_text(sql)
            run_snowflake.main(attempt_file, f"agent/{label}")
            result = compare(ORACLE_RESULT, ROOT / "out" / "snowflake" / "agent" / label / "premium_results.csv")
            passed, feedback = result["equivalent"], summary(result)
            record["differences"] = len(result["differences"])
        except Exception as e:  # bad output, compile or runtime error: all go back to the model
            attempt_file.write_text(reply)
            passed, feedback = False, f"Error: {e}"
            record["error"] = str(e)[:500]
        record["passed"] = passed
        trace(record)
        print(f"attempt {attempt} [{model}, {ms} ms]: {'PASS' if passed else 'FAIL'}")

        if passed:
            if failures:
                try:
                    lessons.save_lesson(tags, obj, failures[-1], fix_note(sql))
                    print("lesson saved")
                except NotImplementedError:
                    print("lesson not saved: save_lesson() not implemented yet")
            suffix = "" if use_context else "_no_context"
            (ROOT / "snowflake" / "procs" / f"agent_{obj.lower()}{suffix}.sql").write_text(sql)
            return {"run_id": run_id, "mode": mode, "object": obj, "status": "PASS", "attempts": attempt}
        failures.append(symptom_of(feedback))
        print(feedback)

    return {"run_id": run_id, "mode": mode, "object": obj, "status": "MANUAL_REVIEW", "attempts": MAX_ATTEMPTS}


if __name__ == "__main__":
    result = convert(sys.argv[1], use_context="--no-context" not in sys.argv)
    (OUT / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
