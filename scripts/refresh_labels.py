"""Refresh the private evidence cache from public, numbered label transcripts."""
import concurrent.futures as cf
import hashlib
import html
import json
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://www.nznewmilk.com.cn/"
CACHE = ROOT / "data/private/milk"
LOCK = threading.Lock()


def parse_page(text, code):
    cells = dict(re.findall(r"<tr>\s*<td>([^<>]+)</td>\s*<td>([^<>]*)</td>", text))
    reg = "国食注字" + code.upper()
    if cells.get("配方注册号") != reg:
        raise ValueError("registration mismatch")
    section = text.partition('<h2 id="配料表">')[2].split("<h2")[0]
    declared = re.search(r"共\s*(\d+)\s*项", section)
    rows = re.findall(r"<tr>\s*<td>(\d+)</td>\s*<td>([^<>]+)</td>\s*<td>([^<>]*)</td>", section)
    if not declared and "未收录" not in section:
        raise ValueError("unrecognized ingredient section")
    count = int(declared[1]) if declared else 0
    if [int(r[0]) for r in rows] != list(range(1, count+1)):
        raise ValueError(f"incomplete ingredients {len(rows)}/{count}")
    date = re.search(r"标签信息核验日期[：\s]+(\d{4}-\d\d-\d\d)", text)
    return dict(reg=reg, name=html.unescape(cells["产品名称"]), stage=int(cells["段位"][0]),
                approved=cells.get("批准日期"), expires=cells.get("有效期至"),
                base=cells.get("奶基类型"), label_date=date[1] if date else None,
                items=[[html.unescape(n).strip(), html.unescape(c)] for _, n, c in rows])


def fetch(code):
    url = BASE + "formula/registration/" + code + "/"
    for attempt in range(3):
        try:
            with LOCK:
                time.sleep(0.18)
            with urllib.request.urlopen(url, timeout=25) as response:
                raw = response.read()
            record = parse_page(raw.decode("utf8"), code)
            record.update(url=url, observed=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                          page_hash=hashlib.sha256(raw).hexdigest())
            return record
        except Exception as error:
            if attempt == 2:
                return dict(code=code, error=str(error)[:120])
            time.sleep(2**attempt)


def main():
    CACHE.mkdir(exist_ok=True, parents=True)
    with urllib.request.urlopen(BASE+"search-index.json", timeout=30) as r:
        index = json.loads(r.read())
    codes = sorted(set(re.findall("yp[0-9]{8}", json.dumps(index).lower())))
    active = CACHE/"labels.jsonl"
    previous = {json.loads(line)["reg"] for line in active.read_text(encoding="utf8").splitlines()} if active.exists() else set()
    if not codes or (previous and len(codes)<len(previous)*0.9):
        raise RuntimeError("index incomplete")
    part = CACHE/"pending.jsonl"
    done = {}
    if part.exists():
        for line in part.read_text(encoding="utf8").splitlines():
            record = json.loads(line)
            if record["observed"][:10] == datetime.now(timezone.utc).date().isoformat():
                done[record["reg"][-10:].lower()] = record
    queue = iter(code for code in codes if code not in done)
    errors = []
    with part.open("a", encoding="utf8") as out, cf.ThreadPoolExecutor(3) as pool:
        while True:
            batch = [code for _,code in zip(range(30), queue)]
            if not batch:
                break
            for code, record in zip(batch, pool.map(fetch, batch)):
                if "error" in record:
                    errors.append(record)
                else:
                    done[code] = record
                    out.write(json.dumps(record, ensure_ascii=False)+"\n")
            out.flush()
            if len(done)%150<30:
                print(len(done), "/", len(codes), "failed", len(errors), flush=True)
            if len(errors)>12:
                break
    if errors:
        print(errors[:5])
        sys.exit("incomplete; previous snapshot unchanged")
    temp = CACHE/"next.jsonl"
    temp.write_text("".join(json.dumps(done[k], ensure_ascii=False)+"\n" for k in codes), encoding="utf8")
    temp.replace(active)
    part.replace(CACHE/("capture-"+datetime.now().strftime("%Y%m%d-%H%M%S")+".jsonl"))
    print("complete",len(codes))


if __name__ == "__main__":
    main()
