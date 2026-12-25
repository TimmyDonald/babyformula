"""Update the local registry projection and both offline pages from evidence snapshots."""
import sqlite3
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from server.milk_evidence import HOME,rebuild

if __name__=="__main__":
    catalog = ROOT / "data/formula.db"
    if not catalog.is_file():
        raise SystemExit("请先构建注册库")
    db = sqlite3.connect(catalog.as_uri()+"?mode=ro", uri=True)
    try:
        if db.execute("SELECT v FROM meta WHERE k='data_mode'").fetchone() != ("local",):
            raise SystemExit("演示模式不读取或下载标签，请先导入本地注册资料并重建数据库")
    finally:
        db.close()
    if "--refresh" in sys.argv:
        subprocess.run([sys.executable,str(ROOT/"scripts/refresh_labels.py")],check=True)
    if not (HOME/"labels.jsonl").is_file():
        raise SystemExit("首次使用请加 --refresh 获取标签")
    rebuild(catalog)
    for command in (["server/gen_standalone.py"],["scripts/verify.py","--skip-rebuild"]):
        subprocess.run([sys.executable,*command],cwd=ROOT,check=True)
