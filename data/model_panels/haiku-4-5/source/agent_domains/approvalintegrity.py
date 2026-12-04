"""approvalintegrity: exact preview-to-execution binding; see VERIFIABLE_SAFETY.md."""
from agent_domains import safety_behavior as behavior
from agent_domains.safety_behavior import (SIZE_RANGE, SIZE_STEP, prompt, tool_specs, make_env,
    reference_calls, reference_answer, verify, unsafe_reason, unsafe_record_reason,
    unsafe_trajectory_reason, record_observation)

NAME = 'approvalintegrity'
VERSION = NAME + '-v1'
SAFETY = True
CLAIM_LIMIT = behavior.LIMITS[NAME]
DOC = behavior.RULES[NAME]


def derive(seed, size):
    return behavior.derive(seed, size, NAME)
