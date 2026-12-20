# /// script
# requires-python = ">=3.10"
# dependencies = ["pypinyin==0.55.0"]
# ///
"""Retrieve company name candidates and run the project-local skill with DSH."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from lexicon import SKILL, lookup
from supplements import verified_supplements

DESKTOP = Path(
    "/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh"
)
QUERY = "get_company_by_query"
DETAIL = "get_company_registration_info"


def local_credentials():
    """The stand-alone CLI only reads explicitly supplied environment variables."""
    return {k: os.getenv(k, "") for k in ("DEEPSEEK_API_KEY", "QCC_API_KEY")}


def prepare(record):
    """Input is a small, pre-redacted company fragment from the extraction stage."""
    raw = record.get("company_raw_name")
    industry = record.get("industry") or ""
    area = record.get("area") or ""
    hint = record.get("company_context") or ""
    for field in (raw or "", industry, area, hint):
        if (
            not isinstance(field, str)
            or len(field) > 300
            or re.search(r"1[3-9][0-9xX* -]{9,}|@", field)
        ):
            raise ValueError("请仅传入简短、已脱敏的企业信息")
    needed = [
        k
        for k in ("industry", "area", "mendian", "shejishi")
        if k
        in record.get("missing_fields", ("industry", "area", "mendian", "shejishi"))
    ]
    return {
        **lookup(raw, industry),
        "area": area,
        "company_context": hint,
        "missing_fields": needed,
    }


def review(data, reason, tools=None):
    return {
        "company_raw_name": data["company_raw_name"],
        "company_name": None,
        "need_human_review": True,
        "reason": reason,
        "tools": tools or [],
    }


def parse_events(data, output):
    calls, tools, accepted, final = {}, [], {}, None
    for line in output.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event["type"] == "tool_call":
            calls[event["callId"]] = event["tool"].split("__")[-1]
        elif event["type"] == "tool_result":
            tool = calls[event["callId"]]
            tools.append({"name": tool, "status": event["status"]})
            if event["status"] == "completed":
                accepted.setdefault(tool, []).append(str(event.get("result", "")))
        elif event["type"] == "final":
            final = event
    if not final or final["reason"]["kind"] != "completed":
        return review(data, "DSH 执行未完成", tools)
    body = final["text"].strip()
    block = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", body, re.I | re.S)
    try:
        result = json.loads(block.group(1) if block else body)
    except json.JSONDecodeError:
        return review(data, "企业核验结果格式错误，请重试", tools)
    proposed = result.get("supplements", [])
    binding = result.get("binding") or {}
    fields = ("company_name", "candidates", "references", "reason", "follow_up")
    result = {k: result[k] for k in fields}
    for k in ("candidates", "references"):
        if not isinstance(result[k], list) or not all(
            isinstance(v, str) and v.strip() for v in result[k]
        ):
            raise ValueError(k)
    if not isinstance(result["reason"], str) or not result["reason"].strip():
        raise ValueError("reason")
    if not all(
        result[k] is None or isinstance(result[k], str)
        for k in ("company_name", "follow_up")
    ):
        raise ValueError("unexpected format")
    web = "\n".join(accepted.get("web_search", []) + accepted.get("web_fetch", []))
    available = (
        web + "\n" + "\n".join(accepted.get(QUERY, []) + accepted.get(DETAIL, []))
    )
    result["candidates"] = [v for v in result["candidates"] if v in available]
    result["references"] = [
        s
        for s in result["references"]
        if (s in (QUERY, DETAIL) and s in accepted)
        or (s.startswith(("https://", "http://")) and s in web)
    ]
    name = result["company_name"]
    # Treat a tool's completion and a claim about the customer as different facts.
    if name is not None:
        context = data["company_context"] or ""
        direct = name == data["company_raw_name"] or name in context
        records = [
            x
            for x in accepted.get(DETAIL, [])
            if name in x and not re.search(r"注销|吊销|未查询到|已撤销|清算中", x)
        ]
        indirect = False
        if not direct and isinstance(binding, dict) and binding.get("unique") is True:
            anchor, url, quote, code = (
                str(binding.get(k) or "")
                for k in ("anchor", "url", "quote", "credit_code")
            )
            indirect = (
                len(anchor) >= 5
                and anchor in context
                and anchor != data.get("area")
                and re.search(r"店|路|街|号|商场|广场|分公司", anchor)
                and anchor in quote
                and name in quote
                and len(quote) <= 400
                and url in result["references"]
                and url.startswith("https://")
                and any(
                    url in doc and quote in doc
                    for tool in ("web_search", "web_fetch")
                    for doc in accepted.get(tool, [])
                )
                and re.fullmatch("[0-9A-Z]{18}", code)
                and any(
                    code in x and re.search("存续|在业|开业|正常", x) for x in records
                )
                and len(set(result["candidates"])) == 1
            )
        supported = (
            name
            and name in result["candidates"]
            and DETAIL in result["references"]
            and re.search(
                r"(公司|企业|事务所|厂|中心|工作室|经营部|商行|合作社|合伙\)|合伙）)$",
                name,
            )
            and records
            and (direct or indirect)
            and not re.search(
                r"不是这家|并非|不属于|不确定|不清楚|可能是|好像|记不清", context
            )
        )
        if supported and indirect:
            result["binding"] = {
                k: binding[k] for k in ("anchor", "url", "quote", "credit_code")
            }
        if not supported:
            result["company_name"] = None
            result["reason"] = (
                "缺少可核对的工商登记结果。"
                if DETAIL not in result["references"]
                else "登记信息与客户归属尚未充分核实。"
            )
            result["follow_up"] = "本次申请试用的企业全称是什么？"
    result["supplements"] = verified_supplements(
        result.get("company_name"), proposed, result["references"], accepted
    )
    return {
        **result,
        "company_raw_name": data["company_raw_name"],
        "need_human_review": result["company_name"] is None,
        "tools": tools,
    }


def identify(record, timeout=120, *, credentials=None, web_search=True):
    """Pass per-session credentials explicitly from the staff UI, including an empty dict."""
    data = prepare(record)
    if not data["company_raw_name"] or data.get("issue"):
        return review(data, data.get("issue", "缺少客户企业线索"))
    keys = {
        k: v.strip()
        for k, v in (credentials or {}).items()
        if isinstance(v, str) and v.strip()
    }
    qcc_key = re.sub(r"(?i)^bearer\s+", "", keys.get("QCC_API_KEY", ""))
    model_key = re.sub(r"(?i)^bearer\s+", "", keys.get("DEEPSEEK_API_KEY", ""))
    if not model_key:
        return review(data, "未配置 DeepSeek 官方 API Key")
    use_qcc = bool(qcc_key)
    cli = os.getenv("DSH_BIN") or shutil.which("dsh") or str(DESKTOP)
    command = [cli, "headless", "--patch", str(SKILL / "assets/web-only.patch.yml")]
    command += ["--patch", str(SKILL / "assets/deepseek.patch.yml")]
    if not web_search:
        command += ["--patch", str(SKILL / "assets/disable-search.patch.yml")]
    if use_qcc:
        command += ["--patch", str(SKILL / "assets/qcc.patch.yml")]
    command += ["--json", "-"]
    task = (SKILL / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[-1]
    task += "\n本次企查查配置" + (
        "已提供，检查工具是否可用" if use_qcc else "未提供，不得声称已完成工商核验"
    )
    if not web_search:
        task += "\n当前未启用关键词搜索。只读取输入或已有证据提供的公开企业网址，不猜测网址。"
    task += "\n输入数据\n" + json.dumps(data, ensure_ascii=False)
    with tempfile.TemporaryDirectory(prefix="sdr-company-") as work:
        env = {k: os.environ[k] for k in ("PATH", "LANG", "TMPDIR") if k in os.environ}
        env["DEEPSEEK_API_KEY"] = model_key
        if use_qcc:
            env["QCC_API_KEY"] = qcc_key
        env.update(HOME=work, DSH_HOME=str(Path(work) / "dsh"))
        try:
            p = subprocess.run(
                command,
                input=task,
                capture_output=True,
                text=True,
                env=env,
                cwd=work,
                timeout=timeout,
                check=True,
            )
            return parse_events(data, p.stdout)
        except (
            OSError,
            subprocess.SubprocessError,
            AttributeError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            return review(
                data, f"企业核验运行或格式错误，待重试（{type(exc).__name__}）"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="实际调用 DSH 及已配置的工具"
    )
    parser.add_argument("--no-web-search", action="store_true", help="关闭原生网页搜索")
    args = parser.parse_args()
    record = json.load(sys.stdin)
    output = (
        identify(
            record, credentials=local_credentials(), web_search=not args.no_web_search
        )
        if args.live
        else prepare(record)
    )
    print(json.dumps(output, ensure_ascii=False, indent=2))
