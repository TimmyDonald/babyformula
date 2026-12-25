"""Local-only, versioned evidence. Never export the store to the public project."""
import json
import re
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote

if __package__:
    from .data_quality import canonical_hash, resolve_milk_source
else:
    from data_quality import canonical_hash, resolve_milk_source

HOME = Path(__file__).resolve().parents[1] / "data/private/milk"
DATABASE = HOME / "evidence.sqlite3"
RULE = "milk-2026.12.21-v1"
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS registration(
 id TEXT PRIMARY KEY, reg TEXT NOT NULL, name TEXT NOT NULL, food TEXT, stage INTEGER,
 approved TEXT, expires TEXT, status TEXT, company TEXT, source_url TEXT, source_updated TEXT,
 observed TEXT, content_hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS by_reg ON registration(reg);
CREATE TABLE IF NOT EXISTS label(
 id TEXT PRIMARY KEY, reg TEXT NOT NULL, name TEXT NOT NULL, stage INTEGER,
 approved TEXT, expires TEXT, base TEXT, label_date TEXT, source TEXT NOT NULL,
 source_url TEXT NOT NULL, item_count INTEGER NOT NULL, rights TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS label_reg ON label(reg);
CREATE TABLE IF NOT EXISTS observation(
 label_id TEXT REFERENCES label, observed TEXT, page_hash TEXT NOT NULL,
 PRIMARY KEY(label_id,observed));
CREATE TABLE IF NOT EXISTS ingredient(
 label_id TEXT REFERENCES label, position INTEGER CHECK(position>0), name TEXT NOT NULL,
 category TEXT, species TEXT NOT NULL, PRIMARY KEY(label_id,position));
CREATE INDEX IF NOT EXISTS ingredient_name ON ingredient(name);
CREATE TABLE IF NOT EXISTS snapshot(
 id TEXT PRIMARY KEY, created TEXT NOT NULL, registry_date TEXT, rule TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decision(
 snapshot_id TEXT REFERENCES snapshot, reg TEXT NOT NULL, registration_id TEXT REFERENCES registration,
 label_id TEXT, label_observed TEXT, match_status TEXT NOT NULL, evidence_level TEXT NOT NULL,
 milk_source TEXT NOT NULL CHECK(milk_source IN ('cow','goat','mixed','unknown')), basis TEXT NOT NULL,
 PRIMARY KEY(snapshot_id,reg), FOREIGN KEY(label_id,label_observed) REFERENCES observation(label_id,observed));
CREATE INDEX IF NOT EXISTS decision_reg ON decision(reg);
CREATE TABLE IF NOT EXISTS active(singleton INTEGER PRIMARY KEY CHECK(singleton=1), snapshot_id TEXT REFERENCES snapshot);
CREATE VIEW IF NOT EXISTS current_evidence AS
 SELECT d.*,r.name,r.food,r.stage,r.approved,r.expires,r.status,r.company,r.content_hash,
 r.source_url AS official_url,r.observed AS official_observed,l.name AS label_name,
 l.source_url AS label_url,l.label_date,l.base,l.item_count,l.source,l.rights,o.page_hash
 FROM active a JOIN decision d USING(snapshot_id) JOIN registration r ON r.id=d.registration_id
 LEFT JOIN label l ON l.id=d.label_id LEFT JOIN observation o ON o.label_id=d.label_id AND o.observed=d.label_observed;
CREATE VIEW IF NOT EXISTS review_queue AS SELECT * FROM current_evidence
 WHERE milk_source='unknown' OR match_status!='matched' OR evidence_level='base_only';
CREATE VIEW IF NOT EXISTS current_ingredients AS SELECT e.reg,e.name AS product_name,e.milk_source,
 i.position,i.name,i.category,i.species FROM current_evidence e JOIN ingredient i USING(label_id)
 WHERE e.match_status='matched';
"""


def species(text):
    if re.search("过敏|慎用|不含|未添加|可能|提示|警告|适合|不适用", text):
        return ""
    return "、".join(sorted({m[:-1] for m in re.findall(
        r"(?<!牦)牛[奶乳]|羊[奶乳]|牦牛[奶乳]|骆驼[奶乳]|马[奶乳]", text)}))


def normalized(s):
    return re.sub("[^a-z0-9一-鿿]", "", str(s).lower())


def assess(p, link):
    reg = p["reg"]
    args = (reg,p["product_name"],p["food_name"],p["stage"],p["approve_date"],p["valid_until"])
    fallback, reason = resolve_milk_source(*args, {})
    level = "name_only" if fallback != "unknown" else "insufficient"
    if not link:
        return "no_page",level,fallback,reason
    if not link["items"]:
        return "no_ingredients",level,fallback,reason+"；来源页没有配料表"
    if not all(link.get(k) for k in ("label_date","approved","expires")):
        return "incomplete",level,fallback,reason+"；缺少标签或注册日期"
    if (normalized(link["name"])!=normalized(args[1]) or link["stage"]!=args[3]
            or link["approved"]!=args[4] or link["expires"]!=args[5]
            or not link["approved"]<=link["label_date"]<=link["expires"]):
        return "version_mismatch",level,fallback,reason+"；外部标签版本不匹配，未采用"
    animals = set()
    for item,_ in link["items"]:
        animals.update(filter(None,species(item).split("、")))
    base = link["base"] or ""
    kind = {"牛奶基":"cow","羊奶基":"goat"}.get(base,"unknown")
    desc = "纽奶乐标签转录（"+link["label_date"]+"）· "+base
    if animals:
        desc += "；配料列示"+"、".join(x+"乳" for x in sorted(animals))
        if len(animals)>1:
            kind = "mixed"
        elif not base or base[0] not in animals:
            kind = "unknown"
    else:
        desc += "；仅按标签资料的奶基字段，配料未明示动物种类"
    label = dict(link,name=normalized(link["name"]),kind=kind,basis=desc)
    result,basis = resolve_milk_source(*args,{reg:label})
    if result=="unknown":
        return "conflict","conflict",result,basis
    return "matched","ingredient" if animals else "base_only",result,basis


def archive_label(db, record):
    reg = record["reg"]
    expected = "https://www.nznewmilk.com.cn/formula/registration/"+reg[-10:].lower()+"/"
    if not re.fullmatch("国食注字YP[0-9]{8}",reg) or record["url"]!=expected:
        raise ValueError("标签注册号或链接无效")
    for k in ("approved","expires","label_date"):
        if record.get(k):
            date.fromisoformat(record[k])
    version = canonical_hash({k:v for k,v in record.items() if k not in ("observed","page_hash")})
    if db.execute("INSERT OR IGNORE INTO label VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (version,reg,record["name"],record["stage"],record["approved"],record["expires"],
             record["base"],record["label_date"],"纽奶乐官方网站 · 公开标签转录",record["url"],
             len(record["items"]),"仅本地核对，未核验再发布授权")).rowcount:
        db.executemany("INSERT INTO ingredient VALUES(?,?,?,?,?)",
            [(version,i,name,category,species(name)) for i,(name,category) in enumerate(record["items"],1)])
    db.execute("INSERT OR IGNORE INTO observation VALUES(?,?,?)",(version,record["observed"],record["page_hash"]))
    return version


def rebuild(catalog, home=HOME):
    """Keep historical decisions; update the private DB and the product index together."""
    path = home/"labels.jsonl"
    if not path.exists():
        if (home/"evidence.sqlite3").exists():
            raise FileNotFoundError(path)
        return
    records = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    labels = {r["reg"]:r for r in records}
    if not records or len(records)!=len(labels):
        raise ValueError("空标签快照或重复注册号")
    db = sqlite3.connect(home/"evidence.sqlite3")
    db.row_factory = sqlite3.Row
    try:
        db.executescript(SCHEMA)
        db.execute("ATTACH DATABASE ? AS catalog",(str(catalog),))
        with db:
            ids = {reg:archive_label(db,v) for reg,v in labels.items()}
            products = db.execute("SELECT * FROM catalog.product ORDER BY reg").fetchall()
            if not products:
                raise ValueError("无注册记录")
            asof = db.execute("SELECT v FROM catalog.meta WHERE k='as_of'").fetchone()[0]
            sid = canonical_hash([RULE,asof,[(p["reg"],p["content_hash"],p["observed_at"]) for p in products],
                                  [(k,ids[k],labels[k]["observed"]) for k in sorted(ids)]])
            db.execute("INSERT OR IGNORE INTO snapshot VALUES(?,?,?,?)",
                       (sid,datetime.now(timezone.utc).isoformat(),asof,RULE))
            for p in products:
                reg = p["reg"]
                ref = canonical_hash([reg,p["content_hash"],p["observed_at"],p["infoshar_id"]])
                url = "https://ypzsx.gsxt.gov.cn/specialfood/#/food/list?id="+quote(p["infoshar_id"] or "",safe="")+"&type=yyepf"
                db.execute("INSERT OR IGNORE INTO registration VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (ref,reg,p["product_name"],p["food_name"],p["stage"],p["approve_date"],p["valid_until"],
                     p["status"],p["company"],url,p["source_updated_at"],p["observed_at"],p["content_hash"]))
                record = labels.get(reg)
                status,level,kind,basis = assess(p,record)
                db.execute("INSERT OR IGNORE INTO decision VALUES(?,?,?,?,?,?,?,?,?)",
                        (sid,reg,ref,ids.get(reg),record and record["observed"],status,level,kind,basis))
                db.execute("UPDATE catalog.product SET milk_source=?,milk_source_basis=?,is_goat=? WHERE reg=?",
                           (kind,basis,int(kind=="goat"),reg))
            db.execute("INSERT OR REPLACE INTO active VALUES(1,?)",(sid,))
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("证据链外键异常")
            if db.execute("SELECT count(*) FROM current_evidence").fetchone()[0]!=len(products):
                raise ValueError("证据条数与注册清单不符")
            print("evidence:",len(products),"products,",len(labels),"source pages")
    finally:
        db.close()


def evidence(reg=None, home=HOME):
    path = home/"evidence.sqlite3"
    if not path.exists():
        return {}
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory = sqlite3.Row
    try:
        where,params = (" WHERE reg=?",(reg,)) if reg else ("",())
        fields = "reg,content_hash,match_status,evidence_level,official_url,label_url,label_date,label_observed,item_count,label_id,page_hash"
        result = {r["reg"]:dict(r,items=[]) for r in db.execute("SELECT "+fields+" FROM current_evidence"+where,params)}
        for row in db.execute("SELECT reg,name,species FROM current_ingredients"+where+" ORDER BY reg,position",params):
            result[row["reg"]]["items"].append([row["name"],row["species"]])
        return result
    finally:
        db.close()
