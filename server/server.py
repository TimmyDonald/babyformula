#!/usr/bin/env python3
"""配方奶粉库存查询/对比 HTTP 服务。静态页 + JSON API，数据来自 _db/formula.db。"""
import json
import os
import sqlite3
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if __package__:
    from . import milk_evidence
else:
    import milk_evidence

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
DB = os.path.join(ROOT, "data", "formula.db")
WEB = os.path.join(ROOT, "web")
PORT = int(os.environ.get("PORT", "8899"))


def conn():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def norm(s):
    return (s or "").strip()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        fp = os.path.join(WEB, path.lstrip("/"))
        fp = os.path.normpath(fp)
        if os.path.commonpath((WEB, fp)) != WEB or not os.path.isfile(fp):
            self.send_error(404)
            return
        ct = "text/html; charset=utf-8" if fp.endswith(".html") else \
            "text/css" if fp.endswith(".css") else \
            "application/javascript" if fp.endswith(".js") else "image/webp" if fp.endswith(".webp") else "text/plain"
        with open(fp, "rb") as f:
            b = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()

    def do_POST(self):
        self._json({"error": "read-only service"}, 405)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        p = u.path
        try:
            if p == "/api/stats":
                return self.stats()
            if p == "/api/products":
                return self.products(q)
            if p == "/api/brands":
                return self.brands(q)
            if p == "/api/meta":
                return self.meta()
            if p == "/api/flagdefs":
                return self.flagdefs()
            if p == "/api/limits":
                return self.limits(q)
            if p == "/api/recommend":
                return self.recommend(q)
            if p == "/api/product":
                return self.product(q)
            if p == "/api/compare":
                return self.compare(q)
            if p == "/api/versions":
                return self.versions(q)
            if p.startswith("/api/"):
                return self._json({"error": "no route"}, 404)
            return self._static(p)
        except Exception as e:  # noqa: BLE001
            return self._json({"error": str(e)}, 500)

    # ---- API ----
    def stats(self):
        c = conn()
        s = {
            "total": c.execute("SELECT COUNT(*) n FROM product").fetchone()["n"],
            "fetched": c.execute("SELECT COUNT(*) n FROM product WHERE detail_fetched=1").fetchone()["n"],
            "nutrients": c.execute("SELECT COUNT(*) n FROM nutrient").fetchone()["n"],
            "by_stage": {r["stage"]: r["n"] for r in c.execute("SELECT stage, COUNT(*) n FROM product GROUP BY stage")},
            "stage1_valid": c.execute("SELECT COUNT(*) n FROM product WHERE stage=1 AND status='有效'").fetchone()["n"],
            "in_table": c.execute("SELECT COUNT(*) n FROM product WHERE in_table=1").fetchone()["n"],
            "recommended": c.execute("SELECT COUNT(*) n FROM product WHERE is_recommended=1").fetchone()["n"],
            "mainstream": c.execute("SELECT COUNT(*) n FROM product WHERE is_mainstream=1").fetchone()["n"],
            "expired": c.execute("SELECT COUNT(*) n FROM product WHERE is_expired=1").fetchone()["n"],
            "rec_pool": c.execute("SELECT COUNT(*) n FROM product WHERE stage=1 AND status='有效' AND is_expired=0 AND in_table=0").fetchone()["n"],
            "versions": c.execute("SELECT COUNT(*) n FROM product_version").fetchone()["n"],
            "ingredients": c.execute("SELECT COUNT(*) n FROM ingredient_statement WHERE verification_status='verified'").fetchone()["n"],
            "media": c.execute("SELECT COUNT(*) n FROM media_asset WHERE verification_status='verified'").fetchone()["n"],
        }
        c.close()
        self._json(s)

    def products(self, q):
        c = conn()
        def flag(k):
            return q.get(k, [""])[0] == "1"
        where, args = [], []
        if q.get("stage"):
            where.append("stage=?")
            args.append(int(q["stage"][0]))
        if q.get("status"):
            where.append("status=?")
            args.append(q["status"][0])
        if q.get("country"):
            where.append("country=?")
            args.append(q["country"][0])
        if flag("mixed"):
            where.append("milk_source='mixed'")
        if flag("goat"):
            where.append("milk_source='goat'")
        if flag("cow"):
            where.append("milk_source='cow'")
        if flag("unknown_milk"):
            where.append("milk_source='unknown'")
        if flag("in_table"):
            where.append("in_table=1")
        if flag("recommended"):
            where.append("is_recommended=1")
        if flag("mainstream"):
            where.append("is_mainstream=1")
        if flag("not_in_table"):
            where.append("in_table=0")
        if flag("expired"):
            where.append("is_expired=1")
        if flag("valid"):
            where.append("is_expired=0")
        if q.get("flag"):
            for fg in q["flag"][0].split(","):
                fg = fg.strip()
                if fg:
                    where.append("flags LIKE ?")
                    args.append("%" + fg + "%")
        if flag("fetched"):
            where.append("detail_fetched=1")
        if q.get("q"):
            kw = "%" + q["q"][0] + "%"
            where.append("(product_name LIKE ? OR brand LIKE ? OR company LIKE ? OR reg LIKE ?)")
            args += [kw, kw, kw, kw]
        wsql = ("WHERE " + " AND ".join(where)) if where else ""
        page = max(1, int(q.get("page", ["1"])[0]))
        size = min(200, max(1, int(q.get("size", ["50"])[0])))
        total = c.execute(f"SELECT COUNT(*) n FROM product {wsql}", args).fetchone()["n"]
        rows = c.execute(
            f"SELECT reg,brand,product_name,country,company,process,status,valid_until,"
            f"stage,is_goat,in_table,is_recommended,detail_fetched,n_nutrients,"
            f"flags,is_mainstream,is_expired,milk_source,milk_source_basis,source_updated_at,observed_at "
            f"FROM product {wsql} ORDER BY in_table DESC,is_recommended DESC,status='有效' DESC,brand,reg "
            f"LIMIT ? OFFSET ?", args + [size, (page - 1) * size]).fetchall()
        c.close()
        self._json({"total": total, "page": page, "size": size,
                    "pages": (total + size - 1) // size,
                    "rows": [dict(r) for r in rows]})

    def brands(self, q):
        c = conn()
        w = "WHERE stage=?" if q.get("stage") else ""
        a = [int(q["stage"][0])] if q.get("stage") else []
        rs = c.execute(f"SELECT brand, COUNT(*) n FROM product {w} GROUP BY brand ORDER BY n DESC, brand", a).fetchall()
        c.close()
        self._json([dict(r) for r in rs])

    def meta(self):
        c = conn()
        m = {r["k"]: r["v"] for r in c.execute("SELECT k,v FROM meta")}
        c.close()
        self._json(m)

    def flagdefs(self):
        c = conn()
        rs = c.execute("SELECT name,category,tier,evidence,effect FROM flag_def").fetchall()
        c.close()
        self._json([dict(r) for r in rs])

    def limits(self, q):
        # Retained for API compatibility; no automatic compliance verdicts.
        self._json({"reg": q.get("reg", [""])[0], "rows": []})

    def recommend(self, q):
        c = conn()
        where = ["stage=1", "status='有效'", "is_expired=0", "in_table=0"]
        args = []
        if q.get("flag"):
            for fg in q["flag"][0].split(","):
                fg = fg.strip()
                if fg:
                    where.append("flags LIKE ?")
                    args.append("%" + fg + "%")
        if q.get("mixed", [""])[0] == "1":
            where.append("milk_source='mixed'")
        if q.get("unknown_milk", [""])[0] == "1":
            where.append("milk_source='unknown'")
        if q.get("goat", [""])[0] == "1":
            where.append("milk_source='goat'")
        if q.get("cow", [""])[0] == "1":
            where.append("milk_source='cow'")
        wsql = "WHERE " + " AND ".join(where)
        size = min(1000, max(1, int(q.get("size", ["500"])[0])))
        rows = c.execute(
            f"SELECT reg,brand,product_name,country,company,process,valid_until,"
            f"is_goat,milk_source,milk_source_basis,detail_fetched,n_nutrients,flags FROM product {wsql} "
            f"ORDER BY detail_fetched DESC,brand,reg LIMIT ?", args + [size]).fetchall()
        c.close()
        self._json({"rows": [dict(r) for r in rows]})

    def product(self, q):
        c = conn()
        reg = q.get("reg", [""])[0]
        pr = c.execute("SELECT * FROM product WHERE reg=?", (reg,)).fetchone()
        if not pr:
            return self._json({"error": "not found"}, 404)
        ns = c.execute("SELECT seq,name,unit,per_100kj,per_100g FROM nutrient WHERE reg=? ORDER BY seq", (reg,)).fetchall()
        versions = c.execute(
            "SELECT version_id,source_kind,source_url,source_updated_at,observed_at,status,valid_until,is_current "
            "FROM product_version WHERE reg=? ORDER BY is_current DESC,source_updated_at DESC,observed_at DESC", (reg,)
        ).fetchall()
        ingredients = c.execute(
            "SELECT version_id,text,source_url,observed_at,rights_basis,verification_status "
            "FROM ingredient_statement WHERE reg=? AND verification_status='verified'", (reg,)
        ).fetchall()
        media = c.execute(
            "SELECT version_id,asset_url,media_type,source_url,observed_at,rights_basis,license,verification_status "
            "FROM media_asset WHERE reg=? AND verification_status='verified'", (reg,)
        ).fetchall()
        local = c.execute("SELECT v FROM meta WHERE k='data_mode'").fetchone()[0] == "local"
        c.close()
        self._json({"product": dict(pr), "milk_evidence": milk_evidence.evidence(reg).get(reg) if local else None, "nutrients": [dict(n) for n in ns],
                    "versions": [dict(v) for v in versions],
                    "ingredients": [dict(v) for v in ingredients], "media": [dict(v) for v in media]})

    def versions(self, q):
        c = conn()
        reg = q.get("reg", [""])[0]
        rows = c.execute(
            "SELECT version_id,source_kind,source_url,source_updated_at,observed_at,status,valid_until,is_current "
            "FROM product_version WHERE reg=? ORDER BY is_current DESC,source_updated_at DESC,observed_at DESC", (reg,)
        ).fetchall()
        c.close()
        self._json({"reg": reg, "rows": [dict(row) for row in rows]})

    def compare(self, q):
        c = conn()
        regs = [r for r in (q.get("regs", [""])[0]).split(",") if r][:12]
        prods = []
        for reg in regs:
            pr = c.execute("SELECT * FROM product WHERE reg=?", (reg,)).fetchone()
            if pr:
                prods.append(dict(pr))
        # 营养成分按名称对齐
        order = []
        seen = set()
        cells = {}
        for pr in prods:
            ns = c.execute("SELECT seq,name,unit,per_100kj,per_100g FROM nutrient WHERE reg=? ORDER BY seq",
                           (pr["reg"],)).fetchall()
            for n in ns:
                key = norm(n["name"])
                if key not in seen:
                    seen.add(key)
                    order.append(key)
                cells[(pr["reg"], key)] = {"unit": n["unit"], "kj": n["per_100kj"], "g": n["per_100g"]}
        c.close()
        self._json({"products": prods, "nutrient_order": order, "cells": {f"{k[0]}|{k[1]}": v for k, v in cells.items()}})


if __name__ == "__main__":
    print(f"serving on http://127.0.0.1:{PORT}  db={DB}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
