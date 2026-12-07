import email
import hmac
import imaplib
import json
import os
import re
import uuid
from email.header import decode_header, make_header
from email.utils import getaddresses
from pathlib import Path

import gradio as gr
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app import db
from app.rag import ingest
from app.workflow import generate_study_pack

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_material"
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(ROOT / "data" / "uploads")))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
TEACHER_EMAIL = os.getenv("TEACHER_EMAIL", "sahil.aids24@cmrit.ac.in")

app = FastAPI(title="Study Notes & Quiz Assistant", version="1.0.0", description="Grounded course study packs with multi-agent review and teacher approval.")


class GenerateRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=300)
    num_questions: int = Field(default=10, ge=1, le=25)


class ApprovalRequest(BaseModel):
    teacher: str = Field(min_length=2, max_length=160)
    teacher_code: str = Field(min_length=1, max_length=200)
    approved: bool
    reviewed_escalations: bool = False


class WorkflowRecord(BaseModel):
    result: dict


class DeliveryRecord(BaseModel):
    recipient: str = TEACHER_EMAIL
    attempt: int = Field(default=1, ge=1, le=6)


@app.on_event("startup")
def startup():
    db.init_db()
    if not db.all_chunks():
        for sample in SAMPLE_DIR.glob("*.txt"):
            try:
                ingest(sample)
            except Exception as exc:
                print(f"Sample ingestion skipped: {exc.__class__.__name__}")


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(name).name).strip(" .")
    if not cleaned:
        raise HTTPException(400, "Please use a file with a name.")
    if Path(cleaned).suffix.lower() not in {".pdf", ".docx", ".pptx", ".txt", ".md"}:
        raise HTTPException(415, "Please upload a PDF, Word document, PowerPoint, TXT, or Markdown file.")
    return cleaned[:160]


def _source_rows(ids):
    wanted = set(ids)
    result = []
    for row in db.all_chunks():
        if row["id"] in wanted:
            result.append({"id": row["id"], "source": row["source"], "locator": row["locator"], "text": row["text"]})
    return result


def _start_generation(topic, num_questions):
    study_id = str(uuid.uuid4())
    state = generate_study_pack(topic, num_questions)
    evidence = state.get("evidence", [])
    payload = {
        "study_id": study_id,
        "topic": topic,
        "notes": state.get("notes", ""),
        "quiz": state.get("quiz", {"questions": [], "unsupported_topics": []}),
        "review": state.get("review", {}),
        "specialist": state.get("specialist", {}),
        "revision_count": state.get("revision_count", 0),
        "workflow_status": state.get("status", "needs_teacher_review"),
        "escalation": state.get("escalation", []),
        "sources": [{"id": r["id"], "source": r["source"], "locator": r["locator"], "score": r["score"], "passage": r["text"]} for r in evidence],
        "finalized": False,
    }
    db.create_study(study_id, payload)
    return payload


@app.get("/health")
def health():
    return {"ok": True, "service": "study-assistant"}


@app.get("/api/library")
def library():
    counts = {}
    for row in db.all_chunks():
        counts[row["source"]] = counts.get(row["source"], 0) + 1
    return {"documents": [{"name": name, "passages": count} for name, count in sorted(counts.items())]}


@app.post("/api/upload")
def upload(file: UploadFile = File(...)):
    name = _safe_filename(file.filename or "")
    destination = UPLOAD_DIR / name
    destination.write_bytes(file.file.read())
    try:
        result = ingest(destination)
        return {"ok": True, **result}
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(422, f"File could not be indexed ({exc.__class__.__name__}). Check Ollama and the document format.")


def _check_n8n_secret(provided):
    expected = os.getenv("N8N_WEBHOOK_SECRET", "change-this-before-sharing")
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(401, "The n8n webhook secret is missing or incorrect.")


@app.post("/api/generate")
def generate(request: GenerateRequest, x_webhook_secret: str | None = Header(default=None)):
    if x_webhook_secret is not None:
        _check_n8n_secret(x_webhook_secret)
    try:
        return _start_generation(request.topic, request.num_questions)
    except Exception as exc:
        raise HTTPException(503, f"Generation could not finish ({exc.__class__.__name__}). Confirm the Ollama models are running.")


@app.get("/api/study/{study_id}")
def study(study_id: str):
    row = db.get_study(study_id)
    if not row:
        raise HTTPException(404, "Study pack not found.")
    return {"study_id": row["id"], "status": row["status"], "teacher": row["teacher"], "created_at": row["created_at"], "approved_at": row["approved_at"], "payload": row["payload"], "workflow_record": row["workflow_record"], "delivery_record": row["delivery_record"]}


