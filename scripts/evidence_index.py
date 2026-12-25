"""Generate a private, standalone index without exposing it to the web server."""
from pathlib import Path
import json
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from server.milk_evidence import DATABASE, HOME, evidence

def main():
    records=evidence()
    with sqlite3.connect(DATABASE.as_uri()+"?mode=ro",uri=True) as db:
        db.row_factory=sqlite3.Row
        for p in db.execute("SELECT reg,name,stage,status,company,expires,milk_source,basis FROM current_evidence ORDER BY reg"):
            records[p['reg']].update(dict(p))
        asof=db.execute("SELECT registry_date FROM active JOIN snapshot ON snapshot.id=active.snapshot_id").fetchone()[0]
    data=json.dumps(list(records.values()),ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
    template=(ROOT/'scripts/evidence_index.html').read_text(encoding='utf8')
    (HOME/'乳源证据库.html').write_text(template.replace('__DATE__',asof).replace('__ROWS__',data),encoding='utf8')

if __name__=='__main__':
    main()
