"""Five tiny hand-made checks for scripts/score.py.

Run from the project root:
    python tests/test_score.py
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from score import score  # noqa: E402

# "Set an alarm for 7 tomorrow": no repeat was said, so repeat_text is null
ALARM = {"intent": "alarm_set", "date_text": "రేపు", "time_text": "ఉదయం 7", "repeat_text": None}
UNSUPPORTED = {"intent": "unsupported"}


def as_json(output: dict) -> str:
    return json.dumps(output, ensure_ascii=False)


class TestScore(unittest.TestCase):
    def test_perfect(self):
        res = score({"a": ALARM, "b": UNSUPPORTED},
                    {"a": as_json(ALARM), "b": as_json(UNSUPPORTED)})
        self.assertEqual(res["json_parse"]["rate"], 1)
        self.assertEqual(res["intent_accuracy"]["rate"], 1)
        self.assertEqual(res["unsupported_accuracy"]["rate"], 1)
        for field in ("date_text", "time_text", "repeat_text"):
            self.assertEqual(res["field_match"][field]["rate"], 1)
        self.assertEqual(res["invented_overall"]["count"], 0)

    def test_wrong_intent(self):
        res = score({"a": ALARM}, {"a": as_json(ALARM | {"intent": "alarm_query"})})
        self.assertEqual(res["json_parse"]["rate"], 1)
        self.assertEqual(res["intent_accuracy"]["rate"], 0)
        # Fields are not compared when the intent is wrong
        self.assertEqual(res["field_match"]["date_text"]["total"], 0)

    def test_invented_field(self):
        res = score({"a": ALARM}, {"a": as_json(ALARM | {"repeat_text": "ప్రతి రోజు"})})
        self.assertEqual(res["intent_accuracy"]["rate"], 1)
        self.assertEqual(res["invented"]["repeat_text"], {"count": 1, "total": 1, "rate": 1})
        self.assertEqual(res["field_match"]["repeat_text"]["rate"], 0)
        self.assertEqual(res["field_match"]["date_text"]["rate"], 1)

    def test_fenced_json(self):
        res = score({"a": ALARM}, {"a": f"```json\n{as_json(ALARM)}\n```"})
        self.assertEqual(res["json_parse"]["rate"], 1)
        self.assertEqual(res["intent_accuracy"]["rate"], 1)
        self.assertEqual(res["field_match"]["time_text"]["rate"], 1)

    def test_broken_json(self):
        res = score({"a": ALARM}, {"a": '{"intent": "alarm_set", "date_text": "రేపు"'})
        self.assertEqual(res["parse_failures"], 1)
        # A broken answer counts as a wrong intent, and is left out of the other counts
        self.assertEqual(res["intent_accuracy"], {"count": 0, "total": 1, "rate": 0})
        self.assertEqual(res["field_match"]["date_text"]["total"], 0)
        self.assertEqual(res["invented_overall"]["total"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
