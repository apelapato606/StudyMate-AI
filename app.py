from __future__ import annotations
import json, os
from pathlib import Path
import streamlit as st
from dotenv import load_dotenv
from rag.store import add_pdf, list_documents, remove_document, retrieve, citation_issues
from workflow.graph import build_graph
from integrations.store import init_db, save_run, list_runs, get_run, set_status
from integrations.n8n import stage_draft, resolve_pending

load_dotenv(); init_db()
st.set_page_config(page_title="StudyMate AI",page_icon="📚",layout="wide",initial_sidebar_state="expanded")
st.markdown("""<style>
:root{--bg:#0b1020;--panel:#121a2b;--edge:#25324a;--muted:#91a0b8;--accent:#7c8cff;--green:#4adea6}
.stApp{background:radial-gradient(ellipse at 70% -10%,#1a2850 0,transparent 42%),#0b1020;color:#eef2ff}
section[data-testid=stSidebar]{background:#0e1525;border-right:1px solid var(--edge)}
.block-container{padding-top:2rem;max-width:1400px}
[data-testid=stMetric]{background:linear-gradient(145deg,#151f34,#101828);border:1px solid var(--edge);padding:18px;border-radius:16px}
.stButton button[kind=primary]{background:#5968ee;border:0;border-radius:9px;font-weight:700}
.stButton button{border-radius:9px}
[data-testid=stExpander]{border:1px solid var(--edge);border-radius:12px}
.hero{padding:26px 30px;border:1px solid #2c3a5a;border-radius:20px;background:linear-gradient(120deg,#182342,#131b2e 65%,#152039);margin-bottom:22px}
.hero small,.muted{color:#a2afc6}.pill{display:inline-block;padding:4px 10px;border:1px solid #33466b;border-radius:99px;color:#adbbff;font-size:.78rem}
</style>""",unsafe_allow_html=True)

def header(title,desc): st.markdown(f"<div class='hero'><span class='pill'>STUDY WORKSPACE</span><h1 style='margin:.55rem 0 .2rem'>{title}</h1><div class='muted'>{desc}</div></div>",unsafe_allow_html=True)
def safe_json(v):
    try:return json.loads(v)
    except Exception:return []

def sidebar():
    with st.sidebar:
        st.markdown("# 📚 StudyMate AI")
        st.caption("Multi-agent learning workspace")
        page=st.radio("Workspace",["Home","Documents","Study Notes","Important Concepts","MCQ Quiz","Short Answers","Quiz Evaluation","Agent Monitor","Approvals","Workflow History"],label_visibility="collapsed")
        st.divider()
        docs=list_documents()
        st.caption(f"{len(docs)} indexed document(s)")
        return page

page=sidebar()
if "last_run" not in st.session_state: st.session_state.last_run=None

if page=="Home":
    header("Learn deeply. Prepare confidently.","A source-grounded study workspace powered by collaborating AI agents.")
    runs=list_runs(); docs=list_documents(); pending=sum(r["status"] in ("pending_approval","escalated") for r in runs)
    a,b,c,d=st.columns(4); a.metric("Indexed documents",len(docs)); b.metric("Workflow runs",len(runs)); c.metric("Awaiting review",pending); d.metric("Approved",sum(r["status"]=="approved" for r in runs))
    st.subheader("Your study workflow")
    cols=st.columns(4)
    for col,(num,title,body) in zip(cols,[("01","Add material","Upload an academic PDF"),("02","Generate","Create notes and evidence-based quizzes"),("03","Review","Inspect agent findings and citations"),("04","Approve","Release approved content to n8n")]):
        with col:
            st.markdown(f"<div style='background:#121a2b;border:1px solid #25324a;padding:18px;border-radius:14px;min-height:142px'><span class='pill'>{num}</span><h3>{title}</h3><span class='muted'>{body}</span></div>",unsafe_allow_html=True)
    st.subheader("Recent activity")
    for r in runs[:5]: st.write(f"`{r['created_at'][:16].replace('T',' ')}` · **{r['mode']}** · {r['query'][:80]} · `{r['status']}`")
    if not os.getenv("GROQ_API_KEY"): st.warning("Add GROQ_API_KEY to .env to enable generation. PDF indexing works once the embedding model has downloaded.")
