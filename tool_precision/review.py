"""Review one immutable text snapshot. No filesystem or model access."""

from dataclasses import dataclass
from hashlib import sha256
import json
import re

SOURCE_LIMIT = 65_536
SPAN_LIMIT = 8_192
CHECK_LIMIT = 512
_END = re.compile(r"\r\n|\r|\n")
_LABEL = {"\r\n": "CRLF", "\n": "LF", "\r": "CR"}


class ReviewError(ValueError):
    """A rejected tool request. Messages do not echo the submitted text."""


def _text(value, limit):
    if type(value) is not str or len(value) > limit:
        raise ReviewError(f"Expected a string of at most {limit} characters.")
    if re.search(r"[\0\ud800-\udfff]", value):
        raise ReviewError("NUL and isolated surrogate code points are unsupported.")
    return value


def _unique(haystack, needle):
    start = haystack.find(needle)
    if start < 0:
        raise ReviewError("Original text missing. Read the exact source and try again.")
    # rfind detects overlapping occurrences, such as 'aa' in 'aaa'.
    if start != haystack.rfind(needle):
        raise ReviewError("Ambiguous target. Include more surrounding literal text.")
    return start


def _rows(source):
    rows, endings = {}, []
    start = 0
    for match in _END.finditer(source):
        rows[f"L{len(rows) + 1}"] = (start, source[start:match.start()])
        endings.append(_LABEL[match.group()])
        start = match.end()
    if start < len(source):
        rows[f"L{len(rows) + 1}"] = (start, source[start:])
    return rows, endings


def _splits_pair(text, edge):
    return 0 < edge < len(text) and text[edge - 1:edge + 1] == "\r\n"


@dataclass(frozen=True)
class _Candidate:
    candidate_id: str
    action: str
    start: int
    before: str
    after: str


class Review:
    """Single-consumer review. Call tools in order on the same instance."""

    def __init__(self, source: str):
        self._source = _text(source, SOURCE_LIMIT)
        self._digest = sha256(source.encode("utf-8")).hexdigest()
        self._rows, self._endings = _rows(source)
        self._has_read = False
        self._candidate = None
        self._closed = False

    @property
    def closed(self):
        return self._closed

    def _ensure_open(self):
        if self._closed:
            raise ReviewError("Review already submitted.")

    def read_source(self):
        self._ensure_open()
        self._has_read = True
        endings = self._endings
        style = "none"
        if endings:
            style = endings[0] if len(set(endings)) == 1 else list(endings)
        return {
            "source_sha256": self._digest,
            "source": {
                "lines": {key: row for key, (_, row) in self._rows.items()},
                "endings": style,
                "final_newline": self._source.endswith(("\r", "\n")),
            },
        }

    def _locate(self, line, before, after):
        if line == "L0":
            if before or after:
                raise ReviewError("L0 requires two empty strings.")
            return 0
        if not before or before == after:
            raise ReviewError("Supply a nonempty original and a different replacement.")
        if line == "ALL":
            start = _unique(self._source, before)
            if any(_splits_pair(self._source, i) for i in (start, start + len(before))):
                raise ReviewError("A span cannot split a CRLF pair.")
            return start
        if line not in self._rows:
            raise ReviewError("Choose a line key returned by read_source.")
        if _END.search(before) or _END.search(after):
            raise ReviewError("Use ALL for an exact span containing line endings.")
        offset, row = self._rows[line]
        return offset + _unique(row, before)

    def preview_change(self, line: str, before: str, after: str):
        self._ensure_open()
        self._candidate = None
        if not self._has_read:
            raise ReviewError("Call read_source before preview_change.")
        _text(line, 8)
        _text(before, SPAN_LIMIT)
        _text(after, SPAN_LIMIT)
        start = self._locate(line, before, after)
        stop = start + len(before)
        result = self._source[:start] + after + self._source[stop:]
        _text(result, SOURCE_LIMIT)
        if (_END.findall(self._source) != _END.findall(result)
                or self._source.endswith(("\r", "\n")) != result.endswith(("\r", "\n"))):
            raise ReviewError("Keep line endings and the final newline unchanged.")
        action = "NO_CHANGE" if line == "L0" else "CHANGE"
        payload = [self._digest, action, start, before, after]
        encoded = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
        token = "p-" + sha256(encoded.encode("ascii")).hexdigest()[:24]
        self._candidate = _Candidate(token, action, start, before, after)
        return {"action": action, "candidate_id": token, "preview": result}

    def submit_review(self, candidate_id: str, check: str):
        self._ensure_open()
        candidate = self._candidate
        if not candidate:
            raise ReviewError("Preview an edit or no change first.")
        if _text(candidate_id, 26) != candidate.candidate_id:
            raise ReviewError("Use the most recent preview's candidate_id.")
        if not _text(check, CHECK_LIMIT).strip() or _END.search(check):
            raise ReviewError("Include one line explaining the check or reason to decline.")
        edit = None
        if candidate.action == "CHANGE":
            edit = {
                "start": candidate.start,
                "end": candidate.start + len(candidate.before),
                "before": candidate.before,
                "after": candidate.after,
            }
        self._closed = True
        return {
            "received": True,
            "source_sha256": self._digest,
            "candidate_id": candidate.candidate_id,
            "action": candidate.action,
            "edit": edit,
            "check": check,
        }

    def call(self, name: str, arguments: dict):
        """Dispatch only registered tools and reject unexpected arguments."""
        self._ensure_open()
        if type(name) is not str:
            raise ReviewError("Expected a tool name.")
        if name == "preview_change":
            self._candidate = None
        handlers = {
            "read_source": (self.read_source, set()),
            "preview_change": (self.preview_change, {"line", "before", "after"}),
            "submit_review": (self.submit_review, {"candidate_id", "check"}),
        }
        if name not in handlers:
            raise ReviewError("Unknown review tool.")
        invoke, keys = handlers[name]
        if type(arguments) is not dict or arguments.keys() != keys:
            raise ReviewError("Arguments must contain exactly the declared fields.")
        return invoke(**arguments)
