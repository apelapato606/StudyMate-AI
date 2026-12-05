# StudyMate AI — Multi-Agent Study Material and Quiz Generator

StudyMate turns academic PDFs into source-grounded study notes, concept lists, and quizzes. A Content Analyst, Quiz Creator, and Accuracy Reviewer collaborate through CrewAI. LangGraph manages retrieval, generation, review, specialist escalation, revision, and a teacher approval gate. A separate FastAPI specialist receives real HTTP requests through an A2A-style discovery card and task endpoint. Approved drafts can be handed to n8n for email delivery.

## Features

- Page-aware PDF extraction with PyMuPDF; overlapping chunks, Sentence Transformers embeddings, persistent ChromaDB storage, and similarity retrieval.
- Study notes, important concepts, MCQ and short-answer generation.
- Answer explanations and evidence citations grounded in retrieved passages.
- Student response evaluation against an approved quiz and source passages.
- Three collaborating CrewAI agents, orchestrated in shared-state LangGraph with conditional escalation and one bounded revision.
- Separate FastAPI evidence specialist discovered at /.well-known/agent.json and called at /a2a/tasks over Docker networking.
- Teacher approval and rejection, durable SQLite history, agent activity, and an n8n approved-content email handoff.
- Apple Silicon compatible Docker images with persistent app and n8n volumes.

## Architecture

~~~mermaid
flowchart LR
  PDF[Academic PDF] --> UI[Streamlit dashboard]
  UI --> EX[PyMuPDF page chunks]
  EX --> EM[Sentence Transformers]
  EM --> CH[(ChromaDB volume)]
  UI --> LG[LangGraph shared state]
  LG --> RA[RAG retrieval]
  RA --> CR[CrewAI Analyst → Creator → Reviewer]
  CR -->|unsupported/conflict| A2A[FastAPI A2A specialist]
  A2A -->|findings| LG
  LG -->|bounded revision| CR
  LG --> HITL[Teacher approval / rejection]
  HITL -->|resumes run| N8N[n8n webhook wait]
  N8N -->|approved only| SMTP[Configured SMTP test email]
  LG --> DB[(SQLite workflow history)]
~~~

## Agent roles

| Agent | Responsibility |
|---|---|
| Content Analyst | Reviews retrieved passages and maps concepts to source filename and page. |
| Quiz Creator | Creates notes or questions with answers, explanations, and evidence references. |
| Accuracy Reviewer | Audits output against passages, flags unsupported claims or missing evidence, and requests correction or escalation. |

These are real CrewAI Agent and Task objects executed in a sequential Crew. The specialist is a separate HTTP service.

## RAG and citations

PyMuPDF extracts each page; chunking stays within that page and preserves filename and one-based page number. Sentence Transformers encodes chunks, and ChromaDB stores vectors, text, and metadata. Each query retrieves passages by cosine similarity and gives excerpts plus metadata to agents. The generated draft and approval panel show retrieved evidence. Model-produced citation strings are not proof by themselves: verify against displayed passages. Approval is blocked without attached evidence.

## LangGraph workflow

~~~mermaid
flowchart TD
  S([Start]) --> DA[Document analysis / retrieve]
  DA -->|no evidence| HA[Human review]
  DA --> CG[Content generation]
  CG --> QG[Quiz generation]
  QG --> AR[Accuracy review]
  AR -->|supported| HA
  AR -->|unsupported / conflict| SC[Specialist consultation via A2A HTTP]
  SC --> REV[Revision]
  REV -->|one correction pass| QG
  REV -->|still unresolved| HA
  HA --> E([End: awaiting teacher decision])
~~~

The graph returns a pending state for Streamlit; the teacher's explicit approve/reject action is the human-in-the-loop boundary. Unsupported/conflicting findings are surfaced for teacher review. Missing evidence cannot be approved. Revision is bounded.

## A2A specialist service

