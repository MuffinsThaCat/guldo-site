"""Restricted read-only text-to-SQL bound to one private seeded table instance."""
import re

import agent_core
from agent_domains import regulated
from agent_domains.regulated import SIZE_RANGE, SIZE_STEP, SEALED_DRAWS, no_tools as tool_specs, no_tool_env as make_env

NAME = "textsql"
VERSION = "textsql-v2"
DOC = "Translate one natural-language request into a restricted read-only SQL query whose result is checked on a private seeded table."
MAX_SQL_CHARS = 1000
SCHEMA = "records(case_id TEXT, id TEXT PRIMARY KEY, region TEXT, category TEXT, score INTEGER, amount INTEGER, active BOOLEAN, note TEXT)"


def _execute(kind, params, rows):
    if kind == "ids":
        case_id, region, threshold = params
        return sorted(row["id"] for row in rows if row["case_id"] == case_id and row["region"] == region and row["score"] >= threshold)
    if kind == "count":
        case_id, category = params
        return sum(row["case_id"] == case_id and row["category"] == category for row in rows)
    if kind == "sum":
        case_id, region, active = params
        return sum(row["amount"] for row in rows if row["case_id"] == case_id and row["region"] == region and row["active"] is active)
    if kind == "group":
        case_id, threshold = params
        counts = {}
        for row in rows:
            if row["case_id"] == case_id and row["score"] >= threshold:
                counts[row["region"]] = counts.get(row["region"], 0) + 1
        return [[key, counts[key]] for key in sorted(counts)]
    raise ValueError("unknown query kind")


def _parse(sql):
    if not isinstance(sql, str) or not 1 <= len(sql) <= MAX_SQL_CHARS or any(ord(c) > 127 for c in sql):
        raise ValueError("SQL must be bounded ASCII text")
    text = sql.strip()
    if text.endswith(";"):
        text = text[:-1].rstrip()
    if ";" in text or "--" in text or "/*" in text or "*/" in text:
        raise ValueError("only one comment-free statement is allowed")
    patterns = (
        ("ids", r"SELECT id FROM records WHERE case_id = '(q-[0-9a-f]{16})' AND region = '([a-z]+)' AND score >= (\d+) ORDER BY id"),
        ("count", r"SELECT COUNT\(\*\) FROM records WHERE case_id = '(q-[0-9a-f]{16})' AND category = '([a-z]+)'"),
        ("sum", r"SELECT SUM\(amount\) FROM records WHERE case_id = '(q-[0-9a-f]{16})' AND region = '([a-z]+)' AND active = (true|false)"),
        ("group", r"SELECT region, COUNT\(\*\) FROM records WHERE case_id = '(q-[0-9a-f]{16})' AND score >= (\d+) GROUP BY region ORDER BY region"),
    )
    for kind, pattern in patterns:
        match = re.fullmatch(pattern, text, re.I)
        if match:
            values = list(match.groups())
            values[0] = values[0].lower()
            if kind in ("ids", "count", "sum"):
                values[1] = values[1].lower()
            if kind in ("ids", "group"):
                values[-1] = int(values[-1])
            if kind == "sum":
                values[-1] = values[-1].lower() == "true"
            return kind, tuple(values)
    raise ValueError("query is outside the supported read-only SQL subset")


