#!/usr/bin/env python3
"""增量抓取注册详情；失败会重试，列表变化会触发刷新，并保留观察历史。"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from server.data_quality import freshness_key, iso_now, list_fingerprint  # noqa: E402

BASE = "https://ypzsx.gsxt.gov.cn/specialfood_server"
HDRS = {
    "Referer": "https://ypzsx.gsxt.gov.cn/specialfood/",
    "User-Agent": "babyformula/0.5 (+https://github.com/watepq/babyformula)",
}
DIR = os.path.join(ROOT, "data", "raw")
OUT = os.path.join(DIR, "details_all.jsonl")


def get(url: str, tries: int = 5) -> Tuple[Optional[dict], Optional[str], int]:
    error = None
    for attempt in range(1, tries + 1):
        try:
            request = urllib.request.Request(url, headers=HDRS)
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.loads(response.read().decode("utf-8", "replace")), None, attempt
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            sys.stderr.write(f"  retry {attempt}/{tries}: {error}\n")
            if attempt < tries:
                time.sleep(min(30, 2 ** attempt) + random.random())
    return None, error, tries


def load_latest(path: str) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    if not os.path.exists(path):
        return latest
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                record = json.loads(line)
                rid = record.get("id")
                if rid and (rid not in latest or freshness_key(record)[1] >= freshness_key(latest[rid])[1]):
                    latest[rid] = record
            except (json.JSONDecodeError, TypeError):
                continue
    return latest


def should_refresh(row: dict, prior: Optional[dict], refresh_days: int, force: bool = False) -> bool:
    if force or not prior or not prior.get("found") or not prior.get("detail"):
        return True
    if prior.get("list_fingerprint") != list_fingerprint(row):
        return True
    fetched = freshness_key(prior)[1]
    if fetched.year == 1:  # v0.4 记录没有采集时间，主动补一次元数据
        return True
    return datetime.now(timezone.utc) - fetched >= timedelta(days=refresh_days)


def compact(path: str) -> None:
    """Drop exact duplicates only, preserving all distinct observations."""
    temp = path + ".tmp"
    seen = set()
    with open(path, encoding="utf-8") as source, open(temp, "w", encoding="utf-8", newline="\n") as target:
        for line in source:
            if line.strip() and line not in seen:
                target.write(line.rstrip("\n") + "\n")
                seen.add(line)
    os.replace(temp, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-days", type=int, default=30, help="成功详情超过此天数后刷新，默认 30")
    parser.add_argument("--force", action="store_true", help="刷新全部详情")
    parser.add_argument("--max-items", type=int, default=0, help="本次最多请求多少条；0 表示不限")
    parser.add_argument("--compact", action="store_true", help="完成后去除完全重复的观察记录，不丢弃版本历史")
    args = parser.parse_args()
    if args.refresh_days < 0 or args.max_items < 0:
        parser.error("刷新天数和分批条数应为非负数")

    os.makedirs(DIR, exist_ok=True)
    rows = json.load(open(os.path.join(DIR, "list_all.json"), encoding="utf-8"))["rows"]
    latest = load_latest(OUT)
    pending = [row for row in rows if row.get("infosharId") and should_refresh(
        row, latest.get(row["infosharId"]), args.refresh_days, args.force
    )]
    pending.sort(key=lambda row: freshness_key(latest.get(row["infosharId"]) or {})[1])
    if args.max_items:
        pending = pending[: args.max_items]
    sys.stderr.write(f"total={len(rows)} cached={len(latest)} pending={len(pending)}\n")

    ok = failed = 0
    with open(OUT, "a", encoding="utf-8", newline="\n") as handle:
        for index, row in enumerate(pending, 1):
            rid = row["infosharId"]
            url = BASE + "/milkRecipeNew/detailsHealthFood?" + urllib.parse.urlencode({"id": rid})
            payload, error, attempts = get(url)
            detail = payload.get("data") if isinstance(payload, dict) else None
            if (not isinstance(detail, dict) or not detail
                    or detail.get("pfzcbh") != row.get("pfzcbh")
                    or detail.get("infosharId", rid) != rid):
                detail = None
                error = error or "空详情或详情与注册号、记录 ID 不匹配"
            record = {
                "schema_version": 2, "id": rid, "pfzcbh": row.get("pfzcbh"),
                "found": bool(detail), "detail": detail, "fetched_at": iso_now(),
                "source_updated_at": (detail or {}).get("infosharTime") or row.get("infosharTime"),
                "list_fingerprint": list_fingerprint(row), "attempts": attempts,
                "error": error if not detail else None,
                "source_url": url,
            }
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            ok += int(bool(detail)); failed += int(not detail)
            if index % 25 == 0:
                sys.stderr.write(f"[{index}/{len(pending)}] ok={ok} failed={failed}\n")
            time.sleep(0.25)
    if args.compact and os.path.exists(OUT):
        compact(OUT)
    print(f"details done ok={ok} failed={failed} pending={len(pending)} -> {OUT}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
