#!/usr/bin/env python3
"""原子更新特殊食品信息查询平台的婴配粉注册列表。"""
from __future__ import annotations

import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from server.data_quality import canonical_hash, iso_now  # noqa: E402

RAW = os.path.join(ROOT, "data", "raw")
BASE = "https://ypzsx.gsxt.gov.cn/specialfood_server"
ENDPOINT = "/milkRecipeNew/queryHealthFood"
HDRS = {"Content-Type": "application/json", "Referer": "https://ypzsx.gsxt.gov.cn/specialfood/",
        "User-Agent": "babyformula/0.5 (+https://github.com/watepq/babyformula)"}
OUT = os.path.join(RAW, "list_all.json")


def post(path: str, data: dict, tries: int = 5) -> dict:
    for attempt in range(1, tries + 1):
        try:
            request = urllib.request.Request(BASE + path, data=json.dumps(data).encode(), headers=HDRS)
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = json.loads(response.read().decode("utf-8", "replace"))
            if not isinstance(payload.get("data", {}).get("list"), list):
                raise ValueError("响应缺少 data.list")
            return payload
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            sys.stderr.write(f"  retry {attempt}/{tries}: {type(exc).__name__}: {exc}\n")
            if attempt < tries:
                time.sleep(min(30, 2 ** attempt) + random.random())
    raise RuntimeError("列表接口多次请求失败；原有快照未改动")


def query(page: int) -> dict:
    return post(ENDPOINT, {"currentPage": page, "pageSize": 100, "pfcpmc": "", "pfzcbh": "", "qymcZw": "", "pfspmc": ""})


def main() -> None:
    os.makedirs(RAW, exist_ok=True)
    first = query(1)
    total = int(first["data"]["count"])
    pages = (total + 99) // 100
    rows = list(first["data"]["list"])
    sys.stderr.write(f"total={total} pages={pages}\n")
    for page in range(2, pages + 1):
        rows.extend(query(page)["data"]["list"])
        sys.stderr.write(f"page {page}/{pages} cum={len(rows)}\n")
        time.sleep(0.8)

    by_key = {}
    for row in rows:
        reg, rid = row.get("pfzcbh") or "", row.get("infosharId") or ""
        if reg and rid:
            by_key[reg + "|" + rid] = row
    unique = sorted(by_key.values(), key=lambda row: (row.get("pfzcbh") or "", row.get("infosharId") or ""))
    if len(unique) < max(1, total * 0.95):
        raise RuntimeError(f"完整性检查失败：期望 {total} 条，仅获得 {len(unique)} 条；原有快照未改动")
    payload = {"schema_version": 2, "source_url": BASE + ENDPOINT, "fetched_at": iso_now(),
               "count": total, "fetched": len(rows), "unique": len(unique),
               "content_sha256": canonical_hash(unique), "rows": unique}
    temp = OUT + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1, sort_keys=True); handle.write("\n")
    os.replace(temp, OUT)
    print(f"saved {len(unique)} rows -> {OUT}")


if __name__ == "__main__":
    main()
