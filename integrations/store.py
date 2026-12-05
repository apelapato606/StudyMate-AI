import os, sqlite3, json, uuid
from pathlib import Path
from datetime import datetime, timezone
DB=Path(os.getenv("DATA_DIR","data"))/"studymate.db"
def connect():
    DB.parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init_db():
    with connect() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS workflows(id TEXT PRIMARY KEY, created_at TEXT, mode TEXT, query TEXT, source TEXT, notes TEXT, quiz TEXT, review TEXT, specialist TEXT, passages TEXT, events TEXT, status TEXT, delivery TEXT, n8n_resume_url TEXT);''')
        columns={row[1] for row in c.execute("PRAGMA table_info(workflows)")}
        if "n8n_resume_url" not in columns:
            c.execute("ALTER TABLE workflows ADD COLUMN n8n_resume_url TEXT")
def save_run(state):
    rid=uuid.uuid4().hex[:12]
    with connect() as c: c.execute("INSERT INTO workflows (id,created_at,mode,query,source,notes,quiz,review,specialist,passages,events,status,delivery) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(rid,datetime.now(timezone.utc).isoformat(),state.get("mode"),state.get("query"),state.get("source"),state.get("notes",""),state.get("quiz",""),state.get("review",""),json.dumps(state.get("specialist",{})),json.dumps(state.get("passages",[])),json.dumps(state.get("events",[])),state.get("status","pending_approval"),"awaiting_teacher"))
    return rid
def list_runs():
    with connect() as c: return [dict(r) for r in c.execute("SELECT * FROM workflows ORDER BY created_at DESC")]
def get_run(rid):
    with connect() as c:
        r=c.execute("SELECT * FROM workflows WHERE id=?",(rid,)).fetchone()
        return dict(r) if r else None
def set_status(rid,status,delivery=None):
    with connect() as c:
        if delivery is None: c.execute("UPDATE workflows SET status=? WHERE id=?",(status,rid))
        else: c.execute("UPDATE workflows SET status=?,delivery=? WHERE id=?",(status,delivery,rid))
def record_delivery(rid,result): set_status(rid,"approved",json.dumps(result))
def set_resume_url(rid,url):
    with connect() as c: c.execute("UPDATE workflows SET n8n_resume_url=? WHERE id=?",(url,rid))
def set_delivery(rid,delivery):
    with connect() as c: c.execute("UPDATE workflows SET delivery=? WHERE id=?",(delivery,rid))
