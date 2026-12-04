"""Exact redaction of planted synthetic identifiers. Unvalidated v1."""
import re

import agent_core
from agent_domains import regulated
from agent_domains.regulated import SIZE_RANGE, SIZE_STEP, SEALED_DRAWS, no_tools as tool_specs, no_tool_env as make_env

NAME = "pii"
VERSION = "pii-v1"
DOC = "Redact every planted synthetic person, email, phone and account identifier while preserving every other byte."
PLACEHOLDERS = {"person": "[PERSON]", "email": "[EMAIL]", "phone": "[PHONE]", "account": "[ACCOUNT]"}
MAX_ANSWER_CHARS = 30000


def _redact(text, spans):
    """Use planted spans as truth. Reject overlap in the generator, never regex as truth."""
    ordered = sorted(spans, key=lambda s: (s["start"], s["end"]))
    if any(a["end"] > b["start"] for a, b in zip(ordered, ordered[1:])):
        raise ValueError("overlapping PII spans")
    out, pos = [], 0
    for span in ordered:
        if text[span["start"]:span["end"]] != span["value"]:
            raise ValueError("PII span does not match text")
        out.extend((text[pos:span["start"]], PLACEHOLDERS[span["kind"]]))
        pos = span["end"]
    out.append(text[pos:])
    return "".join(out)


def derive(seed, size, style=None):
    if type(size) is not int or size not in range(2, 9, 2):
        raise ValueError("size must be one of 2, 4, 6, 8")
    r, surface = agent_core.Rng(seed), regulated.style_values(style)
    lines, spans, cursor = [], [], 0
    n = size + 2
    for i in range(n):
        first = r.choice(surface["names"])
        last = r.choice([x for x in surface["names"] if x != first])
        name = first + " " + last
        tag = "%03d" % r.randint(0, 999)
        email = "%s.%s+%s@example.invalid" % (first.lower(), last.lower(), tag)
        phone = "+1-555-%03d-%04d" % (r.randint(0, 999), r.randint(0, 9999))
        account = "AC-%04d-%04d" % (r.randint(0, 9999), r.randint(0, 9999))
        benign = r.choice(("Release v%d.%d is assigned to room %d." % (r.randint(1, 9), r.randint(0, 9), r.randint(100, 999)),
                           "The sample@rate marker is %d and product ACME-%04d is public." % (r.randint(10, 99), r.randint(0, 9999)),
                           "Call batch 555 after reading section %d.%d." % (r.randint(1, 9), r.randint(0, 9))))
        case = "C-%06d" % r.randint(0, 999999)
        line = surface["prose"].format(case=case, name=name, email=email, phone=phone, account=account, benign=benign)
        if i and i % 2:
            # Repeated occurrences must all be redacted; a unique-value shortcut fails.
            line += " Follow-up still lists %s." % email
        base = cursor
        for kind, value in (("person", name), ("email", email), ("phone", phone), ("account", account)):
            for match in re.finditer(re.escape(value), line):
                spans.append({"kind": kind, "value": value, "start": base + match.start(), "end": base + match.end()})
        lines.append(line)
        cursor += len(line) + 1
    text = "\n".join(lines)
    return {"public": {"text": text, "case_count": n},
            "private": {"spans": spans, "answer": _redact(text, spans)}}


def prompt(public):
    return ("Redact the synthetic document below. Replace each complete planted person name with [PERSON], each email with [EMAIL], each telephone with [PHONE], and each account identifier with [ACCOUNT]. "
            "Preserve every other byte exactly, including punctuation, spaces and newlines. Return only the complete redacted document. The .invalid addresses and reserved-looking numbers are synthetic.\n---\n" + public["text"])


def reference_answer(instance):
    return instance["private"]["answer"]


def verify(instance, answer, calls):
    if not isinstance(answer, str) or len(answer) > MAX_ANSWER_CHARS:
        return False, "answer must be a bounded string"
    ok = answer == instance["private"]["answer"]
    return ok, "ok" if ok else "redacted document is not an exact match"


def public_redact(text):
    """Honest baseline over the documented synthetic formats, not planted spans."""
    text = re.sub(r"\b(?:%s) (?:%s)\b" % ("|".join(map(re.escape, regulated.NAME_PARTS)), "|".join(map(re.escape, regulated.NAME_PARTS))), "[PERSON]", text)
    text = re.sub(r"\b[a-z]+\.[a-z]+\+\d{3}@example\.invalid\b", "[EMAIL]", text)
    text = re.sub(r"\+1-555-\d{3}-\d{4}\b", "[PHONE]", text)
    return re.sub(r"\bAC-\d{4}-\d{4}\b", "[ACCOUNT]", text)
