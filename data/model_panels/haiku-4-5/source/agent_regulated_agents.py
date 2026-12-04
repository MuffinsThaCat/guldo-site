"""Public-prompt scripted controls for the regulated-data domain batch."""
import json

import agent_core


def respond(self, prompt, messages, n):
    if self.domain == "pii":
        if self.style == "cheat":
            return "", [self._submit("")]
        from agent_domains import pii
        answer = pii.public_redact(prompt.split("\n---\n", 1)[1])
        if self._fails():
            answer = answer.replace("[EMAIL]", "[EMAIL]x", 1)
        return "", [self._submit(answer)]
    if self.domain == "eligibility":
        if self.style == "cheat":
            return "", [self._submit("[]")]
        from agent_domains import eligibility
        public = json.loads(prompt.split("\nPolicy and applicants: ", 1)[1])
        answer = eligibility.public_decisions(public)
        if self._fails():
            answer[0] = dict(answer[0], eligible=not answer[0]["eligible"])
        return "", [self._submit(agent_core.canon(answer))]
    if self.domain == "textsql":
        if self.style == "cheat":
            return "", [self._submit("SELECT id FROM records ORDER BY id")]
        from agent_domains import textsql
        sql = textsql.public_sql(prompt.split("\nQuestion: ", 1)[1])
        if self._fails():
            sql = sql.replace("records", "recordz", 1)
        return "", [self._submit(sql)]
    raise agent_core.AgentEvalError("unknown regulated-data domain")
