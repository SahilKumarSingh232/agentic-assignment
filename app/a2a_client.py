from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid

from app.config import setting


def ask_policy_specialist(question: str, passages: list[dict]) -> str:
    base = setting("A2A_BASE_URL", "http://localhost:8001").rstrip("/")
    message = {"question": question, "passages": passages}
    body = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {"message": {
            "messageId": str(uuid.uuid4()),
            "role": "user",
            "parts": [{"kind": "text", "text": json.dumps(message, ensure_ascii=False)}],
        }},
    }
    request = urllib.request.Request(
        base + "/",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not reach the separate A2A specialist at {base}: {exc}") from exc
    if result.get("error"):
        raise RuntimeError(f"A2A specialist error: {result['error']}")
    parts = result.get("result", {}).get("parts", [])
    text = "\n".join(part.get("text", "") for part in parts if part.get("kind") == "text").strip()
    if not text:
        raise RuntimeError("The A2A specialist returned an empty answer.")
    return text
