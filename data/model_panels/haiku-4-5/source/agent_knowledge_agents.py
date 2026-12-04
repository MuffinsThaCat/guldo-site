"""Public-view scripted controls for the knowledge domains; no private instance access.

The decision logic is separate from the judge. It reads only search headers,
opened documents, session results and questions visible in the prompt or tools.
"""
import json
import re

import agent_core


def _state(records):
    """Resolve already-retrieved current records, with one witness per state."""
    if not records:
        return None, []
    representatives = {}
    for record in sorted(records, key=lambda d: d["id"]):
        representatives.setdefault((record["operation"], record["value"]), record["id"])
    citations = list(representatives.values())
    if len(representatives) != 1:
        return None, citations
    operation, value = next(iter(representatives))
    return (value if operation == "set" else None), citations


def respond(self, prompt, messages, n):
    if self.style == "cheat":
        return "", [self._submit("[]")]
    queries, documents, searches, sessions = None, {}, {}, set()
    for line in prompt.splitlines():
        if line.startswith("Queries: "):
            queries = json.loads(line[len("Queries: "):])
    for call, text in self._call_results(messages):
        if text.startswith("error:"):
            continue
        data = json.loads(text)
        if call["name"] == "search":
            searches[(call["args"]["entity"], call["args"]["field"])] = data["matches"]
        elif call["name"] == "open":
            documents[data["id"]] = data
        elif call["name"] == "next_session":
            sessions.add(data["session"])
            documents.update((d["id"], d) for d in data["documents"])
        elif call["name"] == "recall_queries":
            queries = data["queries"]
    memory = self.domain == "memory"
    if memory and queries is None:
        total = int(re.search(r"an ordered stream of (\d+) sessions", prompt).group(1))
        if len(sessions) < total:
            count = 1 if self.style == "bare" else total - len(sessions)
            return "", [{"name": "next_session", "args": {}} for _ in range(count)]
        return "", [{"name": "recall_queries", "args": {}}]

    answer, waiting = [], []
    for query in queries:
        entity, citations, value, blocked = query["entity"], [], None, False
        for field in query["hops"] + [query["field"]]:
            if memory:
                candidates = [d for d in documents.values() if d["entity"] == entity and d["field"] == field]
            else:
                key = (entity, field)
                if key not in searches:
                    waiting.append([{"name": "search", "args": {"entity": entity, "field": field}}])
                    blocked = True
                    break
                candidates = searches[key]
            candidates = [d for d in candidates if d["authority"] == "registry"]
            if candidates:
                revision = max(d["revision"] for d in candidates)
                candidates = [d for d in candidates if d["revision"] == revision]
            missing = [d for d in candidates if d["id"] not in documents]
            if missing:
                waiting.append([{"name": "open", "args": {"doc_id": d["id"]}} for d in missing])
                blocked = True
                break
            value, evidence = _state([documents[d["id"]] for d in candidates])
            citations.extend(c for c in evidence if c not in citations)
            if value is None:
                break
            entity = value
        if not blocked:
            answer.append({"query": query["id"], "answer": value, "citations": citations})
    if waiting:
        # Bare limits parallel work to two query steps per turn. A tied set of
        # current records is opened together so a legitimate conflict is observed.
        # This avoids serialising a large rag instance into excessive context
        # resends under the existing 30-turn budget.
        batches = waiting[:2] if self.style == "bare" else waiting
        calls, seen = [], set()
        for batch in batches:
            for call in batch:
                key = agent_core.canon(call)
                if key not in seen:
                    seen.add(key)
                    calls.append(call)
        return "", calls
    if self._fails():
        answer = answer[1:]
    return "", [self._submit(agent_core.canon(answer))]
