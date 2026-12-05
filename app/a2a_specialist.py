from __future__ import annotations

import json
import uuid

import uvicorn
from fastapi import FastAPI

from app.agents import run_agent
from app.config import setting

app = FastAPI(title="Campus Policy Specialist - A2A", version="1.0.0")


@app.get("/.well-known/agent-card.json")
def agent_card():
    return {
        "protocolVersion": "0.3.0",
        "name": "Campus Atlas Policy Specialist",
        "description": "Answers campus-policy questions from passages sent by the caller.",
        "url": setting("A2A_BASE_URL", "http://localhost:8001").rstrip("/") + "/",
        "version": "1.0.0",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["text/plain", "application/json"],
        "defaultOutputModes": ["text/plain"],
        "skills": [{"id": "policy-research", "name": "Campus policy research", "tags": ["campus", "policy", "RAG"]}],
    }


@app.post("/")
def message(body: dict):
    if body.get("method") != "message/send":
        return {"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32601, "message": "Unsupported method"}}
    try:
        parts = body.get("params", {}).get("message", {}).get("parts", [])
        raw = next(part.get("text", "") for part in parts if part.get("kind") == "text")
        data = json.loads(raw)
        question = str(data.get("question", ""))
        passages = data.get("passages", [])
        evidence = "\n".join(
            f"[{item.get('source')} - {item.get('section')}] {item.get('text')}" for item in passages
        ) or "No supporting passage was retrieved. Do not invent an answer."
        answer = run_agent(
            "Policy Specialist",
            "Explain campus policy using only the evidence supplied.",
            "You are a cautious policy specialist. Cite only supplied evidence and flag missing or conflicting rules.",
            f"Question: {question}\nEvidence:\n{evidence}\n\nGive a concise, student-friendly answer. Do not invent rules or citations. If evidence is missing or conflicting, say staff clarification is needed.",
            "A concise grounded answer or a clear statement that evidence is insufficient.",
        )
        return {
            "jsonrpc": "2.0",
            "id": body.get("id"),
            "result": {"kind": "message", "messageId": str(uuid.uuid4()), "role": "agent", "parts": [{"kind": "text", "text": answer}]},
        }
    except Exception as exc:
        return {"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32000, "message": str(exc)}}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(setting("A2A_PORT", "8001")))
