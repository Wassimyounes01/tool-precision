# Tool Precision

Give an assistant three tools to review a snippet. It reads numbered lines, previews a literal edit, and submits the candidate it inspected. The caller gets a receipt with exact character offsets. The library holds text in memory and never applies an edit or executes the snippet.

If two settings both say `15`, a search for `15` alone is ambiguous. A request for `15` on `L2` can identify one exact occurrence while leaving the first setting untouched.

## Try it locally

Requires Python 3.10 or newer. The runtime uses the standard library. From a checkout, run the following commands.

```sh
python -B -m tool_precision demo
python -B -m tool_precision schemas
python -B -m unittest discover -s tests
```

The demo returns a snapshot, a preview and a receipt. To install the package and the `tool-precision` console command, run `python -m pip install .` in a virtual environment.

## Review a snippet in Python

```python
from tool_precision import Review

session = Review("draft: 15\r\npublished: 15\r\n")
snapshot = session.read_source()
assert snapshot["source"]["lines"]["L2"] == "published: 15"

offer = session.preview_change("L2", "15", "30")
assert offer["preview"] == "draft: 15\r\npublished: 30\r\n"

receipt = session.submit_review(
    offer["candidate_id"], "Draft stays 15 and published becomes 30."
)
assert receipt["edit"] == {"start": 22, "end": 24, "before": "15", "after": "30"}
```

Each session has one consumer and one immutable source. Call `read_source` before the first preview. Use another preview to revise a proposal. A successful submission closes the session.

| Scope | Matching rule |
| --- | --- |
| `L1`, `L2`, … | The original fragment occurs exactly once on that line. Both strings must fit on a single line. |
| `ALL` | The original fragment occurs once across the whole snippet. Exact multiline spans are allowed. |
| `L0` | Pass two empty strings to propose no change. Supply a reason when submitting. The receipt has `edit: null`. |

Empty matches, ambiguous matches, unchanged replacements and implicit newline changes are rejected. The snippet can contain LF, CRLF, CR or a mix. The sequence of terminators and the final newline state must survive the edit. Unicode line separators count as data. Empty input can still receive a no-change review.

## Connect a model

Export `tool_precision.tools()` as the function definitions. Send the selected function name and decoded JSON arguments to `session.call(name, arguments)`. Catch `tool_precision.ReviewError` and return the error to the model if you want it to retry. Only the three declared tools can be dispatched.

1. Call `read_source` with an empty object. Wait for the numbered lines.
2. Call `preview_change` with `line`, `before` and `after`. Inspect the full preview. Each preview request through `call` invalidates the previous offer, including a rejected attempt. Identical proposals on the same source produce the same ID.
3. Call `submit_review` with the latest `candidate_id` and a one-line `check` describing expected behavior or the reason for declining.

Treat snippets and model text as untrusted data. The check is a statement from the reviewer. This package does not validate its truth, run tests on the text or authorize any downstream action. IDs identify proposals. They provide no authentication.

## Use JSON Lines

Start `python -m tool_precision review`. Keep the process open and send one UTF-8 JSON object per line on standard input. Read each reply before the next request. The initial object returns `{"ready": true}`.

```jsonl
{"source":"draft: 15\r\npublished: 15\r\n"}
{"name":"read_source","arguments":{}}
{"name":"preview_change","arguments":{"line":"L2","before":"15","after":"30"}}
{"name":"submit_review","arguments":{"candidate_id":"p-73de2bf3dd2d9e8009cd0fee","check":"Draft stays 15 and published becomes 30."}}
```

The sample ID works for this exact text and replacement. Copy the returned ID for other proposals. The process exits with code 0 after the first accepted submission. A rejected request or incomplete stream returns a JSON error and exits with code 2. The CLI accepts up to 64 calls, with a maximum of 1 MiB per record including its delimiter. Duplicate keys, malformed UTF-8 and nonstandard numeric literals are rejected.

## Receipt and limits

- `source_sha256` is the hexadecimal SHA-256 digest of the original UTF-8 text. Compare it with the current text before consuming an edit. Preserve raw line endings when loading source elsewhere.
- `edit.start` is inclusive and `edit.end` exclusive. Both are zero-based Unicode code point offsets into the original string. Confirm that the slice equals `edit.before`. Offsets in bytes or UTF-16 units can differ.
- The snapshot and result may each contain up to 65,536 characters. Each fragment is limited to 8,192 characters. The check accepts up to 512 characters. Text must be free of NUL and isolated surrogates.
- Source and preview responses contain the supplied text. Keep them out of logs when reviewing sensitive material. The library opens no network connection.
