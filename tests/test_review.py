import json
import random
import unittest

from tool_precision import Review, ReviewError, tools
from tool_precision.review import SOURCE_LIMIT, SPAN_LIMIT


def start(source):
    session = Review(source)
    session.call("read_source", {})
    return session


class ReviewTests(unittest.TestCase):
    def test_identical_lines_have_distinct_offsets(self):
        s = start("cost=1\ncost=1\n")
        a = s.preview_change("L1", "1", "2")
        b = s.call("preview_change", {"line": "L2", "before": "1", "after": "2"})
        self.assertEqual(b["preview"], "cost=1\ncost=2\n")
        self.assertNotEqual(a["candidate_id"], b["candidate_id"])
        with self.assertRaises(ReviewError):
            s.submit_review(a["candidate_id"], "Wrong row.")
        result = s.call("submit_review", {"candidate_id": b["candidate_id"], "check": "Change second cost."})
        self.assertEqual(result["edit"], {"start": 12, "end": 13, "before": "1", "after": "2"})
        self.assertTrue(s.closed)

    def test_explicit_no_change_including_empty_text(self):
        for text in ("", "a", "a\r", "\n\n"):
            s = start(text)
            p = s.preview_change("L0", "", "")
            self.assertEqual(p["action"], "NO_CHANGE")
            self.assertEqual(p["preview"], text)
            receipt = s.submit_review(p["candidate_id"], "Insufficient evidence.")
            self.assertIsNone(receipt["edit"])

    def test_unique_in_scope_and_never_fuzzy(self):
        s = start("aaab\naaa\n")
        for args in [("L1", "aa", "!"), ("L2", "AA", "!"), ("ALL", "aaa", "!"),
                     ("L1", "aab", "aab"), ("L3", "x", "y"), ("L01", "b", "c"),
                     ("L0", "", "yes"), ("L1", "", "hi"), ("L1", "aab", "y\n"),
                     ("ALL", "", "new"), ("L2", "aa ", "q")]:
            with self.subTest(args=args), self.assertRaises(ReviewError):
                s.preview_change(*args)
        self.assertEqual(s.preview_change("L1", "aab", "B")["preview"], "aB\naaa\n")

    def test_stable_ids_bind_source_and_edit(self):
        def token(text, after="new"):
            return start(text).preview_change("L1", "old", after)["candidate_id"]
        self.assertEqual(token("old"), token("old"))
        self.assertNotEqual(token("old"), token("old\n"))
        self.assertNotEqual(token("old"), token("old", "NEW"))

    def test_bad_preview_revokes_candidate(self):
        s = start("a")
        for bad in [None, {"line": "L1", "before": "b", "after": "z"}, {"line": "L1"}]:
            offer = s.preview_change("L1", "a", "z")
            with self.assertRaises(ReviewError):
                s.call("preview_change", bad)
            with self.assertRaises(ReviewError):
                s.submit_review(offer["candidate_id"], "Stale preview.")

    def test_order_and_close(self):
        s = Review("one")
        with self.assertRaises(ReviewError):
            s.preview_change("L1", "one", "two")
        s.read_source()
        with self.assertRaises(ReviewError):
            s.submit_review("p", "No preview yet.")
        cid = s.preview_change("L1", "one", "two")["candidate_id"]
        for bad in ("", "   ", "a\nb", "a" * 513, False, [], None):
            with self.assertRaises(ReviewError):
                s.submit_review(cid, bad)
        s.submit_review(cid, "Expect two.")
        for name in ("read_source", "preview_change", "submit_review"):
            with self.assertRaises(ReviewError):
                s.call(name, {})

    def test_caller_cannot_change_snapshot_or_edit_by_mutating_response(self):
        s = Review("x\ry\n")
        snapshot = s.read_source()
        snapshot["source"]["lines"]["L1"] = "z"
        snapshot["source"]["endings"].clear()
        self.assertEqual(s.read_source()["source"]["endings"], ["CR", "LF"])
        p = s.preview_change("L1", "x", "y")
        p["preview"] = "other"
        self.assertEqual(s.submit_review(p["candidate_id"], "Expect y.")["edit"]["after"], "y")

    def test_mixed_terminators_and_exact_span(self):
        s = start("a\nb\r\nc\rd")
        self.assertEqual(s.read_source()["source"]["endings"], ["LF", "CRLF", "CR"])
        result = s.preview_change("ALL", "b\r\nc", "d\r\ne")
        self.assertEqual(result["preview"], "a\nd\r\ne\rd")
        for before, after in [("b\r", "B\r"), ("\nc", "\nC"), ("b\r\nc", "d\ne"), ("d", "")]:
            with self.assertRaises(ReviewError):
                s.preview_change("ALL", before, after)
        with self.assertRaises(ReviewError):
            start("x\ry\nz").preview_change("L2", "y", "")

    def test_unicode_and_tabs(self):
        s = start("🐦\t\u2028x\r\n")
        self.assertEqual(s.read_source()["source"]["lines"], {"L1": "🐦\t\u2028x"})
        p = s.preview_change("L1", "x", "")
        self.assertEqual(p["preview"], "🐦\t\u2028\r\n")
        self.assertEqual(s.submit_review(p["candidate_id"], "Drop x.")["edit"]["start"], 3)

    def test_generated_round_trips(self):
        rng = random.Random(294)
        for _ in range(400):
            lines = [rng.choice(["abc", "🙂abc", "\tabc xx", "a\u2028abc"]) for _ in range(rng.randint(1, 40))]
            ends = [rng.choice(["\n", "\r\n", "\r"]) for _ in lines]
            if rng.choice([True, False]):
                ends[-1] = ""
            original = "".join(a + b for a, b in zip(lines, ends))
            i = rng.randrange(len(lines))
            s = start(original)
            p = s.preview_change(f"L{i+1}", "abc", "XX")
            lines[i] = lines[i].replace("abc", "XX")
            self.assertEqual(p["preview"], "".join(a + b for a, b in zip(lines, ends)))
            edit = s.submit_review(p["candidate_id"], "Check target.")["edit"]
            self.assertEqual(original[edit["start"]:edit["end"]], edit["before"])
            self.assertEqual(original[:edit["start"]] + edit["after"] + original[edit["end"]:], p["preview"])

    def test_shape_and_limits(self):
        for bad in [None, 1, "x\0", "\ud800", "x" * (SOURCE_LIMIT + 1)]:
            with self.assertRaises(ReviewError):
                Review(bad)
        s = start("x" * (SOURCE_LIMIT - 1) + "y")
        for name, args in [(None, {}), ([], {}), ("__init__", {}), ("read_source", {"path": "abc"}),
                           ("read_source", []), ("preview_change", {"line": {}, "before": "y", "after": ""})]:
            with self.assertRaises(ReviewError):
                s.call(name, args)
        for after in ["zz", "q" * (SPAN_LIMIT + 1), "\udfff", "\0"]:
            with self.assertRaises(ReviewError):
                s.preview_change("L1", "y", after)

    def test_schemas_are_fresh_and_closed(self):
        definitions = json.loads(json.dumps(tools()))
        self.assertEqual([d["function"]["name"] for d in definitions],
                         ["read_source", "preview_change", "submit_review"])
        for d in definitions:
            params = d["function"]["parameters"]
            self.assertEqual(params["required"], list(params["properties"]))
            self.assertFalse(params["additionalProperties"])
        tools()[0].clear()
        self.assertEqual(definitions, tools())