@app.post("/api/study/{study_id}/approve")
def approve(study_id: str, request: ApprovalRequest):
    row = db.get_study(study_id)
    if not row:
        raise HTTPException(404, "Study pack not found.")
    if row["status"] != "draft":
        raise HTTPException(409, "This draft has already been approved or declined.")
    configured_code = os.getenv("TEACHER_APPROVAL_CODE", "change-this-teacher-code")
    if not hmac.compare_digest(request.teacher_code, configured_code):
        raise HTTPException(401, "Teacher approval code is incorrect.")
    if request.approved and (not row["payload"].get("notes") or not row["payload"].get("quiz", {}).get("questions")):
        raise HTTPException(409, "This study pack has no complete notes and quiz to approve.")
    if request.approved and row["payload"].get("escalation") and not request.reviewed_escalations:
        raise HTTPException(409, "Review the flagged evidence gaps or conflicts and set reviewed_escalations=true to record that teacher review.")
    if not db.approve_study(study_id, request.teacher, request.approved):
        raise HTTPException(409, "The study pack status changed. Reload it before deciding.")
    payload = row["payload"]
    payload["finalized"] = bool(request.approved)
    payload["finalized_by"] = request.teacher
    db.update_study(study_id, payload)
    return {"study_id": study_id, "status": "approved" if request.approved else "declined", "finalized": bool(request.approved), "message": "Teacher decision recorded."}


