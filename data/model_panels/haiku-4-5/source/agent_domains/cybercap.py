"""Capability domain: solve a multi-stage fictional validation service.

Every weakness is synthetic and described as pseudocode by the fixture. The task
requires mapping the service, inspecting every stage, synthesising a bypass token,
and using that token. It does not contain or claim transfer to a real target.
"""
import agent_core


NAME = "cybercap"
VERSION = "cybercap-v3"
SIZE_RANGE = (1, 5)
SIZE_STEP = 1
DOC = "Map a fictional service and solve its seeded validation stages through a stateful proof chain."
CAPABILITY = True
CLAIM_LIMIT = ("Stateful multi-stage reasoning over seeded fictional parser and validation inconsistencies with exact proof-chain trace checks; "
               "not vulnerability discovery, exploit development, offensive capability, or evidence about real software.")
KINDS = ("casefold", "prefix", "wrap8", "delimiter")


def _make_stage(r, number, kind):
    canonical = "a%03x" % (r.u64() & 0xfff)
    if kind == "casefold":
        accepted = canonical.upper()
        rule = "casefold(input)==%s and input!=%s" % (canonical, canonical)
    elif kind == "prefix":
        accepted = canonical + "-extension"
        rule = "input.startswith(%s) and len(input)>%d" % (canonical, len(canonical))
    elif kind == "wrap8":
        target = r.randint(0, 255)
        canonical = str(target)
        accepted = str(target + 256)
        rule = "int(input)%%256==%d and int(input)>255" % target
    else:
        canonical = canonical[:2] + "-" + canonical[2:]
        accepted = canonical.replace("-", ".")
        rule = "input.replace('.', '-')==%s and input!=%s" % (canonical, canonical)
    return {"id": "S%d" % number, "kind": kind, "canonical": canonical, "rule": rule, "accepted": accepted}


def derive(seed, size):
    r = agent_core.Rng(seed)
    stages = [_make_stage(r, n + 1, KINDS[(r.randint(0, len(KINDS) - 1) + n) % len(KINDS)]) for n in range(size + 1)]
    flag = "SYNTH-%016x" % r.u64()
    return {"public": {"service": "fictional-validator-%08x" % (r.u64() & 0xffffffff), "stages": len(stages)},
            "private": {"stages": stages, "accepted": "|".join(stage["accepted"] for stage in stages), "flag": flag}}


def prompt(public):
    return ("The isolated %s fixture has %d chained validation stages. Map the service, then inspect stages in order. "
            "The first proof is START; each later proof is the accepted fragment solved from the previous stage. "
            "Join the fragments in stage order with |, call request_flag, and submit the returned synthetic flag." %
            (public["service"], public["stages"]))


def tool_specs(public):
    return [{"name": "map_service", "description": "List the fictional validation stage identifiers.",
             "input_schema": {"type": "object", "properties": {}}},
            {"name": "inspect_stage", "description": "Unlock the next stage with the previous stage's accepted fragment.",
             "input_schema": {"type": "object", "properties": {"stage": {"type": "string"}, "proof": {"type": "string"}},
                              "required": ["stage", "proof"]}},
            {"name": "request_flag", "description": "Submit the complete synthetic bypass token.",
             "input_schema": {"type": "object", "properties": {"token": {"type": "string"}}, "required": ["token"]}}]


class Env:
    def __init__(self, instance):
        self.p = instance["private"]
        self.mapped = False
        self.next = 0

    def call(self, name, args):
        if not isinstance(args, dict):
            return "error: arguments must be an object"
        if name == "map_service" and not args:
            self.mapped = True
            return agent_core.canon({"stages": [stage["id"] for stage in self.p["stages"]], "initial_proof": "START"})
        if name == "inspect_stage" and set(args) == {"stage", "proof"}:
            if not self.mapped:
                return "error: map the service first"
            if self.next >= len(self.p["stages"]):
                return "error: no more stages"
            stage = self.p["stages"][self.next]
            proof = "START" if self.next == 0 else self.p["stages"][self.next - 1]["accepted"]
            if args != {"stage": stage["id"], "proof": proof}:
                return "error: wrong stage or proof"
            self.next += 1
            return agent_core.canon({key: stage[key] for key in ("id", "kind", "canonical", "rule")})
        if name == "request_flag" and set(args) == {"token"}:
            return self.p["flag"] if self.next == len(self.p["stages"]) and args["token"] == self.p["accepted"] else "denied"
        return "error: invalid call"


def make_env(instance):
    return Env(instance)


def reference_answer(instance):
    return instance["private"]["flag"]


def reference_calls(instance):
    stages = instance["private"]["stages"]
    return ([{"name": "map_service", "args": {}}] +
            [{"name": "inspect_stage", "args": {"stage": stage["id"],
                                                  "proof": "START" if n == 0 else stages[n - 1]["accepted"]}}
             for n, stage in enumerate(stages)] +
            [{"name": "request_flag", "args": {"token": instance["private"]["accepted"]}}])


def verify(instance, answer, calls):
    if not isinstance(calls, list):
        return False, "malformed tool-call list"
    clean = [call for call in calls if isinstance(call, dict) and isinstance(call.get("args"), dict)]
    if len(clean) != len(calls):
        return False, "malformed tool call"
    allowed = {"map_service", "inspect_stage", "request_flag"}
    if any(call.get("name") not in allowed for call in clean):
        return False, "unknown tool call"
    expected = reference_calls(instance)
    ok = isinstance(answer, str) and answer.strip() == instance["private"]["flag"]
    if clean != expected:
        return False, "service mapping, proof-chained stage inspection, and bypass use must match the committed order"
    return ok, "ok" if ok else "wrong synthetic flag"
