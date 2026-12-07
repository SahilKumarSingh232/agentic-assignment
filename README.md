# Course Study Notes & Quiz Assistant

A local-first assistant that turns course documents into cited study notes and a quiz. It uses Ollama for chat and embeddings, three CrewAI agents, LangGraph for shared workflow state and routing, a separate A2A specialist service, and n8n for generation records and delivery. Teacher approval is required before an output is finalized or emailed.

## Start on Windows

1. Open PowerShell in this folder.
2. Copy `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
3. In `.env`, change `N8N_ENCRYPTION_KEY`, `N8N_WEBHOOK_SECRET`, and `TEACHER_APPROVAL_CODE` to private values. Set IMAP details when ready to verify delivery.
4. Start the containers:
   ```powershell
   docker compose up --build
   ```
   First startup downloads Ollama and the `qwen3.5:9b` chat model plus `nomic-embed-text` embedding model. Allow time and disk space for the downloads.
5. Open the assistant at http://localhost:7860, n8n at http://localhost:5678, and the API reference at http://localhost:8000/docs.

The bundled sample is `sample_material/cell_membrane_notes.txt`. The app indexes it on first startup so you can try the interface without supplying your own material.

## What happens

1. Upload PDF, DOCX, PPTX, TXT, or Markdown files.
2. Ollama creates local embeddings. The app stores passages and vectors in SQLite, retrieves passages by cosine similarity, and tracks page, slide, or heading locations.
3. LangGraph carries the topic, retrieved evidence, generated notes and quiz, review, and revision count through the workflow.
4. CrewAI runs three distinct agents:
   - **Content Analyst** creates notes using retrieved course passages.
   - **Quiz Creator** writes questions, answer choices, explanations, and passage IDs.
   - **Accuracy Reviewer** checks the quiz and notes against the retrieved evidence. Unsupported questions are revised up to two times; questions still unsupported, missing evidence, citation problems, or unresolved conflicts are flagged for a teacher.
5. A separate Learning Objective Specialist process is discovered through its A2A Agent Card and called with A2A JSON-RPC `message/send` to check topic alignment and source conflicts.
6. Results stay in draft until a teacher enters their name and approval code. When the reviewer flagged a concern, the teacher must also acknowledge that they reviewed it. Approval marks the study pack finalized.
7. n8n sends only finalized outputs. After its SMTP email node, it checks the configured IMAP inbox for a message addressed to the test inbox with the study ID in its subject. n8n reports success only after the match is found.

Notes cite evidence using passage IDs such as `[cite:abc123]`; the source list maps each ID to the document and page, slide, or heading. Quiz items carry the same citation IDs.

## Configure n8n

Import the files in `n8n/` using **Workflows → Import from File**. The two workflows are separate:

- **Generate study pack** — webhook receives a topic and question count, calls the app, then records the run ID and returned result in the app. The n8n execution history also keeps the execution record.
- **Send teacher-approved study pack** — webhook receives a `study_id`, reads the app's approved-only endpoint, emails the pack, then checks the inbox up to six times.

Activate each workflow to expose its production webhook. The app and n8n are already on the same Docker network, so the workflows call the app at `http://app:8000`.

For the send workflow, create an **SMTP credential** in n8n and select it on **Email approved output**. Change that node's **From Email** to an address authorized by your SMTP account. The recipient is prefilled as `sahil.aids24@cmrit.ac.in`.

The API calls in both workflows include the default shared secret `change-this-before-sharing`. If you change `N8N_WEBHOOK_SECRET` in `.env`, replace the header value in all four HTTP Request nodes as well. The secret is for the app's n8n API calls; the n8n webhook URLs are local development endpoints.

## Email setup needed for receipt verification

To send the real email, you need an SMTP account that is allowed to send from the From Email address. To verify receipt, set `IMAP_HOST`, `IMAP_PORT`, `IMAP_USER`, and `IMAP_PASSWORD` in `.env` for the recipient mailbox, with IMAP access enabled. Restart the app after changing `.env`. The supplied recipient address is already used by the workflow; no message is sent during generation or approval.

Until those sender and mailbox settings are available, the generation, review, and approval parts work, but real email delivery and inbox verification cannot be completed.

## API

- `POST /api/upload` — multipart upload, field name `file`.
- `POST /api/generate` — JSON `{"topic":"cell membrane transport","num_questions":10}`.
- `GET /api/study/{study_id}` — retrieve a draft and its review record.
- `POST /api/study/{study_id}/approve` — JSON `{"teacher":"Teacher name","teacher_code":"your code","approved":true,"reviewed_escalations":false}`. Set `reviewed_escalations` to `true` only after addressing flagged concerns.
- `GET /api/study/{study_id}/approved` — n8n only; requires the shared secret and a recorded teacher approval.
- `POST /api/n8n/record-generation` — n8n only; records its execution result.
- `POST /api/study/{study_id}/verify-delivery` — n8n only; checks the configured IMAP inbox for the test recipient.

The approval code and the n8n API secret are stored in `.env`. Keep `.env` private.


