"""Command-line adapter. Input consists only of JSON data on stdin."""

import argparse
import json
import sys

from . import Review, ReviewError, tools

MAX_RECORD = 1_048_576
MAX_CALLS = 64


def _object(items):
    data = {}
    for key, value in items:
        if key in data:
            raise ReviewError("Duplicate JSON key.")
        data[key] = value
    return data


def _number(_):
    raise ReviewError("Numeric values are unsupported in this protocol.")


def _read(stream, keys):
    data = stream.readline(MAX_RECORD + 1)
    if not data:
        raise ReviewError("Stream ended before submission.")
    if len(data) > MAX_RECORD:
        raise ReviewError("JSON record exceeds the byte limit.")
    try:
        row = json.loads(data.decode("utf-8"), object_pairs_hook=_object,
                         parse_int=_number, parse_float=_number, parse_constant=_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ReviewError("Malformed UTF-8 JSON record.") from None
    if type(row) is not dict or row.keys() != keys:
        raise ReviewError("Expected a JSON object with " + ", ".join(sorted(keys)) + ".")
    return row


def _emit(data):
    print(json.dumps(data, ensure_ascii=True, allow_nan=False), flush=True)


def _review(stream):
    session = Review(_read(stream, {"source"})["source"])
    _emit({"ready": True})
    for _ in range(MAX_CALLS):
        request = _read(stream, {"name", "arguments"})
        _emit(session.call(request["name"], request["arguments"]))
        if session.closed:
            return
    raise ReviewError("Session tool call limit reached.")


def _demo():
    session = Review("draft: 15\r\npublished: 15\r\n")
    snapshot = session.read_source()
    offer = session.preview_change("L2", "15", "30")
    receipt = session.submit_review(offer["candidate_id"], "Draft stays 15 and published becomes 30.")
    return {"snapshot": snapshot, "offer": offer, "receipt": receipt}


def main():
    parser = argparse.ArgumentParser(description="Preview one in-memory text edit.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Run a complete synthetic review.")
    commands.add_parser("schemas", help="Print function tool definitions.")
    commands.add_parser("review", help="Use JSON Lines on standard input and output.")
    args = parser.parse_args()
    try:
        if args.command == "demo":
            _emit(_demo())
        elif args.command == "schemas":
            _emit(tools())
        else:
            _review(sys.stdin.buffer)
    except ReviewError as exc:
        _emit({"error": str(exc)})
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
