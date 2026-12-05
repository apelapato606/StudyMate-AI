"""Independent specialist service with an A2A-style discovery card and task endpoint."""
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from typing import Any
import json, os, uuid
from datetime import datetime, timezone
from langchain_groq import ChatGroq

app=FastAPI(title="StudyMate A2A Specialist",version="1.0.0")
class TaskRequest(BaseModel):
    task: str
    question: str = ""
    content: str = ""
    passages: list[dict[str,Any]] = Field(default_factory=list)
@app.get("/.well-known/agent.json")
def agent_card(request:Request):
    return {"name":"StudyMate Evidence Specialist","description":"Reviews difficult academic questions for evidence support and conflicting source claims.","supportedInterfaces":[{"url":os.getenv("A2A_RPC_URL",str(request.base_url)),"protocolBinding":"JSONRPC","protocolVersion":"1.0"}],"version":"1.0.0","capabilities":{"streaming":False,"pushNotifications":False},"skills":[{"id":"review_evidence","name":"Evidence review","description":"Checks generated content against supplied PDF passages."}],"defaultInputModes":["application/json"],"defaultOutputModes":["application/json"]}

def _review_payload(data: dict[str,Any]):
    req=TaskRequest(task="review_evidence",question=data.get("question",""),content=data.get("content",""),passages=data.get("passages",[]))
    return review(req)

@app.post("/a2a/tasks")
def review(req:TaskRequest):
    key=os.getenv("GROQ_API_KEY","").strip()
    if not key: raise HTTPException(status_code=503,detail="Specialist requires GROQ_API_KEY")
    if not req.passages: return {"status":"escalated","findings":"No evidence passages were provided.","task_id":"review-evidence"}
    evidence="\n".join(f"[{p.get('source')} p.{p.get('page')}] {p.get('text','')}" for p in req.passages)
    try:
        llm=ChatGroq(api_key=key,model=os.getenv("GROQ_MODEL","llama-3.3-70b-versatile"),temperature=0)
        msg=llm.invoke(f"Review this academic output against provided evidence. Flag unsupported claims/conflicts, never invent citations. Return JSON with status (supported/escalated), findings, unsupported_claims, conflicts.\nQUESTION: {req.question}\nOUTPUT: {req.content}\nEVIDENCE:\n{evidence}")
        return {"status":"completed","findings":str(msg.content),"task_id":"review-evidence"}
    except Exception as exc: raise HTTPException(status_code=502,detail=f"Specialist review failed: {exc}") from exc

@app.post("/")
async def jsonrpc(request:Request):
    body=await request.json(); request_id=body.get("id")
    if body.get("jsonrpc")!="2.0" or body.get("method")!="SendMessage":
        return {"jsonrpc":"2.0","id":request_id,"error":{"code":-32601,"message":"Only the A2A SendMessage method is supported."}}
    params=body.get("params",{}); message=params.get("message",{}); parts=message.get("parts",[])
    try:
        text=next(part["text"] for part in parts if isinstance(part,dict) and "text" in part)
        payload=json.loads(text)
        findings=_review_payload(payload)
    except StopIteration:
        return {"jsonrpc":"2.0","id":request_id,"error":{"code":-32602,"message":"Message requires a text part."}}
    except json.JSONDecodeError:
        return {"jsonrpc":"2.0","id":request_id,"error":{"code":-32602,"message":"Text part must contain a JSON review payload."}}
    task_id=uuid.uuid4().hex; context_id=message.get("contextId",uuid.uuid4().hex)
    findings_text=json.dumps(findings,ensure_ascii=False)
    task={"id":task_id,"contextId":context_id,"status":{"state":"TASK_STATE_COMPLETED","timestamp":datetime.now(timezone.utc).isoformat(),"message":{"messageId":uuid.uuid4().hex,"role":"ROLE_AGENT","parts":[{"text":"Evidence review completed."}]}},"artifacts":[{"artifactId":"review-findings","name":"Evidence review findings","parts":[{"text":findings_text}]}]}
    return {"jsonrpc":"2.0","id":request_id,"result":{"task":task}}
