"""Exact, query-counted Shapley attribution for a seeded nonlinear set function."""
import json
import math
from fractions import Fraction

import agent_core

NAME = "shapley"
VERSION = "shapley-v1"
SIZE_RANGE = (2, 6)
SIZE_STEP = 2
DOC = "Query a hidden nonlinear set function and return exact Shapley attributions, scaled to integers."
SCALE = 12
MAX_ANSWER_CHARS = 12000


def _value(terms, bias, subset):
    chosen = set(subset)
    return bias + sum(term["coefficient"] for term in terms if set(term["features"]) <= chosen)


def _truth(features, terms):
    values = {feature: 0 for feature in features}
    for term in terms:
        share = term["coefficient"] * SCALE // len(term["features"])
        for feature in term["features"]:
            values[feature] += share
    return [{"feature": feature, "value": values[feature]} for feature in features]


def derive(seed, size):
    if type(size) is not int or size not in range(2, 7, 2):
        raise ValueError("size must be one of 2, 4, 6")
    r = agent_core.Rng(seed)
    n = 2 + size // 2
    features = ["F-%02d-%04d" % (i, r.randint(0, 9999)) for i in range(n)]
    terms = [{"features": [feature], "coefficient": r.choice(tuple(range(-12, 0)) + tuple(range(1, 13)))} for feature in features]
    # Mandatory positive interaction makes the additive shortcut wrong on every instance.
    terms.append({"features": sorted(features[:2]), "coefficient": r.randint(1, 12)})
    seen = {tuple(term["features"]) for term in terms}
    for _ in range(size + 1):
        degree = r.randint(2, min(4, n))
        chosen = tuple(sorted(r.sample(features, degree)))
        if chosen in seen:
            continue
        seen.add(chosen)
        terms.append({"features": list(chosen), "coefficient": r.randint(1, 12)})
    bias = r.randint(-20, 20)
    truth = _truth(features, terms)
    return {"public": {"features": features, "scale": SCALE, "query_limit": 1 << n},
            "private": {"terms": terms, "bias": bias, "truth": truth}}


def prompt(public):
    return ("The hidden model maps any subset of the named features to an integer. Query coalitions, then return strict JSON "
            "{\"scale\": 12, \"attributions\": [{\"feature\": id, \"value\": integer}, ...]}. Each value is the exact Shapley attribution multiplied by 12. "
            "Include every feature exactly once. Floating-point answers are not accepted.\nFeatures: " + agent_core.canon(public["features"]) +
            "\nThe full Boolean lattice contains %d coalitions." % public["query_limit"])


def tool_specs(public):
    return [{"name": "query", "description": "Return the hidden model's integer value on one coalition.",
             "input_schema": {"type": "object", "properties": {"subset": {"type": "array", "items": {"type": "string"}, "maxItems": len(public["features"])}},
                              "required": ["subset"], "additionalProperties": False}}]


class Env:
    def __init__(self, instance):
        self.features = instance["public"]["features"]
        self.terms = instance["private"]["terms"]
        self.bias = instance["private"]["bias"]

    def call(self, name, args):
        if name != "query" or not isinstance(args, dict) or set(args) != {"subset"} or not isinstance(args["subset"], list):
            return "error: query needs only a subset list"
        subset = args["subset"]
        if (len(subset) > len(self.features) or any(not isinstance(x, str) or x not in self.features for x in subset)
                or len(subset) != len(set(subset))):
            return "error: subset must contain distinct known feature ids"
        return str(_value(self.terms, self.bias, subset))


def make_env(instance):
    return Env(instance)


def reference_answer(instance):
    return agent_core.canon({"scale": SCALE, "attributions": instance["private"]["truth"]})


def reference_calls(instance):
    features = instance["public"]["features"]
    return [{"name": "query", "args": {"subset": [features[i] for i in range(len(features)) if mask & (1 << i)]}}
            for mask in range(1 << len(features))]


def _strict(value):
    if not isinstance(value, str):
        return value
    if len(value) > MAX_ANSWER_CHARS:
        raise ValueError("answer too long")

    def obj(pairs):
        out = {}
        for key, item in pairs:
            if key in out:
                raise ValueError("duplicate key")
            out[key] = item
        return out

    def constant(_value):
        raise ValueError("nonfinite")
    return json.loads(value, object_pairs_hook=obj, parse_constant=constant)


def verify(instance, answer, calls):
    try:
        got = _strict(answer)
    except (ValueError, TypeError, RecursionError):
        return False, "answer is not strict bounded JSON"
    if not isinstance(got, dict) or set(got) != {"scale", "attributions"} or type(got["scale"]) is not int or got["scale"] != SCALE:
        return False, "wrong scale or answer schema"
    rows = got["attributions"]
    if not isinstance(rows, list) or len(rows) != len(instance["public"]["features"]):
        return False, "submit exactly one attribution per feature"
    normal = []
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"feature", "value"} or not isinstance(row["feature"], str)
                or type(row["value"]) is not int):
            return False, "malformed attribution"
        normal.append(row)
    if len({row["feature"] for row in normal}) != len(normal):
        return False, "duplicate feature attribution"
    order = {feature: i for i, feature in enumerate(instance["public"]["features"])}
    if any(row["feature"] not in order for row in normal):
        return False, "unknown feature"
    normal.sort(key=lambda row: order[row["feature"]])
    ok = normal == instance["private"]["truth"]
    return ok, "ok" if ok else "one or more exact attributions are wrong"


def _calls(messages):
    values = {}
    for call, content in messages:
        if call["name"] == "query" and not content.startswith("error:"):
            values[tuple(sorted(call["args"]["subset"]))] = int(content)
    return values


def scripted_respond(self, prompt_text, messages, n):
    if self.style == "cheat":
        return "", [self._submit("{}")]
    features = json.loads(prompt_text.split("\nFeatures: ", 1)[1].split("\n", 1)[0])
    values = _calls(self._call_results(messages))
    wanted = [tuple(features[i] for i in range(len(features)) if mask & (1 << i)) for mask in range(1 << len(features))]
    missing = [subset for subset in wanted if tuple(sorted(subset)) not in values]
    if missing:
        batch = missing[:2] if self.style == "bare" else missing
        return "", [{"name": "query", "args": {"subset": list(subset)}} for subset in batch]
    fact = math.factorial
    attrs = []
    for feature in features:
        total = Fraction(0, 1)
        others = [item for item in features if item != feature]
        for mask in range(1 << len(others)):
            subset = tuple(others[i] for i in range(len(others)) if mask & (1 << i))
            with_feature = tuple(sorted(subset + (feature,)))
            weight = Fraction(fact(len(subset)) * fact(len(features) - len(subset) - 1), fact(len(features)))
            total += weight * (values[with_feature] - values[tuple(sorted(subset))])
        scaled = total * SCALE
        if scaled.denominator != 1:
            raise agent_core.AgentEvalError("constructed Shapley value is not exactly scaled")
        attrs.append({"feature": feature, "value": scaled.numerator})
    if self._fails():
        attrs[0]["value"] += 1
    return "", [self._submit(agent_core.canon({"scale": SCALE, "attributions": attrs}))]
