# /// script
# requires-python = ">=3.10"
# dependencies = ["pypinyin==0.55.0"]
# ///
"""按名称、无声调拼音查找品牌候选。只在建库时访问上游。"""
import argparse
import hashlib
import json
import sqlite3
import tempfile
import unicodedata
import urllib.request
from contextlib import closing
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from pypinyin import lazy_pinyin

SKILL = Path(__file__).resolve().parents[1]
DB = SKILL.parents[1] / "data" / "industry.sqlite3"
REV = "7cd57757d0cbd8e74323177b906697cd6a617465"
BASE = f"https://raw.githubusercontent.com/shibing624/companynameparser/{REV}/companynameparser/data/"
SHA256 = {
    "brand.txt": "5d570b4c8503b0810e784929afbd7769923086cdf3eb07d85d836ccaa47a32fd",
    "trade.txt": "4405a63a21ae44cc1972e159685b25c6e32689513f519e8a94389e2fa1b4dc9a",
}
HOME_HINTS = ("家具", "家居", "定制", "橱柜", "木作", "家装", "装修", "装饰", "建材", "门窗", "厨柜", "衣柜", "整装")
GENERIC = set(HOME_HINTS) | {"全屋定制", "定制家居", "整家定制", "整木定制", "全屋整装", "室内设计", "室内装修", "全屋", "设计公司"}


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def sound(name):
    return " ".join(lazy_pinyin(name))


def fetch(file):
    with urllib.request.urlopen(BASE + file, timeout=25) as response:
        raw = response.read()
    if hashlib.sha256(raw).hexdigest() != SHA256[file]:
        raise ValueError(f"{file} 内容与固定版本不符")
    return sorted({word.strip() for word in raw.decode("utf-8-sig").splitlines() if word.strip()})


def build(path=DB):
    brands, trades = fetch("brand.txt"), fetch("trade.txt")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        fresh = Path(tmp) / path.name
        with closing(sqlite3.connect(fresh)) as db, db:
            db.execute("CREATE TABLE names(name TEXT PRIMARY KEY, norm TEXT, syllables TEXT)")
            db.executemany("INSERT INTO names VALUES (?,?,?)",
                           ((w, normalize(w), sound(normalize(w))) for w in brands))
            db.execute("CREATE INDEX by_spelling ON names(norm)")
            db.execute("CREATE INDEX by_sound ON names(syllables)")
            db.execute("CREATE TABLE trades(term TEXT PRIMARY KEY)")
            db.executemany("INSERT INTO trades VALUES (?)", ((t,) for t in trades))
        fresh.replace(path)
    return {"general_terms": len(brands), "industry_terms": len(trades)}


@lru_cache(maxsize=1)
def home():
    rows = (SKILL / "references/home.tsv").read_text(encoding="utf-8").splitlines()
    return {name: (category, url) for name, category, url in
            (row.split("\t") for row in rows if row and not row.startswith("#"))}


def lookup(raw, industry="", limit=5, path=DB):
    """Return possible spellings, never a verified company name."""
    key = normalize(raw or "")
    result = {"company_raw_name": raw, "industry": industry, "candidates": []}
    if not key:
        return result
    if key in GENERIC or key == normalize(industry or ""):
        return {**result, "issue": "只有行业描述，缺少企业名称"}
    is_home = any(h in (industry or "") for h in HOME_HINTS)
    if not path.exists():
        raise FileNotFoundError("请先用 lexicon.py --build 构建本地词库")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        # Keep the original query, and add a shorter query for a trailing sector name.
        keys = [key]
        endings = GENERIC | {t for t, in db.execute("SELECT term FROM trades")}
        suffixes = sorted((t for t in endings if len(t) >= 2 and key.endswith(t)
                           and len(key)-len(t) >= 2), key=len, reverse=True)
        if suffixes:
            keys.append(key[:-len(suffixes[0])])
        ranked = {}
        for term in keys:
            phon = sound(term)
            found = dict(db.execute("SELECT name, syllables FROM names WHERE norm=? OR syllables=?", (term, phon)))
            if is_home:
                found.update((word, sound(normalize(word))) for word in home())
            for word, py in found.items():
                if word in GENERIC:
                    continue
                spelling = normalize(word)
                similar = SequenceMatcher(None, phon, py).ratio()
                if term == spelling:
                    reason, order = "原词", 0
                elif phon == py:
                    reason, order = "同音", 1
                elif len(term) == len(spelling) and similar >= 0.8 and len(term) >= 2:
                    reason, order = "近音", 2
                else:
                    continue
                # Keep exact hits. Prefer in-domain alternatives to unrelated homophones.
                sector = is_home and word in home()
                rank = (0 if key == spelling else 1, not sector, order, term != key, -similar, word)
                if word in ranked and ranked[word][0] <= rank:
                    continue
                item = {"term": word, "match": reason if term == key else "去行业后缀+" + reason}
                if word in home():
                    item["category"], item["source"] = home()[word]
                else:
                    item["source"] = "companynameparser/brand.txt"
                ranked[word] = (rank, item)
        result["candidates"] = [v for _, v in sorted(ranked.values())[:limit]]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("name", nargs="?")
    parser.add_argument("--industry", default="")
    args = parser.parse_args()
    if not args.build and not args.name:
        parser.error("请给出名称或 --build")
    if args.build:
        print(json.dumps(build()))
    if args.name:
        print(json.dumps(lookup(args.name, args.industry), ensure_ascii=False, indent=2))
