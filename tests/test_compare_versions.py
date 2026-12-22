"""Checks for scripts/compare_versions.py with a stand-in for the model. Answers go to a temporary folder.

Run from the project root (with the project's .venv):
    python tests/test_compare_versions.py
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import compare_versions as cv  # noqa: E402

STYLES = cv.load_styles()
MESSAGES = cv.rb.build_messages()["zeroshot"]
DAY4 = cv.rb.RESULTS_DIR / "preds_v1.jsonl"


class TestCompare(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        (self.dir / "preds_v1.jsonl").write_bytes(DAY4.read_bytes())
        self.model = self.dir / "fake.gguf"
        self.model.write_bytes(b"GGUF")
        self.asked, self.crash_after = [], None
        self.server = mock.Mock()
        for target, value in (("RESULTS_DIR", self.dir), ("start_server", mock.Mock(return_value=self.server)), ("ask", self.ask)):
            patch = mock.patch.object(cv.rb, target, value)
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, messages, text):
        """A perfect model: it answers with the label."""
        if text == "hello":
            return "", "stop"
        if self.crash_after is not None and len(self.asked) >= self.crash_after:
            raise ConnectionError("the laptop crashed")
        self.asked.append(text)
        label = next(r["output"] for rows in STYLES.values() for r in rows if r["text"] == text)
        return json.dumps(label, ensure_ascii=False), "stop"

    def run_version(self, version="v2", limit=None):
        with contextlib.redirect_stdout(io.StringIO()):
            cv.answer_version(version, str(self.model), STYLES, MESSAGES, limit)

    def report(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return cv.report(STYLES)

    def test_day4_answers_fit_and_give_the_day4_scores(self):
        cv.check_day4_answers(STYLES["original"], MESSAGES)
        v1 = self.report()["original"]["v1"]
        self.assertEqual([v1[k]["count"] for k in ("whole_answer", "intent_accuracy", "invented_overall")], [68, 88, 6])

    def test_crash_and_continue(self):
        self.crash_after = 130  # in the middle of a style
        with self.assertRaises(ConnectionError):
            self.run_version()
        self.server.terminate.assert_called_once()  # no model is left in memory
        saved = sum(len(cv.rb.load_rows(p)) for p in self.dir.glob("preds_v2_*.jsonl"))
        self.assertGreaterEqual(saved, 130)
        last = max(self.dir.glob("preds_v2_*.jsonl"), key=lambda p: p.stat().st_mtime_ns)
        with last.open("ab") as f:
            f.write(b'{"id": "massive-5')  # a line cut off by the crash
        self.crash_after = None
        self.run_version()
        self.assertEqual(len(self.asked), len(set(self.asked)))  # nothing was asked twice
        for style in STYLES:
            self.assertEqual({a["id"] for a in cv.rb.load_rows(cv.answers_path("v2", style))}, {r["id"] for r in STYLES[style]})
        self.assertEqual(cv.questions_left("v2", STYLES), 0)

    def test_v1_reuses_day4(self):
        self.run_version("v1")
        self.assertFalse(set(self.asked) & {r["text"] for r in STYLES["original"]})
        self.assertEqual((self.dir / "preds_v1.jsonl").read_bytes(), DAY4.read_bytes())  # never changed

    def test_report(self):
        self.run_version("v1")
        self.run_version("v2")
        res = self.report()
        self.assertEqual({k: v["rows"] for k, v in res.items()}, {
            "original": 100, "a": 100, "a, only the rows that changed": 40, "b": 100, "c": 100,
            "c, only the rows that changed": 79})
        self.assertEqual((res["original"]["v2"]["whole_answer"]["count"], len(res["original"]["newly_right"]),
                          res["original"]["newly_wrong"]), (99, 31, []))
        # 99 is the most any model can get: "రాబోయే ఈవెంట్స్" is in the 100 rows twice, with two labels
        self.assertIsNone(res["original"]["v1"]["seconds"])  # Day 4's times are not used

    def test_limit(self):
        self.run_version(limit=2)
        self.assertEqual(len(self.asked), 8)
        self.assertNotIn("v2", self.report()["original"])  # an unfinished style is not scored

    def test_another_model_is_not_mixed_in(self):
        self.run_version(limit=1)
        self.model.write_bytes(b"GGUF, a new file")
        with self.assertRaises(SystemExit):
            self.run_version()

    def test_all_right(self):
        gold = {"intent": "lists_query", "list_text": "x", "item_text": None}
        for raw, ok in (('{"intent": "lists_query", "list_text": " x ", "item_text": null}', True),
                        ('{"intent": "lists_query", "list_text": "x", "item_text": "y"}', False),
                        ('{"intent": "lists_query", "list_text": "x", "date_text": "y"}', False),
                        ('{"intent": "lists_remove", "list_text": "x"}', False), ("no", False)):
            self.assertEqual(cv.all_right(gold, raw), ok, raw)

    def test_v2_file(self):
        with mock.patch.object(cv, "V2_DIR", self.dir / "v2"), self.assertRaisesRegex(SystemExit, "found 0"):
            cv.find_v2()
        with mock.patch.object(cv, "V2_DIR", self.dir), self.assertRaisesRegex(SystemExit, "still copying"):
            cv.find_v2()


if __name__ == "__main__":
    unittest.main()