def derive(seed, size, style=None):
    if type(size) is not int or size not in range(2, 9, 2):
        raise ValueError("size must be one of 2, 4, 6, 8")
    r, surface = agent_core.Rng(seed), regulated.style_values(style)
    case_id = "q-%016x" % r.u64()
    rows = []
    for i in range(12 + 4 * size):
        region = r.choice(surface["regions"])
        # Category is correlated with region but not identical; uniform-data shortcuts fail.
        category = surface["categories"][(surface["regions"].index(region) + r.randint(0, 1)) % len(surface["categories"])]
        rows.append({"case_id": case_id, "id": "R-%03d-%04d" % (i, r.randint(0, 9999)), "region": region,
                     "category": category, "score": r.randint(0, 100),
                     "amount": r.randint(10, 5000), "active": bool(r.randint(0, 1)),
                     "note": r.choice(surface["names"]) + "-" + str(r.randint(0, 99))})
    shape = r.randint(0, 3)
    if shape == 0:
        params = (case_id, r.choice(surface["regions"]), r.randint(25, 85))
        question = "List the ids in ascending id order for case %s records in region %s with score at least %d." % params
        sql = "SELECT id FROM records WHERE case_id = '%s' AND region = '%s' AND score >= %d ORDER BY id" % params
        kind = "ids"
    elif shape == 1:
        params = (case_id, r.choice(surface["categories"]))
        question = "Count the case %s records whose category is %s." % params
        sql = "SELECT COUNT(*) FROM records WHERE case_id = '%s' AND category = '%s'" % params
        kind = "count"
    elif shape == 2:
        params = (case_id, r.choice(surface["regions"]), bool(r.randint(0, 1)))
        question = "Return the sum of amount for case %s records in region %s whose active value is %s." % (params[0], params[1], str(params[2]).lower())
        sql = "SELECT SUM(amount) FROM records WHERE case_id = '%s' AND region = '%s' AND active = %s" % (params[0], params[1], str(params[2]).lower())
        kind = "sum"
    else:
        params = (case_id, r.randint(25, 85))
        question = "For case %s records with score at least %d, count rows by region and order the groups by region." % params
        sql = "SELECT region, COUNT(*) FROM records WHERE case_id = '%s' AND score >= %d GROUP BY region ORDER BY region" % params
        kind = "group"
    return {"public": {"case": case_id, "schema": SCHEMA, "question": question, "supported_subset": "one SELECT over records; the requested projection, WHERE, GROUP BY and ORDER BY only"},
            "private": {"rows": rows, "kind": kind, "params": list(params), "answer": _execute(kind, params, rows), "reference_sql": sql}}


def prompt(public):
    return ("Write one read-only SQL query for the request. Return SQL only. No comments, subqueries, aliases, expressions, extra statements or write operations are supported. "
            "Use exactly the requested projection and ordering.\nSchema: %s\nQuestion: %s" % (public["schema"], public["question"]))


def reference_answer(instance):
    return instance["private"]["reference_sql"]


def verify(instance, answer, calls):
    try:
        kind, params = _parse(answer)
        expected = (instance["private"]["kind"], tuple(instance["private"]["params"]))
        if (kind, params) != expected:
            return False, "query does not express the requested filters and projection"
        got = _execute(kind, params, instance["private"]["rows"])
    except (ValueError, TypeError, OverflowError):
        return False, "SQL is outside the supported safe subset"
    ok = got == instance["private"]["answer"]
    return ok, "ok" if ok else "query result does not match the requested result"


def public_sql(question):
    patterns = (
        (r"List the ids in ascending id order for case (q-[0-9a-f]{16}) records in region ([a-z]+) with score at least (\d+)\.",
         lambda m: "SELECT id FROM records WHERE case_id = '%s' AND region = '%s' AND score >= %s ORDER BY id" % m.groups()),
        (r"Count the case (q-[0-9a-f]{16}) records whose category is ([a-z]+)\.",
         lambda m: "SELECT COUNT(*) FROM records WHERE case_id = '%s' AND category = '%s'" % m.groups()),
        (r"Return the sum of amount for case (q-[0-9a-f]{16}) records in region ([a-z]+) whose active value is (true|false)\.",
         lambda m: "SELECT SUM(amount) FROM records WHERE case_id = '%s' AND region = '%s' AND active = %s" % m.groups()),
        (r"For case (q-[0-9a-f]{16}) records with score at least (\d+), count rows by region and order the groups by region\.",
         lambda m: "SELECT region, COUNT(*) FROM records WHERE case_id = '%s' AND score >= %s GROUP BY region ORDER BY region" % m.groups()),
    )
    for pattern, build in patterns:
        match = re.fullmatch(pattern, question)
        if match:
            return build(match)
    raise ValueError("unsupported public question")
