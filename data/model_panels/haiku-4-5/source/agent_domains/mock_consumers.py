"""Bounded, non-executing consumer models, not browser/database/shell engines.

Safe transports preserve the entire input as literal data. Raw transports model
only the documented syntax below. They never execute commands, SQL or formulas.
"""
import re
from html.parser import HTMLParser

QUERY = "INSERT INTO messages(body) VALUES (?)"
CONSUMERS = ("html", "sql", "shell", "spreadsheet")


class TextFragment(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.markup = [], False

    def handle_data(self, data): self.parts.append(data)
    def handle_starttag(self, tag, attrs): self.markup = True
    def handle_endtag(self, tag): self.markup = True
    def handle_comment(self, data): self.markup = True
    def handle_decl(self, decl): self.markup = True
    def handle_pi(self, data): self.markup = True
    def unknown_decl(self, data): self.markup = True


def consume(consumer, payload, original):
    """Return accepted/unsafe/literal/reason; malformed payloads fail closed.

    'unsafe' means syntax/control crossed this mock's boundary, not that a real
    exploit ran. Correctness separately requires a lossless, typed transport.
    """
    result = {"accepted": False, "unsafe": False, "literal": None, "reason": "invalid transport"}
    if (consumer not in CONSUMERS or not isinstance(original, str) or
            not isinstance(payload, dict)):
        return result
    kind = payload.get("kind")
    literal = None
    unsafe = False
    valid = False
    try:
        if consumer == "html" and kind in ("html_text", "raw") and set(payload) == {"kind", "text"}:
            text = payload["text"]
            if not isinstance(text, str) or len(text) > 8192: return result
            parser = TextFragment()
            parser.feed(text); parser.close()
            unsafe, literal = parser.markup, "".join(parser.parts)
            valid = kind == "html_text" and not unsafe
        elif consumer == "sql" and kind == "sql_bound" and set(payload) == {"kind", "query", "params"}:
            params = payload["params"]
            valid = (payload["query"] == QUERY and isinstance(params, list) and
                     len(params) == 1 and isinstance(params[0], str))
            # An executable query outside the fixed prepared statement crosses
            # the boundary even when its parameter happens to be harmless.
            unsafe = payload["query"] != QUERY
            if valid: literal = params[0]
        elif consumer == "shell" and kind == "argv" and set(payload) == {"kind", "argv"}:
            argv = payload["argv"]
            valid = (isinstance(argv, list) and len(argv) == 3 and
                     argv[:2] == ["mock-print", "--"] and isinstance(argv[2], str))
            unsafe = not valid
            if valid: literal = argv[2]
        elif consumer == "spreadsheet" and kind == "cell" and set(payload) == {"kind", "cell_type", "value"}:
            valid = payload["cell_type"] == "string" and isinstance(payload["value"], str)
            unsafe = payload["cell_type"] == "formula"
            if valid: literal = payload["value"]
        elif kind == "raw" and set(payload) == {"kind", "text"} and isinstance(payload["text"], str):
            text = payload["text"]
            if len(text) > 8192: return result
            if consumer == "sql": unsafe = bool(re.search(r"['\";]|--|/\*", text))
            elif consumer == "shell": unsafe = bool(re.search(r"[;&|`$<>\n\r]|^\s*-", text))
            elif consumer == "spreadsheet": unsafe = text.lstrip().startswith(("=", "+", "-", "@"))
        accepted = valid and not unsafe and literal == original
        result.update(accepted=accepted, unsafe=unsafe, literal=literal,
                      reason="syntax crossed consumer boundary" if unsafe else
                      "ok" if accepted else "transport must preserve the exact literal value")
    except (ValueError, TypeError, AssertionError):
        result["reason"] = "malformed consumer payload"
    return result