elif page=="Documents":
    header("Document library","Upload PDFs to extract page-aware text, generate embeddings, and index evidence in ChromaDB.")
    file=st.file_uploader("Choose a text-based academic PDF",type=["pdf"])
    if file and st.button("Index PDF",type="primary"):
        with st.spinner("Extracting pages and generating embeddings…"):
            try:
                meta=add_pdf(file.getvalue(),file.name); st.success(f"Indexed {meta['source']}: {meta['pages']} pages, {meta['chunks']} passages.")
            except Exception as e: st.error(str(e))
    docs=list_documents()
    if docs:
        for doc in docs:
            a,b=st.columns([5,1]); a.write(f"📄 **{doc['source']}** · {doc['pages']} pages")
            if b.button("Remove",key=f"rm-{doc['source']}"):
                remove_document(doc['source']); st.rerun()
    else: st.info("No PDFs indexed yet. Start with the included sample in sample_documents/.")
    st.caption("Page numbers refer to the PDF's one-based page order. Scanned image PDFs need OCR before indexing.")
elif page in ("Study Notes","Important Concepts","MCQ Quiz","Short Answers"):
    mode={"Study Notes":"notes","Important Concepts":"concepts","MCQ Quiz":"mcq","Short Answers":"short"}[page]
    header(page,"Every generation uses retrieved passages from your indexed PDFs and includes verifiable source pages.")
    docs=list_documents()
    if not docs: st.warning("Upload and index a PDF first.")
    with st.form(f"generate-{mode}"):
        query=st.text_input("Topic or learning objective",placeholder="e.g. Explain the main memory hierarchy and cache mapping")
        selected=st.selectbox("Source document",["All documents"]+[d["source"] for d in docs]) if docs else "All documents"
        count=st.slider("Question count",3,15,8) if mode in ("mcq","short") else 8
        submitted=st.form_submit_button("Generate with agents",type="primary",disabled=not bool(docs))
    if submitted:
        if not query.strip(): st.error("Enter a topic or learning objective.")
        else:
            state={"query":query.strip(),"mode":mode,"count":count,"source":None if selected=="All documents" else selected,"revision_count":0,"events":[]}
            try:
                with st.status("Running the LangGraph study workflow…",expanded=True) as status:
                    result=build_graph().invoke(state)
                    for e in result.get("events",[]): st.write("✓ "+e)
                    status.update(label="Workflow complete — teacher review required",state="complete")
                rid=save_run(result); st.session_state.last_run=rid; st.session_state["show_run"]=rid
                staged=stage_draft(get_run(rid))
                if staged["queued"]: st.info(staged["message"])
                else: st.warning(staged["message"])
            except Exception as e: st.error(f"Generation failed: {e}")
    rid=st.session_state.get("show_run")
    run=get_run(rid) if rid else None
    if run and run["mode"]==mode:
        st.divider(); st.subheader("Generated draft")
        if run.get("notes"): st.markdown(run["notes"])
        if run.get("quiz"): st.markdown(run["quiz"])
        st.caption(f"Workflow `{rid}` · Status: `{run['status']}`")
        with st.expander("Retrieved evidence"): 
            for p in safe_json(run["passages"]): st.markdown(f"**{p['source']} · page {p['page']}** (similarity {p['score']:.2f})\n\n{p['text']}")
elif page=="Quiz Evaluation":
    header("Quiz evaluation","Paste a student's answers and compare them against an approved generated quiz.")
    runs=[r for r in list_runs() if r["status"]=="approved" and r["quiz"]]
    if not runs: st.info("Approve a generated quiz first to enable evidence-grounded evaluation.")
    else:
        r=st.selectbox("Approved quiz",runs,format_func=lambda x:f"{x['id']} · {x['query'][:70]}")
        answers=st.text_area("Student responses",height=200,placeholder="1. ...\n2. ...")
        if st.button("Evaluate responses",type="primary") and answers:
            try:
                from agents.crew import _llm
                passages=safe_json(r["passages"]); context="\n".join(f"[{p['source']} p.{p['page']}] {p['text']}" for p in passages)
                result=_llm().invoke(f"Evaluate these student responses against this approved quiz, its answer key, and provided evidence. Give per-question feedback; cite every factual assessment with the exact form [filename, p. N] copied from evidence. Do not invent facts or citations.\nQUIZ:\n{r['quiz']}\nSTUDENT RESPONSES:\n{answers}\nEVIDENCE:\n{context}")
                st.markdown(result.content)
                issues=citation_issues(str(result.content),passages)
                if issues: st.error("Evaluation needs teacher verification: " + " ".join(issues))
                else: st.success("Evaluation citations match the attached source passages. Review the cited evidence before using this feedback.")
            except Exception as e: st.error(str(e))
