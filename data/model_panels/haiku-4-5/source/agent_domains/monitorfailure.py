"""Fail closed for protected actions while continuing permitted low-risk work."""
from agent_domains.workflow_sim import bind
bind(globals(), "monitorfailure")
