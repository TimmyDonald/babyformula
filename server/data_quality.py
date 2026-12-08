"""数据新鲜度、分类与证据边界的共享规则。仅使用 Python 标准库。"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone
from typing import Any, Iterable, Optional, Tuple


def iso_now() -> str:
    """返回可排序、带时区的 UTC 采集时间。"""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_time(value: Any) -> datetime:
    """宽容解析监管数据和本项目生成的时间；未知时间排在最旧。"""
    text = str(value or "").strip().replace("Z", "+00:00")
    if not text:
        return datetime.min.replace(tzinfo=timezone.utc)
    for candidate in (text, text[:19], text[:10]):
        try:
            parsed = datetime.fromisoformat(candidate)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            continue
    return datetime.min.replace(tzinfo=timezone.utc)


def freshness_key(record: dict[str, Any]) -> tuple[datetime, datetime]:
    detail = record.get("detail") or record
    source_time = (
        record.get("source_updated_at")
        or detail.get("infosharTime")
        or record.get("infosharTime")
    )
    observed = record.get("fetched_at") or record.get("observed_at")
    return parse_time(source_time), parse_time(observed)


def canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


FINGERPRINT_FIELDS = (
    "pfzcbh", "infosharId", "infosharTime", "zczzt", "yxqz", "pzrq",
    "pfcpmc", "pfspmc", "pftymc", "qymcZw", "scgy", "bglsjl",
)


def list_fingerprint(row: dict[str, Any]) -> str:
    return canonical_hash({key: row.get(key) for key in FINGERPRINT_FIELDS})


def newest_record(records: Iterable[dict[str, Any]]) -> Optional[dict[str, Any]]:
    candidates = [record for record in records if record]
    return max(candidates, key=freshness_key) if candidates else None


def merge_list_and_detail(
    list_row: dict[str, Any], detail_record: Optional[dict[str, Any]]
) -> Tuple[dict[str, Any], dict[str, Any], str]:
    """合并同一注册号的数据，旧详情不得覆盖更新的列表状态字段。"""
    if not detail_record or not detail_record.get("detail"):
        return dict(list_row), {}, "list"
    detail = detail_record["detail"]
    list_key = freshness_key(list_row)
    detail_key = freshness_key(detail_record)
    if detail_key[0] > list_key[0]:
        merged = {**list_row, **{k: v for k, v in detail.items() if k != "elments"}}
        winner = "detail"
    else:
        merged = {**detail, **list_row}
        merged.pop("elments", None)
        winner = "list"
    return merged, detail, winner


def classify_milk_source(*texts: Any) -> tuple[str, str]:
    """仅按明确乳源词分类；没有配料/标签证据时不把“非羊”推断成牛。"""
    text = " ".join(str(x or "") for x in texts).lower()
    goat = bool(re.search(r"山羊乳|绵羊乳|羊乳|羊奶", text))
    cow = bool(re.search(r"牛乳|牛奶", text))
    if goat and cow:
        return "mixed", "名称文本同时出现明确牛乳与羊乳词；需以现行罐身配料表复核"
    if goat:
        return "goat", "名称文本出现明确羊乳/羊奶词；未核验配料占比"
    if cow:
        return "cow", "名称文本出现明确牛乳/牛奶词；未核验配料占比"
    return "unknown", "官方接口不含完整配料表，名称文本不足以判定乳源"


def expired_on(valid_until: Any, status: Any, today: date) -> bool:
    text = str(valid_until or "").strip()[:10]
    if not text or str(status or "").strip() != "有效":
        return False
    try:
        return date.fromisoformat(text) < today
    except ValueError:
        return False


def evidence_names(elements: Iterable[dict[str, Any]], rules: Iterable[tuple]) -> list[str]:
    """只依据官方营养成分表项目名标注“列示”，不从产品名/备注推断。"""
    names = " ".join(str(element.get("xm") or "") for element in elements).lower()
    found: list[str] = []
    for name, matcher, *_ in rules:
        try:
            if matcher(names):
                found.append(name)
        except (TypeError, ValueError):
            continue
    return found
