import json
import os
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="Learning Objective Specialist", version="1.0.0")
OLLAMA = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
MODEL = os.getenv("OLLAMA_CHAT_MODEL", "qwen3.5:9b")


@app.get("/.well-known/agent-card.json")
def agent_card():
    return {
        "name": "Learning Objective Specialist",
        "description": "Independently checks whether a quiz aligns with the topic and whether evidence contains unresolved conflicts.",
        "version": "1.0.0",
        "supportedInterfaces": [{"protocolBinding": "JSONRPC", "url": "http://specialist:8001/", "protocolVersion": "1.0"}],
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["application/json"],
        "skills": [{"id": "objective-alignment", "name": "Learning objective and evidence conflict review", "description": "Checks quiz relevance, evidence traceability, and apparent source conflicts."}],
    }


async def evaluate(content: dict[str, Any]):
    prompt = f"""You are an independent learning objective specialist. Review whether each quiz question fits the requested topic, whether evidence citations are present, and whether supplied source snippets disagree. Do not decide correctness from outside knowledge. Return ONLY valid JSON with keys aligned (boolean), off_topic_questions (array of integers, 1-based), conflicts (array of strings), summary (string).\nINPUT:\n{json.dumps(content, ensure_ascii=False)}"""
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(f"{OLLAMA}/api/chat", json={"model": MODEL, "messages": [{"role": "user", "content": prompt}], "stream": False, "format": "json"})
        response.raise_for_status()
        return json.loads(response.json()["message"]["content"])


@app.post("/")
async def jsonrpc(request: Request):
    body = await request.json()
    if body.get("jsonrpc") != "2.0" or body.get("method") != "message/send":
        return JSONResponse({"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32601, "message": "Unsupported A2A JSON-RPC method"}}, status_code=400)
    try:
        message = body["params"]["message"]
        text = "".join(part.get("text", "") for part in message.get("parts", []) if part.get("kind") == "text")
        report = await evaluate(json.loads(text))
        result = {"kind": "task", "id": str(__import__("uuid").uuid4()), "contextId": message.get("messageId", "study-review"), "status": {"state": "completed"}, "artifacts": [{"artifactId": "alignment-review", "parts": [{"kind": "text", "text": json.dumps(report)}]}]}
        return {"jsonrpc": "2.0", "id": body.get("id"), "result": result}
    except Exception as exc:
        return JSONResponse({"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32603, "message": f"Specialist failed: {exc.__class__.__name__}"}}, status_code=500)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)