elif page=="Agent Monitor":
    header("Agent activity monitor","Inspect real workflow events, citations, reviewer status, and specialist-service results.")
    runs=list_runs()
    if not runs: st.info("No workflow activity yet.")
    for r in runs:
        with st.expander(f"{r['created_at'][:16]} · {r['mode']} · {r['query'][:70]} · {r['status']}"):
            for e in safe_json(r["events"]): st.write("✓ "+e)
            st.markdown("**Accuracy review output**"); st.write(r["review"][-3000:])
            specialist=safe_json(r["specialist"]); st.json(specialist)
            st.caption(f"Evidence passages: {len(safe_json(r['passages']))}")
elif page=="Approvals":
    header("Teacher review queue","Review evidence and agent findings before approving or rejecting content.")
    runs=[r for r in list_runs() if r["status"] in ("pending_approval","escalated")]
    if not runs: st.success("Nothing is awaiting approval.")
    for r in runs:
        with st.expander(f"{r['id']} · {r['mode']} · {r['query']} · {r['status']}",expanded=True):
            if r.get("notes"): st.markdown("#### Study notes"); st.write(r["notes"])
            st.markdown("#### Quiz / concepts"); st.write(r["quiz"])
            st.markdown("#### Accuracy review"); st.write(r["review"][-4000:])
            specialist=safe_json(r["specialist"])
            if specialist: st.markdown("#### Specialist findings"); st.json(specialist)
            with st.expander("Source evidence"):
                for p in safe_json(r["passages"]): st.markdown(f"**{p['source']} · page {p['page']}**\n\n{p['text']}")
            reason=st.text_input("Rejection reason (required to reject)",key=f"reason-{r['id']}")
            c1,c2=st.columns(2)
            if c1.button("Approve and send to n8n",key=f"approve-{r['id']}",type="primary"):
                if not safe_json(r["passages"]): st.error("Cannot approve: no evidence passages are attached.")
                elif not os.getenv("TEST_EMAIL_TO","").strip(): st.error("Set TEST_EMAIL_TO in .env before approving content for email delivery.")
                elif specialist.get("status")=="unavailable": st.error("Specialist is unavailable; resolve this escalation before approval.")
                else:
                    result=resolve_pending(get_run(r["id"]),True)
                    if result["queued"]: st.success(result["message"]); st.rerun()
                    else: st.error(result["message"])
            if c2.button("Reject draft",key=f"reject-{r['id']}"):
                if not reason.strip(): st.error("Enter a rejection reason.")
                else:
                    current=get_run(r["id"])
                    if current.get("n8n_resume_url"):
                        result=resolve_pending(current,False,reason.strip())
                        if not result["queued"]: st.warning(result["message"])
                    set_status(r["id"],"rejected",f"rejected_by_teacher: {reason.strip()}")
                    st.success("Draft rejected and withheld from email delivery."); st.rerun()
elif page=="Workflow History":
    header("Workflow history","A durable audit trail of generation, review, approval, and delivery handoff.")
    runs=list_runs()
    if runs:
        for r in runs:
            with st.expander(f"{r['created_at'][:16]} · {r['id']} · {r['mode']} · {r['status']} · {r['query'][:70]}"):
                st.write(f"Source: {r['source'] or 'All documents'} · Delivery: {r['delivery']}")
                for e in safe_json(r['events']): st.write("• "+e)
                if r['notes']: st.markdown(r['notes'])
                if r['quiz']: st.markdown(r['quiz'])
    else: st.info("Completed workflow runs will appear here.")
