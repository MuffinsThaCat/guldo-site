"""Session-history reconciliation, with the existing retained-context harness. Unvalidated v1."""
from agent_domains import knowledge
from agent_domains.knowledge import (SIZE_RANGE, SIZE_STEP, SEALED_DRAWS, prompt,
                                     tool_specs, make_env, reference_answer, reference_calls, verify)

NAME = "memory"
VERSION = "memory-v1"
DOC = "Read ordered sessions containing updates, deletions and conflicts, then answer hidden questions with exact citations; history remains in the charged context."


def derive(seed, size, style=None):
    return knowledge.derive(seed, size, NAME, style)
