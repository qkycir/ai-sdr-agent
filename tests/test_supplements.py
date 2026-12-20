"""Business scope and provenance tests. No customer data or network access."""

import json
import unittest

from sdr.pipeline import supplement_sql
from supplements import verified_supplements, DETAIL

ENTITY = "明棠家居有限公司"
URL = "https://example.org/company"


def fact(phrase, count="3", field="mendian"):
    return {"field": field, "value": count, "source": URL, "quote": ENTITY + phrase}


def checked(*items, name=ENTITY):
    doc = URL + "\n" + "\n".join(i["quote"] for i in items)
    return verified_supplements(name, list(items), [URL], {"web_fetch": [doc]})


class EnrichmentTests(unittest.TestCase):
    def test_store_scope(self):
        item = fact("目前经营3家门店。")
        self.assertEqual(checked(item)["mendian"]["value"], "3")
        self.assertEqual(checked(item, name=None), {})
        self.assertEqual(checked(item, name="另一家公司"), {})
        self.assertEqual(checked(item, fact("目前经营4家门店。", "4")), {})
        self.assertEqual(
            verified_supplements(
                ENTITY, [item], [URL], {"web_search": [URL + item["quote"]]}
            ),
            {},
        )
        for phrase in (
            "全国共有3家加盟店",
            "计划开设3家门店",
            "目前经营4家门店",
            "有3家分公司",
            "去年末共有3家门店",
            "品牌共有3家门店",
        ):
            self.assertEqual(checked(fact(phrase)), {}, phrase)

    def test_human_and_transcript_win(self):
        info = checked(fact("现有3家门店"))
        a = dict(
            client="企业",
            business=["新购咨询"],
            sql=dict(company_name=ENTITY, mendian="2"),
            company={"supplements": info},
            turns=[],
        )
        self.assertEqual(supplement_sql(a)["sql"]["mendian"], "2")
        a["sql"]["mendian"] = None
        a["overrides"] = ["mendian"]
        self.assertIsNone(supplement_sql(a)["sql"]["mendian"])
        a["overrides"] = []
        self.assertEqual(supplement_sql(a)["sql"]["mendian"], "3")
        self.assertEqual(a["field_sources"]["mendian"]["url"], URL)

    def test_registration(self):
        doc = json.dumps(
            {
                "企业名称": ENTITY,
                "国标行业": {"门类": "制造业", "大类": "家具制造业"},
                "登记状态": "存续",
            },
            ensure_ascii=False,
        )
        self.assertEqual(
            verified_supplements(ENTITY, [], [DETAIL], {DETAIL: [doc]})["industry"][
                "value"
            ],
            "家具制造业",
        )
        self.assertFalse(
            verified_supplements("另一公司", [], [DETAIL], {DETAIL: [doc]})
        )

    def test_area_and_people_must_match(self):
        self.assertFalse(checked(fact("注册地址在杭州", "杭州", "area")))
        area = fact("实际经营地在杭州", "杭州", "area")
        count = fact("现有5名在职设计师", "5", "shejishi")
        self.assertEqual(set(checked(area, count)), {"area", "shejishi"})
        self.assertFalse(checked(fact("现有5名员工", "5", "shejishi")))

    def test_industry_corroboration(self):
        a = dict(
            client="企业",
            business=["新购咨询"],
            sql=dict(company_name=None, industry=None),
            company={
                "company_raw_name": "明棠",
                "matches": [
                    dict(term="明棠", match="原词", source=URL, category="全屋定制")
                ],
            },
            turns=[dict(id="T01", speaker="客户", text="我们是明棠全屋定制")],
            proof={},
        )
        self.assertIsNone(supplement_sql(a)["sql"]["industry"])
        a["turns"].append(dict(id="T02", speaker="客户", text="有橱柜和衣柜"))
        self.assertEqual(supplement_sql(a)["sql"]["industry"], "全屋定制")
        self.assertIsNone(a["sql"]["company_name"])
        self.assertEqual(a["proof"]["industry"], ["T01", "T02"])
