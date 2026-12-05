"""Private callbacks used by the n8n waiting and delivery workflow."""
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel
from integrations.store import get_run, init_db, set_resume_url, set_status
from integrations.n8n import register_wait
import os

app=FastAPI(title="StudyMate internal automation callbacks",docs_url=None,redoc_url=None)
class WaitRegistration(BaseModel): run_id:str; resume_url:str
class DeliveryResult(BaseModel): run_id:str; result:str; details:str=""
def check_token(token):
    expected=os.getenv("N8N_CALLBACK_TOKEN","")
    if not expected or token != expected: raise HTTPException(status_code=401,detail="Unauthorized")
@app.post("/internal/n8n/register")
def register(req:WaitRegistration,x_internal_token:str|None=Header(default=None)):
    check_token(x_internal_token)
    init_db()
    if not get_run(req.run_id): raise HTTPException(status_code=404,detail="Unknown workflow run")
    try: register_wait(req.run_id,req.resume_url)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    return {"registered":True,"run_id":req.run_id}
@app.post("/internal/n8n/delivery")
def delivery(req:DeliveryResult,x_internal_token:str|None=Header(default=None)):
    check_token(x_internal_token)
    init_db()
    if not get_run(req.run_id): raise HTTPException(status_code=404,detail="Unknown workflow run")
    status="approved" if req.result=="accepted_by_smtp" else "rejected" if req.result in ("rejected_or_expired","rejected") else "approved"
    set_status(req.run_id,status,f"smtp_{req.result}: {req.details}"[:1000])
    return {"recorded":True,"run_id":req.run_id}
