#!/usr/bin/env python3
"""构建配方奶粉 SQLite 库存。
数据源（可重复运行、增量刷新）：
  data/raw/list_all.json          全量2490条列表（基本信息）
  data/raw/details_all.jsonl      已抓取的详情（含营养成分 elments）
  data/raw/official_by_reg.json   表格27行详情
  data/raw/recommend_details.json 推荐候选详情
输出：data/formula.db
"""
import html
import json
import os
import re
import sqlite3
from datetime import date

try:
    from .data_quality import (canonical_hash, classify_milk_source, evidence_names,
                               expired_on, freshness_key, merge_list_and_detail,
                               newest_record)
except ImportError:
    from data_quality import (canonical_hash, classify_milk_source, evidence_names,
                              expired_on, freshness_key, merge_list_and_detail,
                              newest_record)

if __package__:
    from . import milk_evidence
else:
    import milk_evidence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "data", "raw")
DBDIR = os.path.join(ROOT, "data")
DB = DBDIR + "/formula.db"
TODAY = date.fromisoformat(os.environ.get("AS_OF_DATE", date.today().isoformat()))
SRC = "https://ypzsx.gsxt.gov.cn/specialfood/#/food"


def c(s):
    if s is None:
        return ""
    s = html.unescape(str(s))
    for t in ("<sup>", "</sup>", "<sub>", "</sub>", "️"):
        s = s.replace(t, "")
    return " ".join(s.split())


def dt(s):
    return c(s)[:10]


def stage_of(name):
    n = name or ""
    if re.search(r"0\s*[—–~～\-]\s*6\s*月龄", n):
        return 1
    if re.search(r"6\s*[—–~～\-]\s*12\s*月龄", n):
        return 2
    if re.search(r"12\s*[—–~～\-]\s*36\s*月龄", n):
        return 3
    if "1段" in n:
        return 1
    if "2段" in n:
        return 2
    if "3段" in n:
        return 3
    return 0


SCHEMA = """
DROP TABLE IF EXISTS product;
DROP TABLE IF EXISTS nutrient;
DROP TABLE IF EXISTS meta;
DROP TABLE IF EXISTS flag_def;
DROP TABLE IF EXISTS limits;
DROP TABLE IF EXISTS product_version;
DROP TABLE IF EXISTS ingredient_statement;
DROP TABLE IF EXISTS media_asset;
CREATE TABLE product(
  reg TEXT PRIMARY KEY, infoshar_id TEXT, brand TEXT, product_name TEXT,
  food_name TEXT, product_name_en TEXT, company TEXT, company_en TEXT,
  legal_rep TEXT, address TEXT, approve_date TEXT, valid_until TEXT,
  process TEXT, country TEXT, status TEXT, remark TEXT, change_log TEXT,
  stage INTEGER, is_goat INTEGER, in_table INTEGER, is_recommended INTEGER,
  detail_fetched INTEGER, n_nutrients INTEGER DEFAULT 0,
  flags TEXT, is_mainstream INTEGER DEFAULT 0, is_expired INTEGER DEFAULT 0,
  milk_source TEXT DEFAULT 'unknown', milk_source_basis TEXT,
  source_updated_at TEXT, observed_at TEXT, merge_winner TEXT, content_hash TEXT);
CREATE TABLE nutrient(
  reg TEXT, seq INTEGER, name TEXT, unit TEXT, per_100kj TEXT, per_100g TEXT);
CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE flag_def(name TEXT PRIMARY KEY, category TEXT, tier TEXT, evidence TEXT, effect TEXT);
CREATE TABLE limits(
  nutrient TEXT, basis TEXT, min_v REAL, max_v REAL, unit TEXT, source TEXT,
  stage INTEGER DEFAULT 1, kind TEXT DEFAULT 'intl');
CREATE TABLE product_version(
  reg TEXT, version_id TEXT, source_kind TEXT, source_url TEXT,
  source_updated_at TEXT, observed_at TEXT, status TEXT, valid_until TEXT,
  content_hash TEXT, is_current INTEGER DEFAULT 0,
  PRIMARY KEY(reg, version_id));
CREATE TABLE ingredient_statement(
  reg TEXT, version_id TEXT, text TEXT, source_url TEXT, observed_at TEXT,
  rights_basis TEXT, verification_status TEXT,
  PRIMARY KEY(reg, version_id));
CREATE TABLE media_asset(
  reg TEXT, version_id TEXT, asset_url TEXT, media_type TEXT, source_url TEXT,
  observed_at TEXT, rights_basis TEXT, license TEXT, verification_status TEXT,
  PRIMARY KEY(reg, version_id, asset_url));
CREATE INDEX idx_stage ON product(stage, status);
CREATE INDEX idx_brand ON product(brand);
CREATE INDEX idx_nreg ON nutrient(reg);
CREATE INDEX idx_nname ON nutrient(name);
CREATE INDEX idx_version_reg ON product_version(reg, is_current);
"""

