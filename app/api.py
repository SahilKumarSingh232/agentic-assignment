from __future__ import annotations

import imaplib
import time
from typing import Optional

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import setting
from app.storage import create_request, decide, get_request, init_db, list_events, list_requests, record_event
from app.workflow import answer_question

app = FastAPI(title="Fresh Campus Helpdesk", version="1.0.0")


@app.on_event("startup")
def startup() -> None:
    init_db()


class Enquiry(BaseModel):
    question: str = Field(min_length=3, max_length=4000)
    student_id: str = Field(default="anonymous", max_length=100)


class Decision(BaseModel):
    approved: bool
    reviewer: str = Field(min_length=2, max_length=100)
    notes: str = Field(default="", max_length=2000)


class EventLog(BaseModel):
    request_id: str
    status: str
    detail: str = ""


@app.get("/health")
def health():
    return {"status": "ok", "service": "fresh-campus-helpdesk"}


@app.post("/ask")
def ask(body: Enquiry):
    question = body.question.strip()
    if len(question) < 3:
        raise HTTPException(422, "Please enter a question with at least three characters.")
    try:
        result = answer_question(question)
        item = create_request(question, body.student_id.strip() or "anonymous", result)
    except Exception as exc:
        raise HTTPException(503, f"The answer workflow could not complete: {exc}") from exc
    return {
        "request_id": item["id"],
        "status": item["status"],
        "question": item["question"],
        "answer": item["answer"],
        "citations": item["citations"],
        "needs_escalation": item["needs_escalation"],
        "escalation_reason": item["escalation_reason"],
        "approval_required": True,
        "trace": item["trace"],
    }


@app.get("/requests")
def requests_list(status: Optional[str] = None, limit: int = 100):
    return list_requests(status=status, limit=max(1, min(limit, 200)))


@app.get("/requests/{request_id}")
def request_detail(request_id: str):
    item = get_request(request_id)
    if item is None:
        raise HTTPException(404, "Request not found.")
    item["events"] = list_events(request_id)
    return item


@app.post("/requests/{request_id}/decision")
def request_decision(request_id: str, body: Decision):
    try:
        item = decide(request_id, body.approved, body.reviewer.strip(), body.notes.strip())
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if item is None:
        raise HTTPException(404, "Request not found.")
    email_triggered = False
    detail = "Approval recorded; configure the n8n approval webhook to send email." if body.approved else "Request rejected by staff."
    hook = setting("N8N_APPROVAL_WEBHOOK_URL")
    if body.approved and hook:
        payload = {
            "request_id": item["id"],
            "approved": True,
            "to": setting("TEST_INBOX_EMAIL"),
            "question": item["question"],
            "answer": item["answer"],
            "email_text": f"Approved Campus Helpdesk response\n\nQuestion: {item['question']}\n\n{item['answer']}\n\nReference: {item['id']}",
        }
        try:
            response = requests.post(hook, json=payload, timeout=15)
            response.raise_for_status()
            email_triggered = True
            detail = "n8n approval workflow triggered; receipt verification is recorded separately."
            record_event(request_id, "n8n_triggered", detail)
        except requests.RequestException as exc:
            detail = f"Approval saved, but n8n could not be reached: {exc}"
            record_event(request_id, "n8n_trigger_failed", detail)
    return {"request": item, "email_triggered": email_triggered, "detail": detail}


@app.post("/n8n/log")
def n8n_log(body: EventLog):
    try:
        item = record_event(body.request_id, body.status, body.detail)
    except KeyError as exc:
        raise HTTPException(404, "Request not found.") from exc
    return {"request_id": body.request_id, "status": body.status, "receipt_verified": item["receipt_verified"]}


@app.post("/verify-receipt/{request_id}")
def verify_receipt(request_id: str):
    item = get_request(request_id)
    if item is None:
        raise HTTPException(404, "Request not found.")
    host = setting("IMAP_HOST")
    user = setting("IMAP_USER")
    password = setting("IMAP_PASSWORD")
    if not (host and user and password):
        return {"request_id": request_id, "receipt_verified": False, "detail": "IMAP test-mailbox settings are not configured."}
    port = int(setting("IMAP_PORT", "993"))
    folder = setting("IMAP_FOLDER", "INBOX")
    timeout = max(10, min(int(setting("RECEIPT_TIMEOUT_SECONDS", "120")), 180))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with imaplib.IMAP4_SSL(host, port, timeout=15) as mailbox:
                mailbox.login(user, password)
                mailbox.select(folder)
                status, result = mailbox.search(None, "TEXT", f'"{request_id}"')
                mailbox.logout()
            if status == "OK" and result and result[0].split():
                record_event(request_id, "receipt_verified", "Matching request ID found in the configured test inbox.")
                return {"request_id": request_id, "receipt_verified": True, "detail": "Matching email found in the test inbox."}
        except (imaplib.IMAP4.error, OSError) as exc:
            return {"request_id": request_id, "receipt_verified": False, "detail": f"IMAP verification failed: {exc}"}
        time.sleep(5)
    record_event(request_id, "receipt_not_verified", "No matching message appeared before the verification timeout.")
    return {"request_id": request_id, "receipt_verified": False, "detail": "No matching message was found before timeout."}
