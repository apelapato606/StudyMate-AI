"""Stage drafts in n8n's webhook-waiting node; teacher decisions resume execution."""
import os
from urllib.parse import urlparse
import httpx
from integrations.store import get_run, set_delivery, set_resume_url, set_status


def stage_draft(run: dict):
    url=os.getenv("N8N_WEBHOOK_URL","").strip()
    if not url: return {"queued":False,"message":"N8N_WEBHOOK_URL is not configured."}
    payload={"run_id":run["id"],"approved":False,"mode":run["mode"],"query":run["query"],"notes":run["notes"],"quiz":run["quiz"],"test_email_to":os.getenv("TEST_EMAIL_TO","")}
    try:
        response=httpx.post(url,json=payload,timeout=20); response.raise_for_status()
        set_delivery(run["id"],"n8n_staging")
        # onReceived returns before n8n reaches its Wait node; wait briefly for the private callback.
        import time
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            current=get_run(run["id"])
            if current and current.get("n8n_resume_url"):
                return {"queued":True,"message":"Draft staged in n8n. The execution is waiting for teacher approval.","response":response.text[:300]}
            time.sleep(0.25)
        return {"queued":True,"message":"Draft accepted by n8n; its approval wait is still starting. Refresh before deciding." ,"response":response.text[:300]}
    except Exception as exc:
        set_delivery(run["id"],f"n8n_stage_failed: {exc}")
        return {"queued":False,"message":f"Could not stage draft in n8n: {exc}"}


def register_wait(run_id: str, resume_url: str):
    base=os.getenv("N8N_RESUME_BASE_URL","http://n8n:5678").rstrip("/")
    parsed=urlparse(resume_url)
    expected=urlparse(base)
    if parsed.scheme not in ("http","https") or parsed.netloc != expected.netloc or not parsed.path.startswith("/webhook-waiting/"):
        raise ValueError("n8n returned an unexpected wait-resume URL")
    set_resume_url(run_id,resume_url)
    set_status(run_id,"pending_approval","n8n_waiting_for_teacher")


def resolve_pending(run: dict, approved: bool, reason: str = ""):
    resume_url=run.get("n8n_resume_url")
    if not resume_url: return {"queued":False,"message":"The n8n execution has not registered its approval wait yet. Refresh shortly and try again."}
    try:
        response=httpx.post(resume_url,json={"approved":approved,"run_id":run["id"],"reason":reason},timeout=20)
        response.raise_for_status()
        status="approved" if approved else "rejected"
        set_status(run["id"],status,"approval_resumed_in_n8n")
        return {"queued":True,"message":"Approval decision sent to the waiting n8n execution."}
    except Exception as exc:
        return {"queued":False,"message":f"Could not resume the n8n approval wait: {exc}"}
