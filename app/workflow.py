import json
import os
import re
import uuid
from typing import Any, TypedDict

import httpx
from crewai import Agent, Crew, LLM, Process, Task
from langgraph.graph import END, START, StateGraph

from app.rag import retrieve

MODEL = os.getenv("OLLAMA_CHAT_MODEL", "qwen3.5:9b")
OLLAMA = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
SPECIALIST = os.getenv("A2A_SPECIALIST_URL", "http://localhost:8001").rstrip("/")


def llm():
    return LLM(model=f"ollama/{MODEL}", base_url=OLLAMA, temperature=0.1)


def run_crew_agent(role, goal, backstory, task_description, expected_output):
    agent = Agent(role=role, goal=goal, backstory=backstory, llm=llm(), verbose=False, allow_delegation=False)
    task = Task(description=task_description, expected_output=expected_output, agent=agent)
    result = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=False).kickoff()
    return getattr(result, "raw", str(result)).strip()


def parse_json(raw: str) -> dict[str, Any]:
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The agent response did not contain a JSON object.")
    return json.loads(raw[start:end + 1])


def evidence_text(rows):
    return "\n\n".join(f"[{r['id']}] {r['source']} — {r['locator']} (retrieval score {r['score']}):\n{r['text']}" for r in rows)


class StudyState(TypedDict, total=False):
    topic: str
    num_questions: int
    evidence: list[dict]
    notes: str
    quiz: dict
    specialist: dict
    review: dict
    revision_count: int
    status: str
    escalation: list[str]


def retrieve_evidence(state: StudyState):
    passages = retrieve(state["topic"], limit=10)
    return {"evidence": passages, "revision_count": 0, "escalation": []}


def generate_notes(state: StudyState):
    evidence = state.get("evidence", [])
    if not evidence:
        return {"status": "escalated", "escalation": ["No course passages were available for this topic. Upload course material before generating notes or quiz questions."]}
    prompt = f"""TOPIC: {state['topic']}
SOURCE PASSAGES (the only factual source):
{evidence_text(evidence)}

Write clear, student-friendly study notes using only those passages. Use headings, concise explanations, and important terms. Cite every factual section inline using exactly the passage token [cite:PASSAGE_ID]. Cite IDs must come from the supplied passages. Do not use outside knowledge. If the passages do not cover part of the topic, label it 'Not covered in the uploaded material' instead of filling in gaps."""
    try:
        raw = run_crew_agent("Content Analyst", "Turn course evidence into accurate, useful study notes with source citations.", "A careful educator who explains course concepts simply and never adds unsupported facts.", prompt, "Markdown study notes. Every factual section includes [cite:PASSAGE_ID] citations.")
        return {"notes": raw}
    except Exception as exc:
        return {"status": "escalated", "escalation": [f"The Content Analyst could not complete generation: {exc.__class__.__name__}."]}


def create_quiz(state: StudyState):
    if state.get("status") == "escalated":
        return {}
    feedback = state.get("review", {}).get("revision_instructions", "")
    prompt = f"""TOPIC: {state['topic']}
NUMBER OF QUESTIONS: {state['num_questions']}
SOURCE PASSAGES (the only factual source):
{evidence_text(state['evidence'])}
REVISION FEEDBACK: {feedback or 'Initial quiz; no revision requested.'}

Create a fair quiz based only on the supplied passages. Include a mix of recall and application questions. Each question must include question, four answer choices labeled A-D, correct_answer (one label), explanation, and citations (one or more supplied passage IDs). Keep every question and answer fully supported by its cited passage. If evidence is not sufficient for the requested number of questions, return fewer and list the remainder under unsupported_topics. Return ONLY valid JSON: {{"questions":[...],"unsupported_topics":[]}}"""
    try:
        raw = run_crew_agent("Quiz Creator", "Create an answerable, varied quiz grounded in retrieved course evidence.", "A skilled assessment writer who cites evidence for every answer and does not invent course facts.", prompt, "A JSON object containing questions and unsupported_topics.")
        quiz = parse_json(raw)
        if not isinstance(quiz.get("questions"), list):
            raise ValueError("Quiz questions were missing.")
        return {"quiz": quiz}
    except Exception as exc:
        return {"status": "escalated", "escalation": state.get("escalation", []) + [f"The Quiz Creator returned an unreadable or incomplete result ({exc.__class__.__name__})."]}


