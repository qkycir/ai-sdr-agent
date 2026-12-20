"""Regression coverage for customer confirmations and staff corrections."""

from unittest import TestCase
from unittest.mock import patch

from sdr.pipeline import check_company_answer, text_turns, validate, assemble
from sdr.reviewing import revise, exportable

NAME = "示例甲家居有限公司"


def dialogue(answer="对呀。", between="看您提交的资料是这一家。", role="客户"):
    turns = text_turns(
        f"销售：您是{NAME}吗？\n销售：{between}\n{role}：{answer}\n客户：一年多少钱？"
    )
    analysis = validate(
        turns,
        dict(
            client="企业",
            business=["新购咨询"],
            facts={"company_raw_name": NAME},
            signals=[dict(turn="T04", kind="ask_price", quote="多少钱")],
            evidence={"company_raw_name": ["T01", "T03"], "client": ["T01", "T03"]},
        ),
    )
    return turns, analysis


ANSWER = dict(
    question="T01", answer="T03", reply="对呀", speaker="客户", confirmed=True
)


class ConfirmationTests(TestCase):
    @patch("sdr.pipeline.chat", return_value=ANSWER)
    def test_readback_requires_registration(self, chat):
        turns, a = dialogue()
        check_company_answer(turns, a, None)
        self.assertEqual(a["facts"]["company_raw_name"], NAME)
        self.assertEqual(a["company_confirmation"]["answer"], "T03")
        self.assertFalse(exportable(assemble(a, {"company_name": None})))
        self.assertTrue(exportable(assemble(a, {"company_name": NAME})))

    @patch("sdr.pipeline.chat", return_value=ANSWER)
    def test_question_reply_rejects_ambiguity(self, chat):
        for pair in [
            dialogue("不是"),
            dialogue("对呀，但是我不是这家公司"),
            dialogue(between="您用过这个软件吗？"),
            dialogue(role="销售"),
        ]:
            turns, a = pair
            check_company_answer(turns, a, None)
            self.assertIsNone(a["facts"]["company_raw_name"])

    @patch("sdr.pipeline.chat", return_value=ANSWER)
    def test_isolated_asr_reply_and_ambiguous_voice(self, chat):
        turns, a = dialogue(role="销售")
        turns[2]["speaker"] = "未知"
        check_company_answer(turns, a, None)
        self.assertEqual(a["turns"][2]["speaker"], "客户")
        self.assertEqual(turns[2]["speaker"], "未知")
        turns, a = dialogue("对呀，稍后我派同事帮您开通。", role="销售")
        turns[2]["speaker"] = "未知"
        check_company_answer(turns, a, None)
        self.assertIsNone(a["facts"]["company_raw_name"])

    @patch("sdr.pipeline.chat", return_value={"confirmed": False})
    def test_unverified_company_is_not_confirmed(self, chat):
        turns, a = dialogue()
        check_company_answer(turns, a, None)
        self.assertIsNone(a["facts"]["company_raw_name"])

    def test_unrelated_review_survives_batch_without_citations(self):
        _, a = dialogue()
        before = assemble(a, {"company_name": None})
        after = revise(
            before, {"intent_level": "medium"}, "客户尚在对比方案", batch=True
        )
        self.assertEqual(after["status"], "待人工审核")
        self.assertIn("company_name", after["issues"])
        self.assertNotIn("company_name", after["resolved"])
        self.assertFalse(exportable(after))
        self.assertEqual(after["sql"]["intent_reason"], "客户尚在对比方案")
        self.assertEqual(before["proof"], after["proof"])
