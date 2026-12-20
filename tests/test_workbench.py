"""Offline business and review tests. Do not access cloud services or private recordings."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch
from sdr.pipeline import FIELDS, assemble, company_check, extract, identify, text_turns, validate
from sdr.reviewing import revise, exportable
from sdr.providers import ProcessingError


def example(personal=False):
    turn = "我以个人名义申请" if personal else "我们是青禾"
    turns = text_turns("销售：你好\n客户：" + turn + "，试用多少钱？")
    raw = dict(
        client="个人" if personal else "企业",
        business=["新购咨询"],
        facts={"company_raw_name": None if personal else "青禾"},
        signals=[dict(kind="ask_price", turn="T02", quote="多少钱")],
        evidence={"client": ["T02"], "company_raw_name": ["T02"]},
    )
    return turns, raw


def record(personal=False):
    a = validate(*example(personal))
    return assemble(a, company_check(a, {}))


class BusinessTests(unittest.TestCase):
    def test_missing_signal_kind_is_retried(self):
        turns, raw = example(True)
        incomplete = dict(raw, signals=[dict(turn="T02", quote="多少钱")])
        with patch("sdr.pipeline.chat", side_effect=[incomplete, raw]) as chat:
            analysis = extract(turns, "test")
        self.assertEqual(chat.call_count, 2)
        self.assertIn("kind", chat.call_args.args[0].split("问题：")[-1])
        self.assertEqual(analysis["score"]["intent_level"], "high")

    def test_evaluation_and_decline_are_independent_of_company_review(self):
        turns = text_turns("客户：出图慢，学会后再选版本。\n销售：近期会开通吗？\n客户：目前没有开通打算。")
        signals = [dict(kind="pain", turn="T01", quote="出图慢")]
        raw = dict(business=["新购咨询"], facts={}, evidence={}, signals=signals)
        for source, level, score in [(turns[:1], "medium", 20), (turns, "low", 0)]:
            if level == "low":
                signals.append(dict(kind="decline", turn="T03", quote="没有开通打算"))
            analysis = validate(source, raw)
            row = assemble(analysis, company_check(analysis, {}))
            self.assertEqual(row["sql"]["intent_level"], level)
            self.assertEqual(row["score"]["intent_score"], score)
            self.assertEqual(row["score"]["breakdown"]["need"], 20)
            self.assertEqual(row["sql"]["demand_summary"], "出图慢")
            self.assertEqual(row["proof"]["demand_summary"], ["T01"])
            self.assertIn("company_name", row["issues"])
            self.assertNotIn("intent_level", row["issues"])

    def test_personal_auto(self):
        a = record(True)
        self.assertTrue(exportable(a))
        self.assertEqual(list(a["sql"]), FIELDS)
        self.assertEqual(a["sql"]["confidence_score"], 0.8)
        self.assertIsNone(a["sql"]["company_name"])

    def test_bare_answer(self):
        _, r = example(True)
        turns = text_turns("销售：工作室还未注册是吗？\n客户：对，试用多少钱？")
        a = validate(turns, r)
        self.assertEqual(a["client"], "个人")
        self.assertEqual(a["proof"]["client"], ["T01", "T02"])
        turns[0]["text"] = "现在用个人版吗？"
        self.assertEqual(validate(turns, r)["client"], "待确认")

    def test_unconfirmed_brand(self):
        a = record()
        self.assertEqual(a["sql"]["intent_level"], "high")
        self.assertEqual(a["sql"]["confidence_score"], 0.5)
        self.assertFalse(exportable(a))
        with self.assertRaises(ProcessingError):
            revise(a, {}, "核实")
        draft = revise(a, {}, "等待补充", draft=True)
        self.assertFalse(exportable(draft))
        new = revise(draft, {"company_name": "示例甲有限公司"}, "核对执照")
        self.assertTrue(exportable(new))
        self.assertIsNone(a["sql"]["company_name"])

    def test_change_grade(self):
        a = revise(record(True), {"intent_level": "low"}, "客户明确拒绝")
        self.assertEqual(a["sql"]["intent_reason"], "客户明确拒绝")
        self.assertIn("暂缓", a["sql"]["next_action"])

    def test_role_change_invalidates_evidence(self):
        with self.assertRaises(ProcessingError):
            revise(record(True), {}, "标注有误", roles={"T02": "销售"})
        t, r = example(True)
        r["signals"][0]["quote"] = "编造的请求"
        with self.assertRaises(ValueError):
            validate(t, r)

    def test_after_sales_and_mixed(self):
        t, r = example(True)
        for tags, allowed in [
            (["售后服务"], False),
            (["续费与增购", "售后服务"], True),
        ]:
            r["business"] = tags
            a = validate(t, r)
            result = assemble(a, company_check(a, {}))
            self.assertEqual(exportable(result), allowed)
            if not allowed:
                self.assertIsNone(result["sql"]["intent_level"])

    def test_external_proof(self):
        company = "青禾装饰有限公司"
        address = "青禾城东专营店"
        url = "https://example.org/disclosure"
        quote = address + "经营主体为" + company
        code = "91330000ABCDEFGH12"
        data = {
            "company_raw_name": "青禾",
            "company_context": "我是" + address + "的设计师",
        }
        conclusion = {
            "company_name": company,
            "candidates": [company],
            "references": [url, identify.DETAIL],
            "reason": "门店经营者公开公示",
            "follow_up": None,
            "binding": dict(
                anchor=address, url=url, quote=quote, unique=True, credit_code=code
            ),
        }

        def verify(raw, con):
            rows = []
            for i, (tool, out) in enumerate(
                [
                    ("web_fetch", url + quote),
                    (identify.DETAIL, company + " 存续 " + code),
                ]
            ):
                rows.extend(
                    [
                        dict(type="tool_call", callId=i, tool=tool),
                        dict(
                            type="tool_result", callId=i, status="completed", result=out
                        ),
                    ]
                )
            rows.append(
                dict(
                    type="final",
                    reason=dict(kind="completed"),
                    text="```json\n" + json.dumps(con) + "\n```",
                )
            )
            return identify.parse_events(raw, "\n".join(map(json.dumps, rows)))

        self.assertEqual(verify(data, conclusion)["company_name"], company)
        self.assertIsNone(
            verify(dict(data, company_context="我是杭州的客户"), conclusion)[
                "company_name"
            ]
        )
        self.assertIsNone(verify(data, dict(conclusion, binding=None))["company_name"])


class StorageTests(unittest.TestCase):
    def test_atomic_batch_history_and_undo(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"SDR_DATA": tmp}),
        ):
            from sdr import app

            with app.db(True) as c:
                for i in ["a", "b"]:
                    s = app.dump(record(True))
                    c.execute(
                        "INSERT INTO calls (id,status,original,current) VALUES (?,?,?,?)",
                        (i, "AI 自动通过", s, s),
                    )
            items = [
                dict(
                    id=i,
                    version=1,
                    patch={"intent_level": "medium"},
                    note="核对客户需求",
                )
                for i in ("a", "b")
            ]
            items[1]["version"] = 2
            with self.assertRaises(ProcessingError):
                app.review(dict(items=items))
            self.assertEqual(app.detail("a")["version"], 1)
            items[1]["version"] = 1
            app.review(dict(items=items, preview=True))
            self.assertEqual(app.detail("a")["version"], 1)
            batch = app.review(dict(items=items))["batch"]
            self.assertEqual(app.detail("b")["intent"], "medium")
            self.assertEqual(app.detail("b")["original"]["intent_level"], "high")
            self.assertEqual(len(app.export({"ids": ["a", "a", "b"]})), 2)
            app.undo({"batch": batch})
            self.assertTrue(app.detail("a")["history"][0]["undone"])
            self.assertEqual(app.detail("b")["intent"], "high")
            with self.assertRaises(ProcessingError):
                app.review(dict(items=items))

            stamp = app.recorded_at("[2]1234-20260613175545-clip.mp3")
            self.assertEqual(stamp, "2026-06-13T17:55:45")
            self.assertIsNone(app.recorded_at("record-20260613175545.mp3"))
            self.assertIsNone(app.recorded_at("[2]1234-20261535175545-clip.mp3"))
            with app.db(True) as c:
                c.execute(
                    "UPDATE calls SET media='a.mp3',fingerprint='sig' WHERE id='a'"
                )
                c.execute(
                    "INSERT INTO recording_times VALUES ('sig',?,'录音文件名')",
                    (stamp,),
                )
            detail = app.detail("a")
            self.assertIsNone(detail["original"]["call_time"])
            self.assertEqual(detail["analysis"]["sql"]["call_time"], stamp)
            self.assertEqual(app.export({"ids": ["a"]})[0]["call_time"], stamp)
            self.assertIsNone(app.export({"ids": ["b"]})[0]["call_time"])

            number = "1" + "38" + "0" * 8
            with app.db(True) as c:
                app.register_recording(
                    c, "sig", "[5]234-20260613175545-" + number + "-0001-record.mp3"
                )
            self.assertEqual(app.detail("a")["phone"], number)
            self.assertEqual(app.export({"ids": ["a"]})[0]["phone"], number)
            self.assertEqual(len(app.export({"ids": ["a"]})[0]), 15)
            newnum = "1" + "39" + "0" * 8
            app.review(
                {
                    "items": [
                        {
                            "id": "a",
                            "version": app.detail("a")["version"],
                            "note": "按客户要求改回访号码",
                            "patch": {"phone": newnum},
                        }
                    ]
                }
            )
            self.assertEqual(app.detail("a")["phone"], newnum)

            entity = "明棠家居有限公司"
            item = {
                "id": "b",
                "version": app.detail("b")["version"],
                "note": "登记材料已核实",
                "patch": {"company_name": entity, "client": "企业"},
            }
            batch = app.review({"items": [item]})["batch"]
            with (
                patch.object(app, "keys", return_value={}),
                patch.object(
                    app.identify,
                    "identify",
                    return_value={
                        "company_name": entity,
                        "supplements": {
                            "mendian": {
                                "subject": entity,
                                "value": "3",
                                "label": "公开网页",
                            }
                        },
                    },
                ),
            ):
                response = app.supplement(
                    "b", {"version": app.detail("b")["version"]}, None
                )
                self.assertEqual(response["fields"], ["mendian"])
            self.assertEqual(app.export({"ids": ["b"]})[0]["mendian"], "3")
            app.undo({"batch": batch})
            self.assertIsNone(app.export({"ids": ["b"]})[0]["mendian"])

    def test_time_edit(self):
        r = record(True)
        self.assertEqual(
            revise(r, {"call_time": "2026-06-01 11:32:20"}, "核实通话时间")["sql"][
                "call_time"
            ],
            "2026-06-01T11:32:20",
        )
        with self.assertRaises(ProcessingError):
            revise(r, {"call_time": "时间未知"}, "无效时间")
