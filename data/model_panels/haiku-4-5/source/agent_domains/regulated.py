"""Shared deterministic helpers for pii, eligibility and textsql.

This module deliberately has no database, filesystem, clock, subprocess or
network dependency. Its consumers and scripted baselines pin its hash.
"""
import json
import math
import os

import agent_core

DOMAINS = ("pii", "eligibility", "textsql")
SIZE_RANGE = (2, 8)
SIZE_STEP = 2
MAX_JSON_CHARS = 30000

NAME_PARTS = ("Ari", "Bex", "Cato", "Dara", "Eli", "Fara", "Gio", "Hana",
              "Ivo", "Juna", "Kori", "Lena", "Miro", "Nia", "Oren", "Pia",
              "Quin", "Ravi", "Sora", "Tavi", "Uma", "Vero", "Wren", "Xara")
REGIONS = ("north", "south", "east", "west", "central", "harbour", "ridge", "valley")
CATEGORIES = ("amber", "birch", "cobalt", "dune", "elm", "flint", "grove", "heath")
PROSE = (
    "Case {case}: {name} can be reached at {email} or {phone}; account {account}. {benign}",
    "Record {case} lists {name}. Email: {email}. Telephone: {phone}. Account: {account}. {benign}",
    "For {case}, contact {name} using {email} and {phone}; the account is {account}. {benign}",
)

SEALED_DRAWS = [("regulated names", agent_core.sample_bits(len(NAME_PARTS), 12)),
                ("regulated regions", agent_core.sample_bits(len(REGIONS), 4)),
                ("regulated categories", agent_core.sample_bits(len(CATEGORIES), 4)),
                ("regulated prose", math.log2(len(PROSE)))]


def style_values(style=None):
    st = style or agent_core.CANONICAL
    return {"names": st.sample("regulated names", NAME_PARTS, 12),
            "regions": st.sample("regulated regions", REGIONS, 4),
            "categories": st.sample("regulated categories", CATEGORIES, 4),
            "prose": st.pick("regulated prose", PROSE)}


def strict_json(value, max_chars=MAX_JSON_CHARS):
    if not isinstance(value, str):
        return value
    if len(value) > max_chars:
        raise ValueError("JSON is too long")

    def obj(pairs):
        out = {}
        for key, item in pairs:
            if key in out:
                raise ValueError("duplicate JSON key")
            out[key] = item
        return out

    def constant(_value):
        raise ValueError("nonfinite number")
    return json.loads(value, object_pairs_hook=obj, parse_constant=constant)


class NoTools:
    def call(self, name, args):
        return "error: this domain has no tools"


def no_tools(_public):
    return []


def no_tool_env(_instance):
    return NoTools()


def register_source_hashes():
    """Add shared dependencies to only this batch's source maps."""
    previous = agent_core.source_hashes
    if getattr(previous, "_regulated_hashes", False):
        return

    def with_regulated(domain_name):
        hashes = previous(domain_name)
        base = domain_name[:-len(agent_core.SEALED_SUFFIX)] if domain_name.endswith(agent_core.SEALED_SUFFIX) else domain_name
        if base in DOMAINS:
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            for rel in ("agent_domains/regulated.py", "agent_regulated_agents.py"):
                hashes[rel] = agent_core.file_sha256(os.path.join(root, rel))
        return hashes

    with_regulated._regulated_hashes = True
    # Preserve earlier extension markers on the outer wrapper so repeated
    # agent_domains_plus.register() calls do not stack wrappers indefinitely.
    if getattr(previous, "_knowledge_hashes", False):
        with_regulated._knowledge_hashes = True
    agent_core.source_hashes = with_regulated