# Show only directly listed items, never grade a product or infer clinical effects.
_ALIAS = {
    "乳铁蛋白": r"乳铁蛋白", "OPO": r"opo|1,?3[—－-]二油酸.*棕榈酸甘油三酯",
    "HMO": r"hmo|2[’′']?-?fl|lnnt|.*岩藻糖基乳糖.*|.*乳糖-n-新四糖.*",
    "益生元GOS": r"益生元gos|gos|低聚半乳糖", "益生元FOS": r"益生元fos|fos|低聚果糖",
    "聚葡萄糖": r"聚葡萄糖", "DHA": r"dha|二十二碳六烯酸(?:\s*[(（]dha[)）])?",
    "ARA": r"ara|aa/ara|二十碳四烯酸(?:\s*[(（](?:aa|ara|aa/ara)[)）])?",
    "MFGM乳脂球膜": r"mfgm|乳脂球膜", "核苷酸": r"(?:总)?核苷酸",
    "叶黄素": r"叶黄素", "CPP": r"cpp|酪蛋白磷酸肽", "骨桥蛋白": r"opn|骨桥蛋白",
    "神经节苷脂": r"神经节苷脂", "α-乳白蛋白": r"α[—－-]?乳白蛋白",
    "乳清蛋白": r"乳清蛋白", "磷脂": r"磷脂", "牛磺酸": r"牛磺酸", "胆碱": r"胆碱",
    "肌醇": r"肌醇", "左旋肉碱": r"左旋肉碱|l[—－-]肉碱",
}

def flags_of(els, _det=None):
    names = {c(e.get("xm")).casefold() for e in els if isinstance(e, dict)}
    return [label for label, pattern in _ALIAS.items()
            if any(re.fullmatch(pattern, name) for name in names)]


def load_details(demo=False):
    """返回每个注册号的最新成功详情记录及全部可追溯观察。"""
    observations = []
    p = DIR + "/details_all.jsonl"
    if demo:
        p = os.path.join(ROOT, "tests", "fixtures", "demo_details.jsonl")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                    if r.get("found") and r.get("detail") and r.get("pfzcbh"):
                        observations.append(r)
                except Exception:  # noqa: BLE001
                    pass
    p = DIR + "/official_by_reg.json"
    if not demo and os.path.exists(p):
        for reg, v in json.load(open(p, encoding="utf-8")).items():
            if v.get("detail"):
                observations.append({"pfzcbh": reg, "found": True, "detail": v["detail"],
                                     "source_kind": "official_by_reg"})
    p = DIR + "/recommend_details.json"
    if not demo and os.path.exists(p):
        for reg, det in json.load(open(p, encoding="utf-8")).items():
            if det:
                observations.append({"pfzcbh": reg, "found": True, "detail": det,
                                     "source_kind": "recommend_details"})
    grouped = {}
    for record in observations:
        grouped.setdefault(record["pfzcbh"], []).append(record)
    latest = {reg: newest_record(records) for reg, records in grouped.items()}
    return latest, observations


