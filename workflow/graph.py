from __future__ import annotations
from typing import TypedDict, Any
import os, re, httpx, json, uuid
from langgraph.graph import StateGraph, START, END
from agents.crew import run_study_crew
from rag.store import retrieve, format_context, citation_issues as check_citations

class StudyState(TypedDict, total=False):
    query: str; mode: str; count: int; source: str | None
    passages: list[dict]; context: str; analysis: str; notes: str; quiz: str
    review: str; specialist: dict; revision_count: int; feedback: str
    status: str; events: list[str]; error: str

def _event(s, label): return {"events": s.get("events", []) + [label]}
def _analyze(s):
    rows=retrieve(s["query"], k=10, source=s.get("source"))
    if not rows: return {"passages":[],"context":"","status":"escalated","error":"No source passages were retrieved.",**_event(s,"Document analysis: no evidence retrieved")}
    return {"passages":rows,"context":format_context(rows),**_event(s,f"Document analysis: retrieved {len(rows)} page-aware passages")}
def _content(s):
    notes=run_study_crew(s["context"],"notes", revision_feedback=s.get("feedback", ""))
    return {"notes":notes,**_event(s,"Content Analyst, Quiz Creator and Accuracy Reviewer completed note collaboration")}
def _quiz(s):
    quiz=run_study_crew(s["context"],s["mode"],s.get("count",8),s.get("feedback", ""))
    return {"quiz":quiz,**_event(s,f"Quiz Creator generated {s['mode']} content")}
def _review(s):
    # Reviewer is the third CrewAI agent in each real Crew kickoff; inspect explicit gate result.
    text=(s.get("notes","") + "\n\n" + s.get("quiz",""))
    citation_findings=check_citations(text,s.get("passages",[]))
    explicit_pass=bool(re.search(r"\bstatus\s*[:=]\s*PASS\b", text, flags=re.IGNORECASE))
    explicit_escalation=bool(re.search(r"\bstatus\s*[:=]\s*ESCALATE\b", text, flags=re.IGNORECASE))
    status="pending_approval" if explicit_pass and not explicit_escalation and not citation_findings and s.get("passages") else "escalated"
    review=text
    if citation_findings:
        review += "\n\nCitation validation findings:\n- " + "\n- ".join(citation_findings)
    if not explicit_pass and not explicit_escalation:
        review += "\n\nWorkflow gate: reviewer did not return an explicit PASS status; escalated for human review."
    return {"review":review,"status":status,**_event(s,"Accuracy Reviewer checked answers and exact filename/page citations against retrieved source passages")}
def _route_review(s): return "specialist" if s.get("status")=="escalated" else "approval"
def _specialist(s):
    url=os.getenv("A2A_BASE_URL","http://localhost:8001").rstrip("/")
    try:
        with httpx.Client(timeout=90) as client:
            card=client.get(url+"/.well-known/agent.json"); card.raise_for_status()
            rpc_url=card.json()["supportedInterfaces"][0]["url"]
            rpc_id=uuid.uuid4().hex
            payload={"question":s.get("query",""),"content":s.get("quiz",""),"passages":s.get("passages",[])}
            rpc={"jsonrpc":"2.0","id":rpc_id,"method":"SendMessage","params":{"message":{"messageId":uuid.uuid4().hex,"role":"ROLE_USER","parts":[{"text":json.dumps(payload,ensure_ascii=False)}]}}}
            res=client.post(rpc_url,json=rpc,headers={"A2A-Version":"1.0"}); res.raise_for_status()
            response=res.json()
            if response.get("error"): raise RuntimeError(response["error"].get("message","A2A request failed"))
            artifact=response["result"]["task"]["artifacts"][0]["parts"][0]["text"]
            findings=json.loads(artifact)
        return {"specialist":findings,**_event(s,"Specialist consulted over A2A HTTP")}
    except Exception as exc:
        return {"specialist":{"status":"unavailable","findings":str(exc)},**_event(s,"Specialist consultation failed; escalated for teacher review")}
def _revision(s):
    n=s.get("revision_count",0)+1
    if n>1: return {"status":"escalated","revision_count":n,**_event(s,"Revision limit reached; routed to teacher")}
    return {"revision_count":n,"feedback":str(s.get("specialist",{}).get("findings","Review and correct unsupported material.")),**_event(s,"Revision requested from Quiz Creator")}
def _approval(s): return {"status":"pending_approval",**_event(s,"Waiting for teacher approval")}
def build_graph():
    g=StateGraph(StudyState)
    for name,fn in [("document_analysis",_analyze),("content_generation",_content),("quiz_generation",_quiz),("accuracy_review",_review),("specialist_consultation",_specialist),("revision",_revision),("human_approval",_approval)]: g.add_node(name,fn)
    g.add_edge(START,"document_analysis")
    g.add_conditional_edges("document_analysis",lambda s:"human_approval" if s.get("error") else "content_generation",{"human_approval":"human_approval","content_generation":"content_generation"})
    g.add_edge("content_generation","quiz_generation"); g.add_edge("quiz_generation","accuracy_review")
    g.add_conditional_edges("accuracy_review",_route_review,{"specialist":"specialist_consultation","approval":"human_approval"})
    g.add_edge("specialist_consultation","revision")
    g.add_conditional_edges("revision",lambda s:"quiz_generation" if s.get("revision_count",0)<=1 else "human_approval",{"quiz_generation":"quiz_generation","human_approval":"human_approval"})
    g.add_edge("human_approval",END)
    return g.compile()