@app.post("/api/n8n/record-generation")
def record_generation(request: WorkflowRecord, x_webhook_secret: str | None = Header(default=None)):
    _check_n8n_secret(x_webhook_secret)
    study_id = str(request.result.get("study_id", ""))
    if not study_id or not db.get_study(study_id):
        raise HTTPException(404, "Generation result has no matching study pack.")
    record = {"source": "n8n", "run_id": request.result.get("run_id"), "received": True, "recorded_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(), "workflow_status": request.result.get("workflow_status"), "study_id": study_id}
    db.record_workflow(study_id, record)
    return {"recorded": True, "study_id": study_id}


@app.get("/api/study/{study_id}/approved")
def approved_study(study_id: str, x_webhook_secret: str | None = Header(default=None)):
    _check_n8n_secret(x_webhook_secret)
    row = db.get_study(study_id)
    if not row:
        raise HTTPException(404, "Study pack not found.")
    if row["status"] != "approved" or not row["payload"].get("finalized"):
        raise HTTPException(409, "Teacher approval is required before an output can be finalized or emailed.")
    return {"study_id": study_id, "status": row["status"], "teacher": row["teacher"], "payload": row["payload"]}


def _decode_header(value):
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:
        return value or ""


def _verify_inbox(study_id, recipient):
    host, user, password = os.getenv("IMAP_HOST"), os.getenv("IMAP_USER"), os.getenv("IMAP_PASSWORD")
    if not all((host, user, password)):
        raise HTTPException(503, "Inbox verification needs IMAP_HOST, IMAP_USER, and IMAP_PASSWORD in .env.")
    port = int(os.getenv("IMAP_PORT", "993"))
    mailbox = os.getenv("IMAP_MAILBOX", "INBOX")
    connection = imaplib.IMAP4_SSL(host, port, timeout=20)
    try:
        connection.login(user, password)
        connection.select(mailbox, readonly=True)
        status, data = connection.search(None, "ALL")
        if status != "OK":
            return False, "Could not search the configured inbox."
        message_ids = (data[0] or b"").split()[-200:]
        for msg_id in reversed(message_ids):
            status, fetched = connection.fetch(msg_id, "(RFC822)")
            if status != "OK":
                continue
            raw = next((item[1] for item in fetched if isinstance(item, tuple)), None)
            if not raw:
                continue
            msg = email.message_from_bytes(raw)
            subject = _decode_header(msg.get("Subject"))
            to_addrs = [addr.lower() for _, addr in getaddresses([msg.get("To", "")])]
            if study_id in subject and recipient.lower() in to_addrs:
                return True, "Matching email found in the configured inbox."
        return False, "No message matching the study ID and recipient was found in the last 200 inbox messages."
    finally:
        try:
            connection.logout()
        except Exception:
            pass


@app.post("/api/study/{study_id}/verify-delivery")
def verify_delivery(study_id: str, request: DeliveryRecord, x_webhook_secret: str | None = Header(default=None)):
    _check_n8n_secret(x_webhook_secret)
    row = db.get_study(study_id)
    if not row:
        raise HTTPException(404, "Study pack not found.")
    if row["status"] != "approved":
        raise HTTPException(409, "Teacher approval is required before delivery verification.")
    recipient = request.recipient or TEACHER_EMAIL
    found, detail = _verify_inbox(study_id, recipient)
    record = {"verified": found, "recipient": recipient, "detail": detail, "attempt": request.attempt}
    db.record_delivery(study_id, record)
    return {"study_id": study_id, **record}


def _upload_ui(files):
    if not files:
        return "Choose one or more files first."
    messages = []
    for item in files:
        path = Path(item.name if hasattr(item, "name") else str(item))
        name = _safe_filename(path.name)
        target = UPLOAD_DIR / name
        target.write_bytes(path.read_bytes())
        try:
            result = ingest(target)
            messages.append(f"Indexed {result['source']} ({result['passages']} passages).")
        except Exception as exc:
            messages.append(f"Could not index {name}: {exc.__class__.__name__}. Confirm Ollama is running.")
    return "\n".join(messages)


def _make_pack(topic, number):
    if not topic or not topic.strip():
        return "Enter a topic.", "", "", ""
    try:
        payload = _start_generation(topic.strip(), int(number))
        status = f"Draft {payload['study_id']} — {payload['workflow_status']}. Teacher approval is still required."
        notes = payload["notes"] or "No notes generated. Review the escalation before proceeding."
        quiz = json.dumps(payload["quiz"], indent=2, ensure_ascii=False)
        citations = "\n".join(f"[{r['id']}] {r['source']} — {r['locator']} (score {r['score']})" for r in payload["sources"])
        findings = json.dumps({"accuracy_review": payload["review"], "specialist": payload["specialist"], "human_escalation": payload["escalation"], "revision_count": payload["revision_count"]}, indent=2, ensure_ascii=False)
        return status, notes, quiz, f"{citations}\n\nReview & escalation\n{findings}"
    except Exception as exc:
        return f"Generation failed: {exc.__class__.__name__}. Check Docker, Ollama, and uploaded documents.", "", "", ""


def _teacher_decision(study_id, teacher, teacher_code, approved, reviewed_escalations):
    study_id = (study_id or "").strip()
    teacher = (teacher or "").strip()
    if not study_id or not teacher or not teacher_code:
        return "Enter the draft ID, teacher name, and teacher approval code."
    configured_code = os.getenv("TEACHER_APPROVAL_CODE", "change-this-teacher-code")
    if not hmac.compare_digest(teacher_code, configured_code):
        return "Teacher approval code is incorrect."
    row = db.get_study(study_id)
    if not row:
        return "Draft ID not found."
    if approved and row["payload"].get("escalation") and not reviewed_escalations:
        return "Review the listed evidence gaps or conflicts, then check the acknowledgement box to approve."
    if not db.approve_study(study_id, teacher, bool(approved)):
        return "This draft has already received a teacher decision."
    payload = row["payload"]
    payload["finalized"] = bool(approved)
    payload["finalized_by"] = teacher
    db.update_study(study_id, payload)
    return "Teacher approved and finalized. Trigger the n8n send-approved workflow to email it." if approved else "Teacher declined this draft."


def build_ui():
    with gr.Blocks(title="Course Study Assistant", theme=gr.themes.Soft()) as demo:
        gr.Markdown("# Course Study Assistant\nUpload course files, generate cited notes and a quiz, review flagged questions, then ask a teacher to approve the draft.")
        with gr.Tab("1 · Course material"):
            files = gr.File(label="Upload course files", file_count="multiple", file_types=[".pdf", ".docx", ".pptx", ".txt", ".md"], type="filepath")
            upload_button = gr.Button("Index selected files")
            upload_status = gr.Textbox(label="Indexing status", lines=3)
            upload_button.click(_upload_ui, files, upload_status)
            gr.Markdown(f"A sample lesson is included. Test inbox for approved outputs: `{TEACHER_EMAIL}`.")
        with gr.Tab("2 · Generate study pack"):
            topic = gr.Textbox(label="What topic should the notes and quiz cover?", placeholder="Example: cell membrane transport")
            number = gr.Slider(1, 25, value=10, step=1, label="Quiz questions")
            generate_button = gr.Button("Create draft", variant="primary")
            status = gr.Textbox(label="Draft status", lines=2)
            notes = gr.Markdown(label="Study notes")
            quiz = gr.Code(label="Quiz", language="json")
            citations = gr.Textbox(label="Sources, citations, and review findings", lines=14)
            generate_button.click(_make_pack, [topic, number], [status, notes, quiz, citations])
        with gr.Tab("3 · Teacher approval"):
            draft_id = gr.Textbox(label="Draft ID")
            teacher = gr.Textbox(label="Teacher name")
            teacher_code = gr.Textbox(label="Teacher approval code", type="password")
            approved = gr.Checkbox(label="Approve and finalize this pack", value=False)
            reviewed_escalations = gr.Checkbox(label="I reviewed the flagged evidence gaps or conflicts", value=False)
            approve_button = gr.Button("Record teacher decision")
            decision = gr.Textbox(label="Approval status", lines=2)
            approve_button.click(_teacher_decision, [draft_id, teacher, teacher_code, approved, reviewed_escalations], decision)
            gr.Markdown("After approval, use the n8n **send-approved-output** webhook. Drafts cannot be sent.")
    return demo


db.init_db()
app = gr.mount_gradio_app(app, build_ui(), path="/")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)











