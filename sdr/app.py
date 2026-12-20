"""Single-workstation FastAPI application. Bind to loopback, never publish real recordings."""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .pipeline import ROOT, analyze, identify, text_turns, FIELDS, supplement_sql
from .reviewing import revise, exportable
from .providers import normalize, transcribe, ProcessingError

DATA = Path(os.getenv("SDR_DATA", ROOT / ".local" / "workbench")).resolve()
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
WEB = ROOT / "sdr" / "web"
POOL = ThreadPoolExecutor(max_workers=2)
CONFIG = {}
GUARD = threading.Lock()
APP_KEYS = ("DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "QCC_API_KEY")
DEFAULTS = {k: os.getenv(k, "") for k in APP_KEYS}
APP = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
APP.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"]
)
CACHE_VERSION = "2026-12-20.1"
MIME = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".webm": "audio/webm",
}
LIMIT = 45 * 1024 * 1024


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


@contextmanager
def db(write=False):
    conn = sqlite3.connect(DATA / "calls.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


with db() as conn:
    conn.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS calls(
      id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE, title TEXT, created TEXT, media TEXT, content TEXT,
      duration REAL, status TEXT, stage TEXT, version INTEGER DEFAULT 1, cached INTEGER DEFAULT 0,
      original TEXT, current TEXT, archived INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS recording_times(
      fingerprint TEXT PRIMARY KEY, started TEXT NOT NULL, source TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS recording_phones(
      fingerprint TEXT PRIMARY KEY, phone TEXT NOT NULL, source TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS extra_facts(
      call_id TEXT, entity TEXT, field TEXT, evidence TEXT, PRIMARY KEY(call_id,entity,field));
    CREATE TABLE IF NOT EXISTS changes(
      id INTEGER PRIMARY KEY, batch TEXT, call_id TEXT, stamp TEXT, reviewer TEXT, note TEXT,
      before_json TEXT, after_json TEXT, citations TEXT, undone INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS changes_call ON changes(call_id);
    CREATE TABLE IF NOT EXISTS cache(fingerprint TEXT PRIMARY KEY, stamp TEXT, result TEXT, duration REAL);
    UPDATE calls SET status='处理异常',stage='服务重启，请重新处理' WHERE status='处理中';
    """)


@APP.middleware("http")
async def local_only(req: Request, call_next):
    if req.method not in ("GET", "HEAD") and (
        req.headers.get("x-sdr") != "1"
        or req.headers.get("sec-fetch-site", "same-origin")
        not in ("same-origin", "none")
    ):
        return JSONResponse({"error": "请在本地工作台操作"}, 403)
    sid = req.cookies.get("sdr_session")
    if not sid or not re.fullmatch(r"[a-f0-9]{40}", sid):
        sid = secrets.token_hex(20)
    req.state.sid = sid
    res = await call_next(req)
    if req.cookies.get("sdr_session") != sid:
        res.set_cookie("sdr_session", sid, httponly=True, samesite="strict")
    res.headers["Cache-Control"] = "no-store"
    res.headers["Referrer-Policy"] = "no-referrer"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    return res


@APP.exception_handler(ProcessingError)
async def failure(req, exc):
    return JSONResponse({"error": str(exc)}, status_code=400)


def keys(req):
    with GUARD:
        for sid, (expiry, _) in list(CONFIG.items()):
            if expiry < time.time():
                CONFIG.pop(sid)
        return {**DEFAULTS, **CONFIG.get(req.state.sid, (0, {}))[1]}


@APP.get("/api/settings")
def settings(req: Request):
    current = keys(req)
    return {
        k: ("会话已设置" if current[k] != DEFAULTS[k] else "本机就绪")
        if current[k]
        else "未配置"
        for k in APP_KEYS
    }


@APP.post("/api/settings")
def set_keys(req: Request, body: dict):
    with GUARD:
        k = CONFIG.get(req.state.sid, (0, {}))[1].copy()
        for name in APP_KEYS:
            if name in body:
                v = body[name]
                if v is None:
                    k.pop(name, None)
                elif (
                    isinstance(v, str)
                    and len(v) < 512
                    and "\n" not in v
                    and "\r" not in v
                ):
                    k[name] = re.sub("^Bearer +", "", v.strip(), flags=re.I)
                else:
                    raise ProcessingError("请检查凭据格式")
        CONFIG[req.state.sid] = (time.time() + 8 * 3600, k)
    return settings(req)


def get_row(c, i):
    row = c.execute("SELECT * FROM calls WHERE id=?", (i,)).fetchone()
    if row is None:
        raise ProcessingError("通话记录不存在")
    return row


def recorded_at(filename):
    """Only parse a valid timestamp from the known recorder filename convention."""
    m = re.match(r"^\[\d+\]\d+-(\d{14})-", filename)
    if not m:
        return None
    try:
        return datetime.strptime(m[1], "%Y%m%d%H%M%S").isoformat()
    except ValueError:
        return None


def register_recording(c, fingerprint, filename):
    started = recorded_at(filename)
    if not started:
        return
    c.execute(
        "INSERT OR IGNORE INTO recording_times VALUES(?,?,?)",
        (fingerprint, started, "原录音文件名"),
    )
    m = re.match(r"^\[\d+\]\d+-\d{14}-(1[3-9]\d{9})-\d{4}-", filename)
    if m:
        c.execute(
            "INSERT OR IGNORE INTO recording_phones VALUES(?,?,?)",
            (fingerprint, m[1], "原录音文件名"),
        )


def effective_result(c, row):
    """Apply independent source data to a copy. Keep AI and audit snapshots unchanged."""
    a = json.loads(row["current"] or "null")
    if not a:
        return a
    if a["sql"].get("company_name") and a.get("client") == "企业":
        for fact in c.execute(
            "SELECT field,evidence FROM extra_facts WHERE call_id=? AND entity=?",
            (row["id"], a["sql"]["company_name"]),
        ):
            a["company"].setdefault("supplements", {}).setdefault(
                fact["field"], json.loads(fact["evidence"])
            )
    supplement_sql(a)
    if not row["media"]:
        return a
    for field, query in [
        ("phone", "SELECT phone,source FROM recording_phones WHERE fingerprint=?"),
        ("call_time", "SELECT started,source FROM recording_times WHERE fingerprint=?"),
    ]:
        if (
            a["sql"].get(field)
            or field in a.get("resolved", {})
            or field in a.get("overrides", [])
        ):
            continue
        if field == "phone" and any("号码" in item for item in a.get("conflicts", [])):
            continue
        record = c.execute(query, (row["fingerprint"],)).fetchone()
        if record:
            a["sql"][field] = record[0]
            a["field_sources"][field] = {
                "origin": "recording",
                "label": "录音文件名",
                "quote": "本次通话对应号码，客户另行指定联系号码时以客户要求为准。"
                if field == "phone"
                else "原始录音起始时间，保留文件名中的时间精度。",
            }
    return a


def brief(row, effective):
    a = effective or {}
    sql = a.get("sql", {})
    first = json.loads(row["original"] or "{}")
    return {
        **{
            k: row[k]
            for k in (
                "id",
                "title",
                "created",
                "duration",
                "status",
                "stage",
                "version",
                "cached",
                "archived",
            )
        },
        "audio": bool(row["media"]),
        "business": a.get("business", []),
        "client": a.get("client"),
        "label": ("未注册工作室" if a.get("unregistered") else "个人客户")
        if a.get("client") == "个人"
        else sql.get("company_name") or a.get("facts", {}).get("company_raw_name"),
        "verified": bool(sql.get("company_name")),
        "contact": sql.get("contact_name"),
        "phone": sql.get("phone"),
        "call_time": sql.get("call_time"),
        "source_keys": {k: v["origin"] for k, v in a.get("field_sources", {}).items()},
        "intent": sql.get("intent_level"),
        "issues": a.get("issues", {}),
        "summary": sql.get("demand_summary"),
        "exportable": bool(a and exportable(a)),
        "first": first.get("status")
        if first and first["business"] != ["售后服务"]
        else None,
    }


def work(i, credentials, refresh):
    def progress(label):
        with db(True) as c:
            c.execute("UPDATE calls SET stage=? WHERE id=?", (label, i))

    try:
        with db() as c:
            row = get_row(c, i)
            cached = c.execute(
                "SELECT * FROM cache WHERE fingerprint=?", (row["fingerprint"],)
            ).fetchone()
        reused = bool(cached and not refresh)
        if reused:
            a = json.loads(cached["result"])
            length = cached["duration"]
        else:
            length = None
            if row["media"]:
                progress("正在检查音频")
                wav, length = normalize(DATA / row["media"])
                progress("百炼正在转写与分离说话人")
                turns = transcribe(wav, credentials["DASHSCOPE_API_KEY"])
            else:
                turns = text_turns(row["content"])
            a = analyze(turns, credentials, progress)
            a["analyzed_at"] = now()
        encoded = dump(a)
        with db(True) as c:
            c.execute(
                """UPDATE calls SET stage='',status=?,duration=?,original=COALESCE(original,?),
              current=?,cached=?,version=version+1 WHERE id=?""",
                (a["status"], length, encoded, encoded, int(reused), i),
            )
            if not reused and not re.search(
                r"不可用|失败|未完成|超时|异常|未配置|错误|未授权",
                a["company"].get("reason", ""),
            ):
                c.execute(
                    "INSERT OR REPLACE INTO cache VALUES(?,?,?,?)",
                    (row["fingerprint"], now(), encoded, length),
                )
    except Exception as exc:
        msg = (
            str(exc)
            if isinstance(exc, ProcessingError)
            else "处理失败，请重试或检查服务配置（" + type(exc).__name__ + "）"
        )
        with db(True) as c:
            c.execute(
                "UPDATE calls SET status='处理异常',stage=?,version=version+1 WHERE id=?",
                (msg, i),
            )


@APP.post("/api/calls")
async def submit(
    req: Request,
    file: UploadFile | None = File(None),
    text: str = Form(""),
    title: str = Form(""),
    refresh: bool = Form(False),
):
    if bool(file) == bool(text.strip()):
        raise ProcessingError("请提供一份音频或一段通话文本")
    i = uuid.uuid4().hex[:16]
    if file:
        filename = Path(file.filename or "").name
        ext = Path(filename).suffix.lower()
        if ext not in MIME:
            raise ProcessingError("暂不支持此格式，请上传 MP3、WAV、M4A 等音频")
        content = await file.read(LIMIT + 1)
        if not content or len(content) > LIMIT:
            raise ProcessingError("音频文件为空或超过 45 MB")
        title = title or Path(filename).stem
        media = i + ext
    else:
        if len(text) > 50000:
            raise ProcessingError("请将单通文本控制在 5 万字以内")
        title = title or "文本通话 " + datetime.now().strftime("%H:%M")
        content = text.strip().encode()
        media = None
    fingerprint = hashlib.sha256(
        (CACHE_VERSION + ("audio" if media else "text")).encode() + content
    ).hexdigest()
    with db(True) as c:
        if media:
            register_recording(c, fingerprint, filename)
        exists = c.execute(
            "SELECT * FROM calls WHERE fingerprint=?", (fingerprint,)
        ).fetchone()
        if exists:
            i = exists["id"]
            c.execute("UPDATE calls SET archived=0 WHERE id=?", (i,))
            if exists["status"] == "处理中" or (
                not refresh and exists["status"] != "处理异常"
            ):
                return {"id": i, "duplicate": True}
            if c.execute(
                "SELECT 1 FROM changes WHERE call_id=? AND undone=0", (i,)
            ).fetchone():
                raise ProcessingError(
                    "该记录已有人工作业，保留现有订正，可直接打开查看"
                )
            c.execute(
                "UPDATE calls SET status='处理中',stage='排队中',cached=0,version=version+1 WHERE id=?",
                (i,),
            )
        else:
            if media:
                (DATA / media).write_bytes(content)
            c.execute(
                """INSERT INTO calls(id,fingerprint,title,created,media,content,status,stage)
                      VALUES(?,?,?,?,?,?,'处理中','排队中')""",
                (
                    i,
                    fingerprint,
                    title.strip()[:90],
                    now(),
                    media,
                    text if not media else None,
                ),
            )
    POOL.submit(work, i, keys(req), refresh)
    return {"id": i, "duplicate": False}


@APP.get("/api/calls")
def listing(archived: bool = False):
    with db() as c:
        return [
            brief(row, effective_result(c, row))
            for row in c.execute(
                "SELECT * FROM calls WHERE archived=? ORDER BY rowid DESC",
                (int(archived),),
            )
        ]


@APP.get("/api/calls/{i}")
def detail(i: str):
    with db() as c:
        r = get_row(c, i)
        history = []
        for event in c.execute(
            "SELECT * FROM changes WHERE call_id=? ORDER BY id DESC", (i,)
        ):
            b, x = (json.loads(event[k]) for k in ("before_json", "after_json"))
            old = {**b["sql"], "client": b["client"], "business": b["business"]}
            new = {**x["sql"], "client": x["client"], "business": x["business"]}
            delta = {k: [old[k], v] for k, v in new.items() if old[k] != v}
            for before, after in zip(b["turns"], x["turns"]):
                if before["speaker"] != after["speaker"]:
                    delta[before["id"]] = [before["speaker"], after["speaker"]]
            history.append(
                {
                    **{
                        k: event[k]
                        for k in ("stamp", "reviewer", "note", "batch", "undone")
                    },
                    "delta": delta,
                    "citations": json.loads(event["citations"]),
                }
            )
        original = json.loads(r["original"] or "{}")
        effective = effective_result(c, r)
        return {
            **brief(r, effective),
            "analysis": effective,
            "history": history,
            "original": original.get("sql"),
            "initial_issues": original.get("issues"),
        }


@APP.post("/api/calls/{i}/supplement")
def supplement(i: str, body: dict, req: Request):
    """Look up a saved entity after review without resending the audio or changing the review."""
    with db() as c:
        row = get_row(c, i)
        if (
            row["archived"]
            or row["version"] != body.get("version")
            or row["status"] not in ("AI 自动通过", "人工订正完成", "人工审核通过")
        ):
            raise ProcessingError("请先核实并保存企业抬头")
        a = effective_result(c, row)
    name = a["sql"].get("company_name")
    if not name or a["client"] != "企业" or not exportable(a):
        raise ProcessingError("缺少已确认的企业全称")
    missing = [
        k
        for k in ("mendian", "industry", "area", "shejishi")
        if not a["sql"].get(k) and k not in a.get("overrides", [])
    ]
    if not missing:
        return {"fields": [], "message": "没有需要补查的企业字段"}
    try:
        checked = identify.identify(
            {
                "company_raw_name": name,
                "company_context": "已核实的登记名称为" + name,
                "missing_fields": missing,
            },
            credentials=keys(req),
        )
    except (ValueError, KeyError, TypeError, RuntimeError, IndexError, OSError):
        raise ProcessingError("查询服务暂不可用，请检查企业库配置") from None
    if checked.get("company_name") != name:
        raise ProcessingError("未核实到相同的登记主体，已保留原值")
    updates = {
        k: v
        for k, v in checked.get("supplements", {}).items()
        if k in missing and v.get("subject") == name
    }
    if not updates:
        return {"fields": [], "message": "没有查到可核实的新值，已保留原记录"}
    with db(True) as c:
        if get_row(c, i)["version"] != row["version"]:
            raise ProcessingError("查询期间记录发生变化，请刷新后再试")
        for field, item in updates.items():
            c.execute(
                "INSERT OR REPLACE INTO extra_facts VALUES (?,?,?,?)",
                (i, name, field, dump(item)),
            )
        c.execute("UPDATE calls SET version=version+1 WHERE id=?", (i,))
    return {"fields": list(updates), "message": f"已补全 {len(updates)} 项企业信息"}


@APP.get("/api/calls/{i}/audio")
def audio(i: str):
    with db() as c:
        media = get_row(c, i)["media"]
    if not media or not (DATA / media).is_file():
        raise ProcessingError("没有原始录音")
    return FileResponse(DATA / media, media_type=MIME[Path(media).suffix])


@APP.post("/api/calls/{i}/retry")
def retry(i: str, req: Request):
    with db(True) as c:
        row = get_row(c, i)
        if (
            row["status"] == "处理中"
            or c.execute(
                "SELECT 1 FROM changes WHERE call_id=? AND undone=0", (i,)
            ).fetchone()
        ):
            raise ProcessingError("通话正在处理或已有人工记录，无法覆盖")
        c.execute(
            "UPDATE calls SET status='处理中',stage='重新分析',version=version+1 WHERE id=?",
            (i,),
        )
    POOL.submit(work, i, keys(req), True)
    return {"id": i}


@APP.post("/api/review")
def review(body: dict):
    items = body.get("items")
    if (
        not isinstance(items, list)
        or not 1 <= len(items) <= 100
        or not all(
            isinstance(it, dict) and isinstance(it.get("id"), str) for it in items
        )
        or len({it.get("id") for it in items}) != len(items)
    ):
        raise ProcessingError("请选择 1 到 100 条不同记录")
    batch = uuid.uuid4().hex[:16]
    preview = []
    reviewer = str(body.get("reviewer") or "本机审核员")[:40]
    with db(True) as c:
        for it in items:
            row = get_row(c, it["id"])
            if (
                row["version"] != it.get("version")
                or row["archived"]
                or row["status"] in ("处理中", "处理异常")
            ):
                raise ProcessingError("列表已变化或记录尚未分析完成，请刷新后再试")
            patch = it.get("patch", {})
            note = it.get("note", "")
            if not isinstance(patch, dict) or not isinstance(it.get("roles", {}), dict):
                raise ProcessingError("订正内容格式有误")
            if (
                len(items) > 1
                and patch.get("company_name")
                and not body.get("same_company")
            ):
                raise ProcessingError("请先确认勾选记录属于同一经营主体")
            before = json.loads(row["current"])
            updated = revise(
                before,
                patch,
                note,
                roles=it.get("roles"),
                draft=bool(body.get("draft")),
                batch=len(items) > 1,
            )
            preview.append(
                {"id": row["id"], "status": updated["status"], "sql": updated["sql"]}
            )
            if not body.get("preview"):
                encoded = dump(updated)
                c.execute(
                    """INSERT INTO changes(batch,call_id,stamp,reviewer,note,before_json,after_json,citations)
                          VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        batch,
                        row["id"],
                        now(),
                        reviewer,
                        note,
                        row["current"],
                        encoded,
                        "[]",
                    ),
                )
                c.execute(
                    "UPDATE calls SET current=?,status=?,version=version+1 WHERE id=?",
                    (encoded, updated["status"], row["id"]),
                )
    return {"batch": batch, "preview": preview}


@APP.post("/api/undo")
def undo(body: dict):
    with db(True) as c:
        items = c.execute(
            "SELECT * FROM changes WHERE batch=? AND undone=0", (body.get("batch"),)
        ).fetchall()
        if not items:
            raise ProcessingError("这次操作已撤销或不存在")
        for event in items:
            row = get_row(c, event["call_id"])
            if (
                row["status"] == "处理中"
                or row["current"] != event["after_json"]
                or c.execute(
                    "SELECT 1 FROM changes WHERE call_id=? AND id>? AND undone=0",
                    (row["id"], event["id"]),
                ).fetchone()
            ):
                raise ProcessingError("已有后续操作，请先撤销较新的修改")
            old = json.loads(event["before_json"])
            c.execute(
                "UPDATE calls SET current=?,status=?,version=version+1 WHERE id=?",
                (event["before_json"], old["status"], row["id"]),
            )
        c.execute("UPDATE changes SET undone=1 WHERE batch=?", (body["batch"],))
    return {"count": len(items)}


@APP.post("/api/archive")
def archive(body: dict):
    with db(True) as c:
        for i in body.get("ids", []):
            row = get_row(c, i)
            if row["status"] == "处理中":
                raise ProcessingError("请等待处理完成")
            c.execute(
                "UPDATE calls SET archived=?,version=version+1 WHERE id=?",
                (int(bool(body.get("archive"))), i),
            )
    return {"ok": True}


@APP.post("/api/export")
def export(body: dict):
    output = []
    with db() as c:
        for i in dict.fromkeys(body.get("ids", [])):
            row = get_row(c, i)
            if row["status"] in ("处理中", "处理异常") or row["archived"]:
                continue
            a = effective_result(c, row)
            if exportable(a):
                output.append({k: a["sql"][k] for k in FIELDS})
    return output


@APP.get("/")
def home():
    return FileResponse(WEB / "index.html")


APP.mount("/assets", StaticFiles(directory=WEB), name="static")
