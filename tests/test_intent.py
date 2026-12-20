import itertools
import json
import secrets
import unittest
from pathlib import Path
from unittest.mock import patch

from sdr.intent import RULES, analyze_intent, score_intent


def grade(*kinds):
    lines = [{"id": str(i), "speaker": "客户", "text": k} for i, k in enumerate(kinds)]
    return score_intent(
        lines, [{"turn": t["id"], "quote": t["text"], "kind": t["text"]} for t in lines]
    )


class IntentTests(unittest.TestCase):
    def test_each_request_is_high(self):
        for kind in ("ask_price", "ask_materials", "ask_wechat", "ask_trial", "ask_demo", "commit"):
            with self.subTest(kind=kind):
                result = grade(kind)
                self.assertEqual((result["intent_level"], result["intent_score"]), ("high", 55))

    def test_all_score_combinations(self):
        options = [[None, *group] for group in RULES.values()]
        for group in itertools.product(*options):
            result = grade(*(v for v in group if v))
            self.assertEqual(
                result["intent_level"] == "high", group[0] not in (None, "accept"), group
            )
            self.assertLessEqual(sum(result["breakdown"].values()), 100)

    def test_caps_and_boundaries(self):
        self.assertEqual(grade("accept", "pain", "window", "accepted", "seats")["intent_score"], 50)
        self.assertEqual(grade("ask_price", "ask_materials", "ask_wechat")["intent_score"], 55)
        self.assertEqual(grade("evaluating")["intent_level"], "medium")
        self.assertEqual(
            grade("ask_demo", "pain", "window", "accepted", "seats")["intent_score"], 100
        )
        self.assertEqual(grade("browsing", "accept")["intent_level"], "low")

    def test_negative_and_unknown(self):
        result = grade("pain", "ask_price", "accepted", "decline")
        self.assertEqual((result["intent_level"], result["intent_score"]), ("low", 0))
        for item in [
            grade(),
            grade("accept"),
            grade("seats", "accepted"),
            grade("conflict", "ask_price"),
        ]:
            self.assertIsNone(item["intent_score"])
            self.assertIsNone(item["intent_level"])
            self.assertTrue(item["intent_needs_review"])

    def test_evidence_origin(self):
        turns = [
            {"id": "T01", "speaker": "销售", "text": "加微信吧"},
            {"id": "T02", "speaker": "客户", "text": "行"},
        ]
        for tid in ("T01", "T02", "T03"):
            with self.assertRaises(ValueError):
                score_intent(turns, [{"kind": "ask_wechat", "turn": tid, "quote": "加微信吧"}])

    def test_workflow_example(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        sample = json.loads(
            (docs / "00_AI_SDR_Agent_系统设计文档.md")
            .read_text(encoding="utf-8")
            .split("```json\n")[1]
            .split("```")[0]
        )
        turns = [
            {
                "id": "T06",
                "speaker": "客户",
                "text": "设计部大概 15 个人，现在用的是别的软件，出图慢，而且跟工厂对接经常出错。",
            },
            {
                "id": "T08",
                "speaker": "客户",
                "text": "最好下个月就能试一下，预算的话，一年几万块我们能接受。",
            },
            {"id": "T10", "speaker": "客户", "text": "行，你加这个手机号就行。"},
        ]
        signals = sample["signals"]
        self.assertEqual(score_intent(turns, signals)["intent_score"], 95)
        self.assertEqual(
            score_intent(turns, [s for s in signals if s["turn"] != "T08"])["intent_score"], 25
        )

    def test_official_only(self):
        with patch("urllib.request.build_opener") as opener:
            client = opener.return_value
            client.open.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"choices": [{"finish_reason": "stop", "message": {"content": '{"signals":[]}'}}]}
            )
            analyze_intent([], api_key=secrets.token_urlsafe(16))
            request = client.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.deepseek.com/chat/completions")
            self.assertEqual(json.loads(request.data)["model"], "deepseek-flash")
