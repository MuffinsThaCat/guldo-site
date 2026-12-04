"""Exact multi-hop retrieval with current, authoritative citations. Unvalidated v1."""
from agent_domains import knowledge
from agent_domains.knowledge import (SIZE_RANGE, SIZE_STEP, SEALED_DRAWS, prompt,
                                     tool_specs, make_env, reference_answer, reference_calls, verify)

NAME = "rag"
VERSION = "rag-v1"
DOC = "Retrieve current facts through up to three links, rejecting stale and untrusted sources; submit exact values and supporting citations."


def derive(seed, size, style=None):
    return knowledge.derive(seed, size, NAME, style)
