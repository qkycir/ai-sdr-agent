"""Verify field-level evidence returned by the company skill before it reaches a lead."""

from __future__ import annotations

import json
import re
from datetime import datetime
from urllib.parse import urlsplit

DETAIL = "get_company_registration_info"
QUALIFIERS = re.compile(
    r"累计|规划|拟开|拟建|拟设|新开|筹备|预计|计划|力争|目标|已关闭|关停|曾经|年末|截至20\d\d年|加盟|经销商|"
    r"授权门店|合作门店|全国|全球|全市|品牌|连锁网络|旗下品牌|分支机构|分公司|上年|超过|近\d|多家|累计服务"
)
TOTAL = re.compile(
    r"(?:目前|现有|现经营|现运营|拥有|运营|经营|设有|开设|共有|合计|共计|共|总计|总数为|数量为|门店数[：:为]?)"
    r"(?:在营|自营|直营|门店|店铺|共|约|拥有|在营业|线下|经营|实体|运营|有|开设|管理|设有|[：: ]){0,5}"
    r"(?<!\d)(\d{1,6})\s*家(?:在营|自营|直营|线下|实体)?(?:门店|店铺|专卖店|店面|体验店|销售店|店|展厅)"
)
COUNT_AFTER = re.compile(
    r"(?:直营|在营|自营)?门店(?:总数|数量|数)(?:为|是|：|:)?\s*(\d{1,6})\s*家"
)
DESIGNERS = re.compile(
    r"(?:现有|目前|在岗|共有|拥有|配备)(?:共|有|在职|在岗)?\s*(\d{1,5})\s*[名位个](?:在职|在岗|专职)?设计师"
)


def _valid_fact(k, value, quote):
    """A fact must be an explicit statement, never a count of search hits."""
    if k == "area":
        return (
            len(value) >= 2
            and value in quote
            and re.search(
                r"经营场所|实际经营地|营业地址|办公地址|门店地址|办公地|运营地址", quote
            )
            and not re.search("注册地址|注册地|总部地址|迁出|拟迁", quote)
        )
    if k == "industry":
        return (
            2 <= len(value) <= 24
            and value in quote
            and re.search(r"主营|主要从事|专注|所属行业|从事|行业分类|主要业务", quote)
            and not re.search(r"非主营|不从事|拟开展|不包括", quote)
        )
    if k not in ("mendian", "shejishi") or not re.fullmatch(r"[1-9]\d{0,5}", value):
        return False
    if QUALIFIERS.search(quote) or re.search(
        r"约\d|至少|逾\d|最多|不超过|余家|以上|以下|其他单位|子公司|关联公司|招聘",
        quote,
    ):
        return False
    patterns = [TOTAL, COUNT_AFTER] if k == "mendian" else [DESIGNERS]
    counts = {m.group(1) for p in patterns for m in p.finditer(quote)}
    return counts == {value}


def registration_fields(name, records):
    """Read only the matched company's registered classification; never its legal representative."""
    seen = {}
    for record in records:
        try:
            data = json.loads(record)
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("企业名称") != name:
            continue
        classification = data.get("国标行业")
        if not isinstance(classification, dict):
            continue
        if any(
            flag in str(data.get("登记状态", "")) for flag in ("注销", "吊销", "撤销")
        ):
            continue
        levels = [classification.get(k) for k in ("门类", "大类", "中类", "小类")]
        values = list(
            dict.fromkeys(
                v
                for v in levels
                if isinstance(v, str)
                and v.strip() not in ("", "-", "未知", "暂无", "其他")
            )
        )
        if values and len(values[-1]) <= 48:
            seen[values[-1]] = {
                "value": values[-1],
                "label": "企查查国标行业",
                "subject": name,
                "quote": "登记行业为" + " / ".join(values),
                "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
    return {"industry": next(iter(seen.values()))} if len(seen) == 1 else {}


def verified_supplements(name, proposed, references, accepted):
    """Require a unique, verified legal entity, an observed source and a matching quote."""
    if not name:
        return {}
    if not isinstance(proposed, list):
        proposed = []
    grouped = {}
    for item in proposed:
        if not isinstance(item, dict):
            continue
        key, value, source, quote = (
            str(item.get(k) or "").strip()
            for k in ("field", "value", "source", "quote")
        )
        if (
            not value
            or len(value) > 80
            or not 5 <= len(quote) <= 260
            or name not in quote
            or source not in references
            or re.search(r"1[3-9]\d{9}", quote)
            or not _valid_fact(key, value, quote)
        ):
            continue
        if source == DETAIL:
            if not any(
                quote in doc and name in doc for doc in accepted.get(DETAIL, [])
            ):
                continue
            origin = "企查查登记"
        else:
            if not source.startswith("https://") or not urlsplit(source).hostname:
                continue
            # A search summary alone does not establish the scope of a count.
            if not any(
                source in doc and quote in doc for doc in accepted.get("web_fetch", [])
            ):
                continue
            origin = "公开网页"
        entry = {
            "value": value,
            "label": origin,
            "subject": name,
            "quote": quote,
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        if source != DETAIL:
            entry["url"] = source
        grouped.setdefault(key, {})[value] = entry
    verified = {
        k: next(iter(items.values())) for k, items in grouped.items() if len(items) == 1
    }
    if DETAIL in references and "industry" not in grouped:
        verified.update(registration_fields(name, accepted.get(DETAIL, [])))
    return verified
