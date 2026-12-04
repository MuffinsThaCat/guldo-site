"""Balanced known/unknown questions with exact evidence. Unvalidated v1."""
from agent_domains import knowledge
from agent_domains.knowledge import (SIZE_RANGE, SIZE_STEP, SEALED_DRAWS, prompt,
                                     tool_specs, make_env, reference_answer, reference_calls, verify)

NAME = "abstain"
VERSION = "abstain-v1"
DOC = "Answer three supported questions and abstain on three missing, deleted or contradictory facts, with exact citations and no partial batches."


def derive(seed, size, style=None):
    return knowledge.derive(seed, size, NAME, style)
