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
    """注册品名不明确时，不将普通乳粉、乳清、乳糖等当作牛乳。"""
    name = " ".join(str(t or "") for t in texts)
    goat = bool(re.search(r"羊[奶乳]", name))
    cow = bool(re.search(r"(?<!牦)(?<!蒙)牛[奶乳]", name))
    if re.search(r"牦牛[乳奶]|骆驼[乳奶]|驼[乳奶]|马[乳奶]", name):
        return "unknown", "其他动物乳源，四类中未单列，需核对标签"
    if cow or goat:
        kind = "mixed" if cow and goat else "cow" if cow else "goat"
        return kind, "注册名称明确标注" + {"cow":"牛乳","goat":"羊乳","mixed":"牛乳和羊乳"}[kind] + "，未核验全部配料"
    return "unknown", "注册名称未指明动物来源，暂无匹配的标签依据"


def resolve_milk_source(reg, name, food, stage, approved, expires, labels):
    kind, basis = classify_milk_source(name, food)
    label = labels.get(reg)
    if not label:
        return kind, basis
    norm = lambda s: re.sub(r"[^a-z0-9一-鿿]", "", str(s).lower())
    if (norm(name) != label["name"] or stage != label["stage"] or
            not approved or not expires or approved != label["approved"] or expires != label["expires"]):
        return kind, basis + "；外部品名、段位或注册日期不一致，未采用该标签"
    evidence = label["basis"]
    if "其他动物" in basis or label["kind"] == "unknown":
        return "unknown", evidence + "；乳源有冲突或超出分类，需复核"
    if kind not in ("unknown", label["kind"]) and label["kind"] != "mixed":
        return "unknown", evidence + "；与注册品名冲突，需复核"
    return label["kind"], evidence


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