def contact_specialist(state: StudyState):
    if state.get("status") == "escalated":
        return {"specialist": {"available": False, "summary": "Skipped because evidence or generation needs human attention."}}
    payload = {"topic": state["topic"], "questions": state.get("quiz", {}).get("questions", []), "evidence": [{"id": r["id"], "text": r["text"]} for r in state.get("evidence", [])]}
    try:
        with httpx.Client(timeout=120) as client:
            card = client.get(f"{SPECIALIST}/.well-known/agent-card.json")
            card.raise_for_status()
            agent_card = card.json()
            rpc_url = next((x["url"] for x in agent_card.get("supportedInterfaces", []) if x.get("protocolBinding", "").upper() == "JSONRPC"), SPECIALIST)
            response = client.post(rpc_url, json={"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "message/send", "params": {"message": {"messageId": str(uuid.uuid4()), "role": "user", "parts": [{"kind": "text", "text": json.dumps(payload, ensure_ascii=False)}]}}})
            response.raise_for_status()
            result = response.json().get("result", {})
            text = "\n".join(part.get("text", "") for artifact in result.get("artifacts", []) for part in artifact.get("parts", []))
            return {"specialist": {"available": True, "agent_card": agent_card, "report": parse_json(text)}}
    except Exception as exc:
        return {"specialist": {"available": False, "summary": f"A2A specialist could not be reached ({exc.__class__.__name__})."}}


def review_accuracy(state: StudyState):
    if state.get("status") == "escalated":
        return {}
    prompt = f"""Review this study pack against the source evidence, focusing on every quiz question, each answer choice, answer key, explanation, and the notes' factual claims.
TOPIC: {state['topic']}
SOURCE EVIDENCE:
{evidence_text(state['evidence'])}
NOTES:
{state.get('notes','')}
QUIZ JSON:
{json.dumps(state.get('quiz', {}), ensure_ascii=False)}
A2A SPECIALIST FINDINGS:
{json.dumps(state.get('specialist', {}), ensure_ascii=False)}

Use a conservative standard. A citation ID must be one of the supplied IDs and the passage must support the exact claim. Mark unsupported questions by their 1-based positions. Mark unresolved_conflict true if two retrieved sources disagree or the available passage cannot settle an answer. Provide clear revision_instructions for unsupported questions. Return only JSON with keys: supported (boolean), unsupported_question_numbers (array of integers), unsupported_notes (array of strings), unresolved_conflict (boolean), human_questions (array of strings), revision_instructions (string), summary (string)."""
    try:
        raw = run_crew_agent("Accuracy Reviewer", "Find unsupported questions, citation errors, factual errors, and unresolved conflicts; request targeted revisions.", "A skeptical teacher who checks each claim against its cited source and escalates uncertainty.", prompt, "A JSON accuracy review with support findings, revision instructions, and human escalation questions.")
        review = parse_json(raw)
        valid_ids = {r["id"] for r in state["evidence"]}
        invalid = []
        for i, q in enumerate(state.get("quiz", {}).get("questions", []), start=1):
            citations = q.get("citations", [])
            if not citations or any(c not in valid_ids for c in citations):
                invalid.append(i)
        if invalid:
            review["supported"] = False
            review["unsupported_question_numbers"] = sorted(set(review.get("unsupported_question_numbers", []) + invalid))
            review["revision_instructions"] = (review.get("revision_instructions", "") + f" Questions {invalid} must cite only retrieved passage IDs and match their contents.").strip()
        note_refs = re.findall(r"\[cite:([^\]]+)\]", state.get("notes", ""))
        bad_note_refs = [ref for ref in note_refs if ref not in valid_ids]
        if state.get("notes") and (bad_note_refs or not note_refs):
            review.setdefault("unsupported_notes", []).append("Study notes are missing valid retrieved passage citations." if not note_refs else f"Study notes cite IDs outside the retrieved passages: {bad_note_refs}.")
        quiz = state.get("quiz", {})
        unsupported_topics = quiz.get("unsupported_topics", [])
        if len(quiz.get("questions", [])) < state.get("num_questions", 0) or unsupported_topics:
            review["unresolved_conflict"] = True
            review.setdefault("human_questions", []).append(f"Uploaded evidence did not support all requested questions. Unsupported topics: {unsupported_topics or ['additional questions beyond the supported quiz']}.")
        specialist = state.get("specialist", {})
        if not specialist.get("available"):
            review["unresolved_conflict"] = True
            review.setdefault("human_questions", []).append("The independent A2A specialist did not respond. Please review the quiz before approval.")
        elif specialist.get("report", {}).get("conflicts"):
            review["unresolved_conflict"] = True
            review.setdefault("human_questions", []).extend(specialist["report"]["conflicts"])
        off_topic = specialist.get("report", {}).get("off_topic_questions", [])
        if off_topic:
            review["supported"] = False
            review["unsupported_question_numbers"] = sorted(set(review.get("unsupported_question_numbers", []) + off_topic))
            review["revision_instructions"] = (review.get("revision_instructions", "") + f" Questions {off_topic} do not align to the topic; revise them to use only retrieved evidence about {state['topic']}.").strip()
        return {"review": review}
    except Exception as exc:
        return {"review": {"supported": False, "unsupported_question_numbers": [], "unsupported_notes": [], "unresolved_conflict": True, "human_questions": [f"Accuracy review could not be completed ({exc.__class__.__name__}); teacher review is required."], "revision_instructions": "", "summary": "Automatic review failed; escalate to teacher."}}


def route_after_review(state: StudyState):
    review = state.get("review", {})
    if not review.get("supported") and review.get("unsupported_question_numbers") and state.get("revision_count", 0) < 2:
        return "revise"
    return "finish"


def revise_quiz(state: StudyState):
    revised = create_quiz(state)
    return revised | {"revision_count": state.get("revision_count", 0) + 1}


def finish(state: StudyState):
    review = state.get("review", {})
    unresolved = bool(review.get("unresolved_conflict") or review.get("unsupported_question_numbers") or review.get("unsupported_notes"))
    escalations = list(state.get("escalation", []))
    if unresolved:
        escalations.extend(review.get("human_questions", []))
        escalations.extend(review.get("unsupported_notes", []))
        if review.get("unsupported_question_numbers"):
            escalations.append(f"Questions {review['unsupported_question_numbers']} remain unsupported after up to two revision attempts.")
    return {"status": "needs_teacher_review" if unresolved else "ready_for_teacher_approval", "escalation": escalations}


def build_graph():
    graph = StateGraph(StudyState)
    graph.add_node("retrieve", retrieve_evidence)
    graph.add_node("notes", generate_notes)
    graph.add_node("quiz", create_quiz)
    graph.add_node("specialist", contact_specialist)
    graph.add_node("accuracy_review", review_accuracy)
    graph.add_node("revise", revise_quiz)
    graph.add_node("finish", finish)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "notes")
    graph.add_edge("notes", "quiz")
    graph.add_edge("quiz", "specialist")
    graph.add_edge("specialist", "accuracy_review")
    graph.add_conditional_edges("accuracy_review", route_after_review, {"revise": "revise", "finish": "finish"})
    graph.add_edge("revise", "specialist")
    graph.add_edge("finish", END)
    return graph.compile()


def generate_study_pack(topic: str, num_questions: int):
    state = {"topic": topic, "num_questions": num_questions}
    return build_graph().invoke(state)




