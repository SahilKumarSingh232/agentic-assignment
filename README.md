# Campus Atlas Helpdesk

A fresh implementation of **Problem 1: Campus Helpdesk Assistant** from the supplied Assignment 2 PDF. It answers student questions from fictional campus policy documents, cites the matching section, routes work through three agents, and holds each draft for staff approval.

## What it demonstrates

- **CrewAI:** Enquiry Agent, Policy Specialist, and Response Reviewer.
- **LangGraph:** shared request state and ordered workflow routing.
- **A2A:** the Policy Specialist runs in a separate process and is called with JSON-RPC `message/send`.
- **RAG:** section-based retrieval over `sample_docs/`; answers include source filename and section.
- **Conflict and missing-evidence handling:** conflicting attendance circulars and unsupported questions are flagged for staff review.
- **Human approval:** staff can approve or reject drafts in the Streamlit review tab. Only approval triggers the n8n email callback.
- **n8n:** exported intake and approval workflows log outcomes, send approved replies, and call the app to verify receipt through IMAP.
- **GUI:** Streamlit Campus Atlas interface with example questions, citations, and a staff review queue.

All included campus rules are fictional demonstration content, not real college policy.

## Run it on Windows

1. Install Python 3.11 or newer and [Ollama](https://ollama.com/).
2. Pull the default local model once:

   ```powershell
   ollama pull qwen2.5-coder:3b
   ```

3. Create a virtual environment and install dependencies if this is a new checkout:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

4. Double-click `Start Campus Helpdesk.bat`. It starts Ollama if needed, then the API, A2A specialist, and Streamlit UI. Open [http://localhost:8501](http://localhost:8501).

The launcher checks the local `.venv`; inside this development workspace it can also use the parent workspace `.venv`. For a standalone checkout, create the local environment in step 3.

### Manual start

Open three PowerShell terminals in this folder and run:

```powershell
python -m app.a2a_specialist
```

```powershell
uvicorn app.api:app --host 0.0.0.0 --port 8000
```

```powershell
streamlit run app/ui.py --server.port 8501
```

Health endpoints are `http://localhost:8000/health` and `http://localhost:8001/.well-known/agent-card.json`.

## Demo

- Student ID: `demo-student`
- Question: `How many books can I borrow from the library?`
- Expected evidence: up to five books for 14 days, with one renewal if there is no hold. The draft cites `library_rules.md - Borrowing allowance`.
- Conflict demo: `What attendance percentage do I need for exams?` The 75% and 80% sample circulars conflict, so the answer must request staff clarification.
- Unsupported demo: ask for a policy that is absent from `sample_docs/`. The workflow should say there is not enough evidence and keep the draft in the staff queue.

The app stores a draft in SQLite with `pending_approval`. Approving or rejecting it records the reviewer and event. Email is not sent from the student form.

## Configure n8n email and receipt verification

1. Import `n8n/campus_helpdesk_workflow.json` into n8n and activate the workflow.
2. Attach an SMTP credential to **Send approved reply**. Keep credentials in n8n's credential store, not in this repository.
3. Set `N8N_APPROVAL_WEBHOOK_URL` in `.env` to the workflow's approval webhook. For n8n in Docker, use `http://host.docker.internal:5678/webhook/campus-atlas-approved`; adjust the hostname for your setup.
4. Set `TEST_INBOX_EMAIL`, `IMAP_HOST`, `IMAP_USER`, `IMAP_PASSWORD`, and `IMAP_FOLDER` in `.env` for the same test mailbox. Restart the API after editing `.env`.
5. Use the staff review tab to approve a draft. The workflow sends the message, waits, searches the inbox for the request ID, and calls `/verify-receipt/{request_id}`. A successful send node by itself is not counted as verified receipt.

Real email receipt evidence requires your own test mailbox and SMTP/IMAP credentials. Those credentials are not included.

## Project layout

- `app/` - Streamlit UI, FastAPI service, RAG, CrewAI agents, LangGraph, A2A client and specialist, SQLite storage.
- `sample_docs/` - fictional attendance, exams, fees, and library policies.
- `n8n/` - importable workflow export.
- `diagrams/workflow.mmd` - editable architecture diagram.
- `.env.example` - configuration names and safe placeholders.

Do not commit `.env`, mailbox credentials, API keys, or the generated `data/helpdesk.db`.
