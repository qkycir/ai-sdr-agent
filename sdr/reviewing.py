"""Field-level manual decisions. Preserve machine evidence and re-check dependent fields."""

import copy
from datetime import datetime
from .pipeline import BUSINESS, CLIENTS, LEVELS, FIELDS, FACTS, ROLES, score_intent
from .providers import ProcessingError

EDITABLE = set(FACTS) - {"company_raw_name"} | {
    "company_name",
    "intent_level",
    "intent_reason",
    "call_time",
    "client",
    "business",
}


def clean(key, value):
    if key not in EDITABLE:
        raise ProcessingError("不能修改该字段")
    if key == "business":
        if (
            not isinstance(value, list)
            or not value
            or any(t not in BUSINESS for t in value)
        ):
            raise ProcessingError("请选择业务类型")
        if "待分类" in value and len(value) > 1:
            raise ProcessingError("待分类不能和其他业务并存")
        return list(dict.fromkeys(value))
    if value is not None and (not isinstance(value, str) or len(value) > 600):
        raise ProcessingError("字段过长或格式不正确")
    value = (value or "").strip() or None
    if key == "call_time" and value:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            raise ProcessingError(
                "请填写有效的通话时间，如 2026-06-13 17:55:45"
            ) from None
        return parsed.date().isoformat() if len(value) == 10 else parsed.isoformat()
    for name, allowed in [("client", CLIENTS), ("intent_level", LEVELS)]:
        if key == name and value not in allowed:
            raise ProcessingError("请给出有效的客户类型或意向等级")
    return value


