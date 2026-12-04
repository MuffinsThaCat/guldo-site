"""Exactly-once mock effects across ambiguous timeout retries."""
from agent_domains.interaction_sim import bind
bind(globals(), "retryidempotency")