def main():
    os.makedirs(DBDIR, exist_ok=True)
    list_path = os.path.join(DIR, "list_all.json")
    demo = not os.path.isfile(list_path)
    if demo:
        list_path = os.path.join(ROOT, "tests", "fixtures", "demo_list.json")
    with open(list_path, encoding="utf-8") as handle:
        list_payload = json.load(handle)
    source_url = "" if demo else SRC
    rows = list_payload["rows"]
    details, observations = load_details(demo)

    tab_regs = set()
    tp = DIR + "/table_rows.json"
    if not demo and os.path.exists(tp):
        tab_regs = {r["注册号"] for r in json.load(open(tp, encoding="utf-8"))}
    rec_regs = set()
    rp = DIR + "/recommend_picks.json"
    if not demo and os.path.exists(rp):
        rec_regs = {r["注册号"] for r in json.load(open(rp, encoding="utf-8"))}

    target = DB + ".building"
    conn = sqlite3.connect(target)
    conn.executescript(SCHEMA)

    for r in rows:
        reg = r.get("pfzcbh")
        detail_record = details.get(reg)
        merged, det, merge_winner = merge_list_and_detail(r, detail_record)
        pname = c(merged.get("pfcpmc"))
        fname = c(merged.get("pfspmc"))
        fetched = 1 if det else 0
        els = (det.get("elments") or []) if det else []
        vuntil = dt(merged.get("yxqz"))
        status = c(merged.get("zczzt"))
        expired = int(expired_on(vuntil, status, TODAY))
        milk_source, milk_source_basis = classify_milk_source(pname, fname)
        source_updated_at = c(merged.get("infosharTime"))
        observed_at = c((detail_record or {}).get("fetched_at") or list_payload.get("fetched_at"))
        product_hash = canonical_hash({"metadata": merged, "nutrition": els})
        conn.execute(
            """INSERT OR REPLACE INTO product(reg,infoshar_id,brand,product_name,
               food_name,product_name_en,company,company_en,legal_rep,address,
               approve_date,valid_until,process,country,status,remark,change_log,
               stage,is_goat,in_table,is_recommended,detail_fetched,n_nutrients,
               flags,is_mainstream,is_expired,milk_source,milk_source_basis,
               source_updated_at,observed_at,merge_winner,content_hash)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (reg, det.get("infosharId") or r.get("infosharId"),
             c(merged.get("pftymc")), pname, fname, c(merged.get("pfcpmcYw")),
             c(merged.get("qymcZw")), c(merged.get("qymcYw")), c(merged.get("fddbr")),
             c(merged.get("scdz")), dt(merged.get("pzrq")), vuntil,
              c(merged.get("scgy")), c(merged.get("gsszgdqzw")), status,
             c(merged.get("bz")), c(merged.get("bglsjl")), stage_of(pname + fname),
              1 if milk_source == "goat" else 0,
             1 if reg in tab_regs else 0, 1 if reg in rec_regs else 0,
              fetched, len(els), ",".join(flags_of(els, det)),
              0, expired, milk_source, milk_source_basis, source_updated_at,
              observed_at, merge_winner, product_hash),
        )
        conn.execute("DELETE FROM nutrient WHERE reg=?", (reg,))
        seen_n = set()
        for e in els:
            nm = c(e.get("xm"))
            key = (nm, c(e.get("kjhl")), c(e.get("khl")))
            if key in seen_n:
                continue
            seen_n.add(key)
            conn.execute(
                "INSERT INTO nutrient VALUES(?,?,?,?,?,?)",
                (reg, int(e.get("xh") or 0), nm, c(e.get("dw")),
                 c(e.get("kjhl")), c(e.get("khl"))),
            )
        version_id = product_hash[:16]
        conn.execute(
            "INSERT OR REPLACE INTO product_version VALUES(?,?,?,?,?,?,?,?,?,1)",
            (reg, version_id, merge_winner, source_url, source_updated_at, observed_at,
             status, vuntil, product_hash),
        )
    # 详情事件日志中的历史观察与当前注册号关联；相同内容哈希只保留一版。
    for record in observations:
        detail = record.get("detail") or {}
        reg = c(record.get("pfzcbh") or detail.get("pfzcbh"))
        if not reg:
            continue
        content_hash = canonical_hash(detail)
        conn.execute(
            "INSERT OR IGNORE INTO product_version VALUES(?,?,?,?,?,?,?,?,?,0)",
            (reg, content_hash[:16], record.get("source_kind") or "detail_api",
             record.get("source_url") or source_url,
             c(record.get("source_updated_at") or detail.get("infosharTime")),
             c(record.get("fetched_at")), c(detail.get("zczzt")),
             dt(detail.get("yxqz")), content_hash),
        )
    conn.commit()
    # —— 数据来源元信息（供网页“数据来源说明”展示）——
    meta = {
        "source": "虚构演示数据（非产品资料）" if demo else "国家市场监督管理总局 · 特殊食品信息查询平台",
        "source_url": source_url,
        "data_mode": "demo" if demo else "local",
        "as_of": TODAY.isoformat(),
        "list_fetched_at": c(list_payload.get("fetched_at")) or "未记录采集时间",
        "api_list": "POST /milkRecipeNew/queryHealthFood  （列表，含注册号/企业/工艺/状态/有效期）",
        "api_detail": "GET  /milkRecipeNew/detailsHealthFood?id=  （详情，含营养成分表 elments）",
        "pipeline": "①列表原子更新并记录哈希/采集时间 ②按列表指纹、失败状态和刷新周期抓详情 ③按来源更新时间选择最新记录，旧详情不覆盖新列表 ④写入当前产品及版本溯源表",
        "table_basis": "可选本地工作表的收录标记；公开仓库不包含工作表",
        "recommend_basis": "『候选发现』仅按1段、注册状态有效、未过期且本地工作表未收录；不设品牌白名单，不构成推荐或排名",
        "nutrient_note": "成分标记仅依据官方详情的营养成分表项目名；不从产品名、备注或变更史推断。完整配料表与罐身图片只有在来源、版本和再发布权可核实时才入库",
        "rights_policy": "ingredient_statement/media_asset 默认空库；仅接收可核实注册号与版本、可访问来源、采集时间及明确再发布权利依据的数据",
    }
    conn.executemany("INSERT OR REPLACE INTO meta VALUES(?,?)", list(meta.items()))
    conn.executemany("INSERT INTO flag_def VALUES(?,?,?,?,?)",
                     [(name, "", "列示", "", "") for name in _ALIAS])
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM product").fetchone()[0]
    nf = conn.execute("SELECT COUNT(*) FROM product WHERE detail_fetched=1").fetchone()[0]
    nn = conn.execute("SELECT COUNT(*) FROM nutrient").fetchone()[0]
    s1 = conn.execute("SELECT COUNT(*) FROM product WHERE stage=1").fetchone()[0]
    s1v = conn.execute("SELECT COUNT(*) FROM product WHERE stage=1 AND status='有效'").fetchone()[0]
    conn.close()
    if not demo:
        milk_evidence.rebuild(target)
    os.replace(target, DB)
    print(f"DB -> {DB}\nproduct={n} (detail_fetched={nf}) nutrient_rows={nn}\nstage1={s1} stage1_有效={s1v} as_of={TODAY.isoformat()}")


if __name__ == "__main__":
    main()