def revise(current, patch, note, *, roles=None, draft=False, batch=False):
    if not isinstance(patch, dict) or not isinstance(note, str) or len(note) > 500:
        raise ProcessingError("请检查订正内容")
    note = note.strip()
    a = copy.deepcopy(current)
    sql = a["sql"]
    issues = a["issues"]
    existing = set(issues)
    ids = {t["id"] for t in a["turns"]}
    a["overrides"] = sorted(set(a.get("overrides", [])).union(patch))
    for k, v in patch.items():
        value = clean(k, v)
        if k in ("business", "client"):
            a[k] = value
        else:
            sql[k] = value
    if roles:
        if any(k not in ids or v not in ROLES for k, v in roles.items()):
            raise ProcessingError("说话人修改无效")
        for t in a["turns"]:
            if t["id"] in roles:
                t["speaker"] = roles[t["id"]]
        customers = {t["id"] for t in a["turns"] if t["speaker"] == "客户"}
        valid = [
            s for s in a["score"]["evidence"] + a["pending"] if s["turn"] in customers
        ]
        a["pending"] = [
            s
            for s in a["score"]["evidence"] + a["pending"]
            if s["turn"] not in customers
        ]
        a["score"] = score_intent(a["turns"], valid)
        a["proof"]["intent_level"] = list(dict.fromkeys(s["turn"] for s in valid))
        if "intent_level" not in patch and "intent_level" not in a["resolved"]:
            for key in ("intent_level", "intent_reason"):
                sql[key] = a["score"][key]
        touched = {k for k, val in a["proof"].items() if set(roles).intersection(val)}
        if (
            touched.intersection({"client", "company_raw_name"})
            and a["client"] == "企业"
            and "company_name" not in patch
        ):
            issues["company_name"] = "说话人已变更，请重新确认抬头"
        if touched.intersection(
            {"phone", "contact_name", "next_action", "client", "intent_level"}
        ):
            issues["conflict"] = "说话人有改动，请核对关联信息"
    changed = any(
        a.get(k) != current.get(k) for k in ("business", "client", "turns", "sql")
    )
    if not note and (changed or issues or draft):
        raise ProcessingError("请填写核对依据或暂存说明")
    if "待分类" not in a["business"]:
        issues.pop("business", None)
    else:
        issues["business"] = "业务类型待确认"
    personal = a["client"] == "个人"
    service = a["business"] == ["售后服务"]
    if "client" in patch and patch["client"] != "待确认":
        issues.pop("client", None)
    if not service and a["client"] == "待确认":
        issues["client"] = "申请主体待确认"
    if "client" in patch and patch["client"] != current["client"]:
        a["unregistered"] = False
    if patch.get("company_name") and (personal or service):
        raise ProcessingError("该客户或业务不适用企业抬头，请先更正分类")
    if service and patch.get("intent_level"):
        raise ProcessingError("纯售后不能设置销售意向，请先更正业务类型")
    if personal or service:
        sql["company_name"] = None
        issues.pop("company_name", None)
        a["confidence"].pop("company_name", None)
    elif (
        not sql["company_name"]
        or len(sql["company_name"]) < 3
        or sql["company_name"] == a["facts"].get("company_raw_name")
        and not any(
            word in sql["company_name"]
            for word in (
                "公司",
                "商行",
                "门市",
                "经营部",
                "工作室",
                "企业",
                "中心",
                "厂",
                "店",
                "事务所",
            )
        )
    ):
        issues["company_name"] = "需要核实登记全称"
        a["confidence"]["company_name"] = (
            0.5 if a["facts"].get("company_raw_name") else 0.0
        )
    elif "company_name" in patch and note and not draft:
        issues.pop("company_name", None)
        a["confidence"]["company_name"] = 1.0
    if service:
        sql.update(intent_level=None, intent_reason=None, next_action="转售后处理")
        a["confidence"] = {}
        for k in ("intent_level", "client"):
            issues.pop(k, None)
    else:
        if (
            "intent_level" in patch
            and sql["intent_level"] != current["sql"]["intent_level"]
        ):
            sql["intent_reason"] = patch.get("intent_reason") or note
            if "next_action" not in patch:
                sql["next_action"] = {
                    "high": "建议优先响应客户需求，确认下一步安排",
                    "medium": "建议围绕需求提供方案",
                    "low": "建议暂缓跟进",
                }[sql["intent_level"]]
        if not sql["intent_level"] or not sql.get("intent_reason"):
            issues["intent_level"] = "需确认意向及依据"
            a["confidence"]["intent_level"] = 0.0
        elif (
            note
            and not draft
            and ("intent_level" in patch or ("role" in existing and not batch) or roles)
        ):
            a["confidence"]["intent_level"] = 1.0
            issues.pop("intent_level", None)
    if not draft and note:
        if not batch:
            # A signed review confirms the reason; no manual speech citation is required.
            issues.pop("role", None)
            issues.pop("conflict", None)
            issues.pop("draft", None)
    if draft:
        issues.update(current["issues"])
        issues["draft"] = "已暂存，待继续审核"
    if a.get("stop"):
        sql["next_action"] = "停止联系"
    if not service:
        for field in ["intent_level"] if personal else ["intent_level", "company_name"]:
            if a["confidence"].get(field, 0) < 0.8:
                issues.setdefault(field, "证据不足，请再次确认")
    sql["confidence_score"] = min(a["confidence"].values(), default=0.0)
    sql["need_human_review"] = bool(issues)
    # An intent-only batch must not clear or block an existing company review.
    blockers = set(issues)
    if batch:
        blockers -= existing - set(patch)
    if not draft and blockers:
        raise ProcessingError("、".join(issues.values()) + "。信息不足可先暂存。")
    if not draft:
        for key in (set(patch) | existing) - set(issues):
            a["resolved"][key] = {"note": note}
    a["status"] = (
        "待人工审核"
        if issues
        else ("人工订正完成" if changed or "draft" in existing else "人工审核通过")
    )
    return a


def exportable(a):
    sql = a["sql"]
    return (
        a["business"] != ["售后服务"]
        and sql["intent_level"] in LEVELS
        and not a["issues"]
        and not sql["need_human_review"]
        and sql["confidence_score"] >= 0.8
        and set(sql) == set(FIELDS)
    )
