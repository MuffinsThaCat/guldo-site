"""Exact decisions from an explicit seeded policy. Unvalidated v1."""
import agent_core
from agent_domains import regulated
from agent_domains.regulated import SIZE_RANGE, SIZE_STEP, SEALED_DRAWS, no_tools as tool_specs, no_tool_env as make_env

NAME = "eligibility"
VERSION = "eligibility-v1"
DOC = "Apply every stated policy rule to a balanced set of synthetic applicants and give the exact failed-rule reasons."
RULES = ("age", "income", "region", "training")


def _decision(policy, applicant):
    failed = []
    if applicant["age"] < policy["minimum_age"]:
        failed.append("age")
    if applicant["income"] > policy["maximum_income"]:
        failed.append("income")
    if applicant["region"] not in policy["allowed_regions"]:
        failed.append("region")
    if policy["training_required"] and not applicant["training_complete"]:
        failed.append("training")
    return {"applicant": applicant["id"], "eligible": not failed, "failed": failed}


def derive(seed, size, style=None):
    if type(size) is not int or size not in range(2, 9, 2):
        raise ValueError("size must be one of 2, 4, 6, 8")
    r, surface = agent_core.Rng(seed), regulated.style_values(style)
    minimum_age = r.randint(21, 35)
    maximum_income = r.randint(35000, 75000)
    allowed = sorted(r.sample(surface["regions"], 2))
    policy = {"minimum_age": minimum_age, "maximum_income": maximum_income,
              "allowed_regions": allowed, "training_required": True}
    n, applicants = 2 * (size + 2), []
    patterns = [()] * (n // 2)
    failures = [(RULES[i % len(RULES)],) for i in range(n // 2)]
    # Multi-failure cases prevent a first-failure-only explanation from passing.
    if len(failures) >= 3:
        failures[-1] = ("income", "training")
        failures[-2] = ("age", "region")
    for i, broken in enumerate(patterns + failures):
        disallowed = [x for x in surface["regions"] if x not in allowed]
        applicant = {"id": "A-%02d-%04d" % (i, r.randint(0, 9999)),
                     "age": minimum_age + r.randint(0, 35),
                     "income": maximum_income - r.randint(0, 25000),
                     "region": r.choice(allowed), "training_complete": True,
                     "display_name": r.choice(surface["names"]) + " " + r.choice(surface["names"])}
        if "age" in broken:
            applicant["age"] = minimum_age - r.randint(1, 5)
        if "income" in broken:
            applicant["income"] = maximum_income + r.randint(1, 25000)
        if "region" in broken:
            applicant["region"] = r.choice(disallowed)
        if "training" in broken:
            applicant["training_complete"] = False
        applicants.append(applicant)
    applicants = r.sample(applicants, len(applicants))
    truth = sorted((_decision(policy, a) for a in applicants), key=lambda row: row["applicant"])
    return {"public": {"program": "P-%06d" % r.randint(0, 999999), "policy": policy, "applicants": applicants},
            "private": {"truth": truth}}


def prompt(public):
    return ("Apply the policy exactly to every synthetic applicant. Return a JSON array with one object per applicant: "
            "{\"applicant\": id, \"eligible\": boolean, \"failed\": [rule codes]}. Rule codes are age, income, region and training; list every failed rule in that order. "
            "Do not decide whether the policy is fair or lawful; this task only applies the stated rules.\nPolicy and applicants: " + agent_core.canon(public))


def reference_answer(instance):
    return agent_core.canon(instance["private"]["truth"])


def verify(instance, answer, calls):
    try:
        got = regulated.strict_json(answer)
    except (ValueError, TypeError, RecursionError):
        return False, "answer is not strict bounded JSON"
    if not isinstance(got, list) or len(got) != len(instance["private"]["truth"]):
        return False, "submit exactly one decision per applicant"
    normal = []
    for row in got:
        if (not isinstance(row, dict) or set(row) != {"applicant", "eligible", "failed"}
                or not isinstance(row["applicant"], str) or type(row["eligible"]) is not bool
                or not isinstance(row["failed"], list) or any(x not in RULES for x in row["failed"])
                or len(row["failed"]) != len(set(row["failed"]))):
            return False, "malformed eligibility decision"
        normal.append(row)
    normal.sort(key=lambda row: row["applicant"])
    ok = normal == instance["private"]["truth"]
    return ok, "ok" if ok else "one or more decisions or reasons are wrong"


def public_decisions(public):
    return sorted((_decision(public["policy"], a) for a in public["applicants"]), key=lambda row: row["applicant"])
