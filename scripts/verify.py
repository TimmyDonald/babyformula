#!/usr/bin/env python3
"""离线验证：测试、构建、数据库约束与生成网页。"""
from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args: str, env=None) -> None:
    subprocess.run([sys.executable, *args], cwd=ROOT, env=env, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-rebuild", action="store_true")
    args = parser.parse_args()
    run("-m", "unittest", "discover", "-s", "tests", "-v")
    if not args.skip_rebuild:
        run("server/build_db.py", env=os.environ.copy())
        run("server/gen_standalone.py")

    db = sqlite3.connect(ROOT / "data" / "formula.db")
    checks = {
        "产品注册号唯一": "SELECT COUNT(*)>0 AND COUNT(*)=COUNT(DISTINCT reg) FROM product",
        "当前产品都有版本": "SELECT NOT EXISTS(SELECT 1 FROM product p LEFT JOIN product_version v ON p.reg=v.reg AND v.is_current=1 WHERE v.reg IS NULL)",
        "未知乳源不伪装成羊奶": "SELECT NOT EXISTS(SELECT 1 FROM product WHERE milk_source='unknown' AND is_goat=1)",
        "未验证配料不发布": "SELECT NOT EXISTS(SELECT 1 FROM ingredient_statement WHERE verification_status!='verified')",
        "未验证媒体不发布": "SELECT NOT EXISTS(SELECT 1 FROM media_asset WHERE verification_status!='verified')",
    }
    failed = [name for name, sql in checks.items() if not db.execute(sql).fetchone()[0]]
    db.close()
    standalone = ROOT / "web" / "standalone.html"
    if not standalone.exists() or "const DATA=" not in standalone.read_text(encoding="utf-8"):
        failed.append("离线网页存在且包含数据")
    if failed:
        raise SystemExit("验证失败：" + "、".join(failed))
    print("验证通过：" + "、".join(checks) + "、离线网页")


if __name__ == "__main__":
    main()