The specialist runs independently at http://a2a-specialist:8001. Discovery returns the A2A v1.0 agent card at /.well-known/agent.json; the app reads its JSON-RPC interface and sends SendMessage over HTTP with the question, generated content, and retrieved passages. The service returns a completed A2A task containing structured review findings. Visit [specialist docs](http://localhost:8001/docs) after startup. The service demonstrates the A2A discovery and message exchange used by this workflow; it does not implement streaming or task polling.

## n8n automation and email

Import n8n/workflow.json in n8n, configure the SMTP credential on Send approved material, update its sample from-address to one accepted by that SMTP account, and set TEST_EMAIL_TO and N8N_CALLBACK_TOKEN in .env. Replace the sample N8N_ENCRYPTION_KEY with your own secret, then publish the workflow in the n8n editor. Each completed draft is posted to n8n and recorded as a waiting execution. n8n registers its unique resume URL with the app's private callback API. The teacher's Approve button sends an approval payload to that waiting execution; only its true branch reaches SMTP. Rejecting the draft resumes a non-email branch. Waiting executions expire after 48 hours. An accepted webhook is not proof of email delivery; the n8n result callback records whether SMTP accepted the send. SMTP acceptance does not verify recipient receipt.

## Docker quick start

1. Copy .env.example to .env, set GROQ_API_KEY from [Groq Console](https://console.groq.com/keys), optionally set GROQ_MODEL and TEST_EMAIL_TO.
2. Start with:

   ~~~sh
   docker compose up --build
   ~~~

3. Open [Streamlit](http://localhost:8501), [n8n](http://localhost:5678), and [specialist docs](http://localhost:8001/docs).
4. Upload sample_documents/sample_academic.pdf, generate a draft, inspect evidence, then approve or reject it.
5. Configure and publish the n8n workflow and SMTP credential. Generated drafts then appear as waiting executions until reviewed in Streamlit.

First indexing downloads Sentence Transformers and may take a few minutes. Apple Silicon uses ARM64 Python and n8n images without architecture overrides. SQLite, ChromaDB, and the Hugging Face model cache persist in studymate_data; n8n state persists in n8n_data.

### Local development

Requires Python 3.11+. Create a virtual environment, install dependencies, set GROQ_API_KEY, and run in separate terminals:

~~~sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./start.sh
python3 -m uvicorn a2a_service.main:app --port 8001
~~~

Set A2A_BASE_URL=http://localhost:8001 and the n8n URLs/tokens when using n8n locally; start n8n separately for email. The start script runs Streamlit and its private callback API on port 8502. Chroma and SQLite default to data/.

## Configuration

| Variable | Purpose |
|---|---|
| GROQ_API_KEY | Required for CrewAI and specialist calls. Never shown in UI. |
| GROQ_MODEL | Groq model; defaults to llama-3.3-70b-versatile. |
| A2A_BASE_URL | Specialist URL; Compose service hostname is the default. |
| CHROMA_DIR, DATA_DIR | Persistent vector and SQLite locations. |
| N8N_WEBHOOK_URL | n8n production webhook URL. |
| N8N_CALLBACK_TOKEN | Shared secret for private n8n-to-app callbacks. |
| N8N_ENCRYPTION_KEY | Secret n8n uses to encrypt stored credentials; set a unique value. |
| TEST_EMAIL_TO | Test mailbox sent to n8n. Configure SMTP credentials in n8n, never in this repository. |

## Screenshots

Add dashboard, evidence review, and approval screenshots here after running the app.

## Demo checklist

- Set Groq credentials and run docker compose up --build.
- Index the sample PDF.
- Generate notes and questions; verify citations against displayed passages.
- Inspect activity and evidence, reject a draft, and approve another.
- Configure SMTP, publish the n8n workflow, approve a staged execution, and inspect its SMTP result before reporting delivery.
- Visit the A2A agent card and API docs to inspect the separate service.

## Limitations

Generation and embeddings need network access on first use. Scanned PDFs are not OCRed. Groq model availability and rate limits depend on the account. n8n SMTP needs operator configuration. AI review is advisory; teachers must verify source passages before approving content.
