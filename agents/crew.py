"""Real CrewAI agent collaboration using source-bounded retrieved context."""
from __future__ import annotations
import os
from crewai import Agent, Crew, Process, Task
from langchain_groq import ChatGroq


def _llm():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Set GROQ_API_KEY in .env before generating content.")
    return ChatGroq(api_key=key, model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"), temperature=0.2)


def run_study_crew(context: str, mode: str, question_count: int = 8, revision_feedback: str = "") -> str:
    llm = _llm()
    analyst = Agent(role="Content Analyst", goal="Extract essential academic topics and create accurate, organized notes grounded only in the supplied source passages.", backstory="A careful academic reader who distinguishes evidence from inference.", llm=llm, verbose=False, allow_delegation=False)
    quizzer = Agent(role="Quiz Creator", goal="Create useful assessment material with answers, explanations, and exact evidence references.", backstory="An experienced instructor who writes fair, unambiguous assessments.", llm=llm, verbose=False, allow_delegation=False)
    reviewer = Agent(role="Accuracy Reviewer", goal="Check every factual claim and answer against the supplied passages; identify unsupported claims, conflicts, or missing citations.", backstory="A rigorous source auditor who never assumes correctness without evidence.", llm=llm, verbose=False, allow_delegation=False)
    analysis = Task(description=f"Analyze the following retrieved PDF passages, including filename and page markers. Return key concepts and a concise evidence map. Use only the passages.\n\nPASSAGES:\n{context}", expected_output="Key concepts and an evidence map with source filename and page for each concept.", agent=analyst)
    if mode == "notes":
        generation_desc = f"Write clear study notes from the source passages and analyst findings. Cite each factual paragraph using the exact format [filename, p. N], copying filename and page exactly from a passage. Do not add claims absent from evidence. Feedback to address: {revision_feedback or 'None'}.\n\nPASSAGES:\n{context}"
        expected = "Structured study notes with each factual section citing source filename and page."
    elif mode == "concepts":
        generation_desc = f"Extract the most important concepts, definitions, relationships, and likely exam points. Cite each with the exact format [filename, p. N], copying filename and page exactly from a passage. Use only source passages.\n\nPASSAGES:\n{context}"
        expected = "Prioritized concept list with concise explanations and page citations."
    else:
        kind = "multiple-choice questions (4 options, exactly one correct answer)" if mode == "mcq" else "short-answer questions"
        generation_desc = f"Create exactly {question_count} {kind}. For every item include question, answer, explanation, and evidence citation in the exact form [filename, p. N], copying the filename and integer page exactly from a source passage. Only use source passages. Add a JSON array named items in a fenced or raw JSON block, each with question, options (array for MCQ, [] otherwise), answer, explanation, citations (array of {{source, page}}). Feedback to address: {revision_feedback or 'None'}.\n\nPASSAGES:\n{context}"
        expected = f"{question_count} source-grounded {kind} with answer, explanation, and citations."
    generation = Task(description=generation_desc, expected_output=expected, agent=quizzer, context=[analysis])
    review = Task(description=f"Audit the generated output against ONLY the passages below. Return the corrected output if needed and a final REVIEW block with status (PASS or ESCALATE), unsupported items, conflicts, and missing citations. Cite only exact provided filename/page pairs. Any unsupported factual answer or unresolved conflict must be ESCALATE.\n\nPASSAGES:\n{context}", expected_output="Reviewed content and a clear PASS or ESCALATE status with findings.", agent=reviewer, context=[analysis, generation])
    result = Crew(agents=[analyst, quizzer, reviewer], tasks=[analysis, generation, review], process=Process.sequential, verbose=False).kickoff()
    return str(result)
