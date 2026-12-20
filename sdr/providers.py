"""I/O boundaries. Keep vendor URLs, credentials and raw responses out of logs."""

import io
import json
import os
import re
import shutil
import subprocess
import time
import uuid
import wave
from pathlib import Path
from urllib.parse import urlparse

import requests

DASHSCOPE = "https://dashscope.aliyuncs.com/api/v1"
DEEP = "https://api.deepseek.com/chat/completions"


class ProcessingError(Exception):
    """Message intentionally safe to display to the reviewer."""


def ffmpeg():
    exe = os.getenv("FFMPEG_BIN") or shutil.which("ffmpeg")
    if not exe and Path("/Applications/Meetily.app/Contents/MacOS/ffmpeg").is_file():
        exe = "/Applications/Meetily.app/Contents/MacOS/ffmpeg"
    if not exe:
        raise ProcessingError("请安装 ffmpeg 或配置 FFMPEG_BIN 后重试")
    return exe


def normalize(path):
    """Decode bounded local uploads only, strip metadata and limit telephony input."""
    try:
        audio = subprocess.run(
            [
                ffmpeg(),
                "-nostdin",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-format_whitelist",
                "mp3,wav,mov,mp4,m4a,3gp,3g2,mj2,ogg,flac,matroska,webm,aac",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-vn",
                "-map_metadata",
                "-1",
                "-ac",
                "1",
                "-ar",
                "8000",
                "-t",
                "1801",
                "-f",
                "s16le",
                "pipe:1",
            ],
            env={"PATH": os.environ.get("PATH", "")},
            capture_output=True,
            check=True,
            timeout=70,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        raise ProcessingError("无法解码这段音频，请检查文件或转为 MP3/WAV") from None
    length = len(audio) / 16000
    if length > 1800:
        raise ProcessingError("单通录音请控制在 30 分钟内")
    if length < 1 or not any(audio):
        raise ProcessingError("录音过短或没有有效语音")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        f.writeframes(audio)
    return buf.getvalue(), length


def _aliyun(url):
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith((".aliyuncs.com", ".aliyuncs.com.cn"))
        or parsed.username
    ):
        raise ProcessingError("百炼返回的临时地址无效")
    return url


def _request(method, url, service, **kwargs):
    kwargs.setdefault("timeout", (10, 45))
    try:
        r = requests.request(method, url, allow_redirects=False, **kwargs)
    except requests.RequestException:
        raise ProcessingError(f"{service} 网络连接失败或超时，请重试") from None
    if r.status_code not in (200, 201, 204):
        reason = {
            401: "密钥无效",
            402: "余额不足",
            403: "无调用权限",
            429: "请求过多或额度不足",
        }.get(r.status_code, "请求失败")
        raise ProcessingError(f"{service} {reason}（HTTP {r.status_code}）")
    return r


def transcribe(wav, key):
    if not key:
        raise ProcessingError("请在服务设置中填写百炼 API Key")
    model = "paraformer-8k-v2"

    def api(method, route, headers=None, **kwargs):
        hdr = {"Authorization": "Bearer " + key, **(headers or {})}
        return _request(method, DASHSCOPE + route, "百炼", headers=hdr, **kwargs).json()

    policy = api("GET", "/uploads", params={"action": "getPolicy", "model": model})[
        "data"
    ]
    if policy["x_oss_object_acl"] != "private":
        raise ProcessingError("未获得私有上传策略")
    name = uuid.uuid4().hex + ".wav"
    remote = policy["upload_dir"] + "/" + name
    form = {
        "OSSAccessKeyId": policy["oss_access_key_id"],
        "policy": policy["policy"],
        "Signature": policy["signature"],
        "key": remote,
        "x-oss-object-acl": "private",
        "x-oss-forbid-overwrite": policy["x_oss_forbid_overwrite"],
        "success_action_status": "200",
    }
    _request(
        "POST",
        _aliyun(policy["upload_host"]),
        "百炼临时上传",
        data=form,
        files={"file": (name, wav, "audio/wav")},
    )
    payload = {
        "model": model,
        "input": {"file_urls": ["oss://" + remote]},
        "parameters": {
            "channel_id": [0],
            "diarization_enabled": True,
            "speaker_count": 2,
        },
    }
    task = api(
        "POST",
        "/services/audio/asr/transcription",
        {"X-DashScope-Async": "enable", "X-DashScope-OssResourceResolve": "enable"},
        json=payload,
    )["output"]["task_id"]
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        time.sleep(2)
        status = api("GET", "/tasks/" + task)["output"]
        if status["task_status"] in ("PENDING", "RUNNING"):
            continue
        if status["task_status"] != "SUCCEEDED":
            raise ProcessingError("百炼录音识别失败，请检查音频或服务权限")
        result = status["results"][0]
        if not result.get("transcription_url"):
            raise ProcessingError("百炼未返回有效转写，请检查音频")
        out = _request(
            "GET", _aliyun(result["transcription_url"]), "百炼结果下载"
        ).json()
        turns = []
        for channel in out["transcripts"]:
            for row in channel.get("sentences", []):
                if not row.get("text", "").strip():
                    continue
                turns.append(
                    dict(
                        id=f"T{len(turns) + 1:02}",
                        voice=str(row.get("speaker_id", "?")),
                        speaker="未知",
                        text=row["text"].strip(),
                        start=row["begin_time"] / 1000,
                        end=row["end_time"] / 1000,
                    )
                )
        if not turns:
            raise ProcessingError("未识别到有效语音，请重试或导入转写文本")
        return turns
    raise ProcessingError("百炼任务超时，请稍后重试")


def chat(system, data, key):
    if not key:
        raise ProcessingError("请在服务设置中填写 DeepSeek 官方 API Key")
    body = {
        "model": "deepseek-flash",
        "temperature": 0,
        "thinking": {"type": "disabled"},
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
    }
    reply = _request(
        "POST",
        DEEP,
        "DeepSeek",
        headers={"Authorization": "Bearer " + key},
        timeout=(12, 100),
        json=body,
    ).json()["choices"][0]
    if reply["finish_reason"] != "stop":
        raise ProcessingError("模型未完成结构化输出，请重试")
    return json.loads(reply["message"]["content"])


def redact(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[邮箱]", text)
    text = re.sub(r"(?:[0-9零一二三四五六七八九幺〇][ -]?){7,}", "[联系方式]", text)
    return re.sub(
        r"(?:微信号|微信是|邮箱是|QQ号)[是为：:\s]*[a-zA-Z0-9_-]{5,}",
        "[联系方式]",
        text,
    )
