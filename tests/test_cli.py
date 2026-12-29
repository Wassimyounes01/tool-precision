import json
import subprocess
import sys
import unittest

from tool_precision import Review, tools


def run(command, data=b""):
    return subprocess.run([sys.executable, "-B", "-m", "tool_precision", command],
                          input=data, capture_output=True, timeout=10)


class CliTests(unittest.TestCase):
    def test_demo(self):
        result = run("demo")
        self.assertEqual(result.returncode, 0)
        demo = json.loads(result.stdout)
        self.assertEqual(demo["offer"]["preview"], "draft: 15\r\npublished: 30\r\n")
        self.assertTrue(demo["receipt"]["received"])

    def test_schemas(self):
        self.assertEqual(json.loads(run("schemas").stdout), tools())

    def test_json_lines(self):
        text = "β β\nβ"
        s = Review(text)
        s.read_source()
        offer = s.preview_change("L2", "β", "γ")
        rows = [
            {"source": text},
            {"name": "read_source", "arguments": {}},
            {"name": "preview_change", "arguments": {"line": "L2", "before": "β", "after": "γ"}},
            {"name": "submit_review", "arguments": {"candidate_id": offer["candidate_id"], "check": "Expect γ."}},
        ]
        result = run("review", "\n".join(json.dumps(row, ensure_ascii=False) for row in rows).encode())
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        ready, snapshot, preview, receipt = map(json.loads, result.stdout.splitlines())
        self.assertEqual(ready, {"ready": True})
        self.assertEqual(snapshot["source"]["lines"]["L2"], "β")
        self.assertEqual(preview, offer)
        self.assertEqual(receipt["edit"]["after"], "γ")

    def test_bad_input(self):
        for record in [b"{}", b'{"source": "x"}', b'{"source": "a", "source": "b"}',
                       b'{"source": NaN}', b'{"source":"\\ud800"}', b'\xff', b'[' * 2500,
                       b'{"source":"do-not-echo","extra":true}', b' ' * 1048577]:
            result = run("review", record)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stderr, b"")
            self.assertIn("error", json.loads(result.stdout.splitlines()[-1]))
            self.assertNotIn(b"do-not-echo", result.stdout)
