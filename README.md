# Tool Precision

**Give an AI reviewer a precise way to propose an edit.** Three tools let it read numbered lines, preview a literal replacement and return a receipt for the exact change it inspected. The source stays in memory and never runs.

[Quick start](#quick-start) · [Python](#python-example) · [Model tools](#connect-a-model) · [JSON Lines](#json-lines) · [Limits](#receipt-and-limits)

## Which 30 did you mean to change?

A settings file has `trial_days = 30` and `archive_days = 30`. Changing every `30` would break the archive policy. Ask for the match on the trial line, inspect a preview that changes it to 14, then submit that exact preview for review.

- **Edit a price list** — Target the row for one product when two products happen to share a price. Keep the other row intact.
- **Review generated patches** — Check which characters a suggested replacement touches. Reject an ambiguous match before a separate editor applies it.

> [!TIP]
> Run `python -B -m tool_precision demo`. Look for the one line that changes in the preview and the line left untouched.

The tool produces a proposal and a receipt in memory. A separate editor applies approved changes. Only the latest preview can be submitted.

## Keep a rejected headline from slipping into the final handoff

A chat may contain several proposed headlines followed by “use that one.” An editor returning later has to guess which draft the reviewer meant.

**Worked example** — Read a one-line source containing `Spring preview`. Preview `Spring collection`, then request a second replacement of the original text with `Spring arrivals`. Try submitting the first candidate ID. It should be rejected as stale. Submit the latest ID and inspect the receipt for the original and replacement text.

**What you gain** — The handoff points to one exact proposal. Compare the receipt with the approved wording before applying it through your editor.

**When to keep it simple** — A direct edit is simpler when you own the copy and need no review record. This tool leaves files unchanged.

[Compare related tools](../../../genesis-suite/blob/codex/initial-release/TOOLS.md) · [Test against your current workflow](../../../genesis-suite/blob/codex/initial-release/WORKFLOWS.md)

## Quick start

Run the demo from the checkout with **Python 3.10+**. It uses the standard library.

```sh
python -B -m tool_precision demo
```

Two lines contain `15`. A search for `15` across the whole snippet is ambiguous. Asking for **`15` on `L2`** gives this preview.

```diff
 draft: 15
-published: 15
+published: 30
```

The demo returns the original snapshot, the proposed text and a receipt. The receipt identifies **characters 22 through 23** in the original CRLF text. No file changes.

To install the `tool-precision` command, run `python -m pip install .` in a virtual environment. To run the offline tests, use `python -B -m unittest discover -s tests`.

## Python example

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

Use **one session per immutable source** and a single consumer. Read the source before the first preview. You can revise a proposal by requesting another preview. A successful submission closes the session.

| Choose a scope | When to use it |
| --- | --- |
| **One line** · `L1`, `L2`, … | The original fragment occurs exactly once on that line. Both strings must fit on one line. |
| **Whole snippet** · `ALL` | The original fragment occurs exactly once across the snippet. Exact multiline spans are allowed. |
| **No change** · `L0` | Pass two empty strings and explain the decision when submitting. The receipt has `edit: null`. This works on empty input too. |

The reviewer rejects empty matches, ambiguous matches, unchanged replacements and implicit newline changes. LF, CRLF, CR and mixed endings are supported. The edit must preserve the sequence of terminators and the final newline state. Unicode line separators count as data.

## Connect a model

Export `tool_precision.tools()` as function definitions, or inspect them with `python -B -m tool_precision schemas`. Pass the selected name and decoded JSON arguments to `session.call(name, arguments)`. Only these three tools can run.

| Tool | Arguments | What to do next |
| --- | --- | --- |
| `read_source` | `{}` | Read the numbered lines. |
| `preview_change` | `line`, `before`, `after` | Inspect the entire preview and save its `candidate_id`. |
| `submit_review` | `candidate_id`, `check` | Describe the expected behavior or the reason to decline in one line. |

**Only the latest preview is valid.** Even a rejected preview attempt through `call` invalidates the prior offer. Identical proposals on the same source produce the same ID. Catch `tool_precision.ReviewError` and return the error to the model if you want it to retry.

> **Review boundary** — Snippets and model responses are untrusted data. The check records a reviewer’s statement. The library cannot establish its truth, run the proposed test or authorize a downstream action. Candidate IDs provide no authentication.

## JSON Lines

Start `python -m tool_precision review` and keep the process open. Send one UTF-8 object per line on standard input. Read each reply before sending the next request. The first object returns `{"ready": true}`.

```jsonl
{"source":"draft: 15\r\npublished: 15\r\n"}
{"name":"read_source","arguments":{}}
{"name":"preview_change","arguments":{"line":"L2","before":"15","after":"30"}}
{"name":"submit_review","arguments":{"candidate_id":"p-73de2bf3dd2d9e8009cd0fee","check":"Draft stays 15 and published becomes 30."}}
```

This ID works for the exact example above. **Copy the returned ID** for other proposals. The process exits with code `0` after the first accepted submission. A rejected request or incomplete stream returns a JSON error and exits with code `2`.

The CLI accepts up to **64 calls** and **1 MiB per record** including its delimiter. It rejects duplicate keys, malformed UTF-8 and nonstandard numeric literals.

## Receipt and limits

- **Source identity.** Compare `source_sha256` with the SHA-256 digest of the current UTF-8 text before consuming an edit. Preserve raw line endings when loading the source.
- **Offsets.** The range begins at `edit.start` and excludes `edit.end`. Both are zero-based Unicode code point offsets. Confirm that the slice equals `edit.before`. Byte and UTF-16 offsets can differ.
- **Size.** The source and preview each allow 65,536 characters. Each fragment allows 8,192 and the check allows 512. NUL and isolated surrogates are rejected.
- **Privacy.** The library opens no network connection. Source and preview responses include the supplied text. Keep sensitive material out of logs.
