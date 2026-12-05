from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.a2a_client import ask_policy_specialist
from app.agents import run_agent
from app.rag import conflicts, retrieve


class HelpdeskState(TypedDict, total=False):
    question: str
    passages: list[dict]
    citations: list[str]
    conflict_flags: list[str]
    enquiry_analysis: str
    specialist_answer: str
    review: str
    final_answer: str
    needs_escalation: bool
    escalation_reason: str
    trace: list[str]


def build_workflow():
    graph = StateGraph(HelpdeskState)

    def retrieve_node(state: HelpdeskState) -> dict:
        found = retrieve(state["question"])
        flags = conflicts(found)
        if any(term in state["question"].lower() for term in ("appeal", "exception", "waiver", "urgent", "complaint")):
            flags.append("Exceptional requests require staff review.")
        return {
            "passages": [item.to_dict() for item in found],
            "citations": [item.citation for item in found],
            "conflict_flags": flags,
            "needs_escalation": bool(flags or not found),
            "escalation_reason": "; ".join(flags) if flags else ("No supporting passages were retrieved." if not found else ""),
            "trace": ["RAG retrieved relevant sections and checked for conflicts."],
        }

    def enquiry_node(state: HelpdeskState) -> dict:
        evidence = "\n".join(f"[{p['source']} - {p['section']}] {p['text']}" for p in state.get("passages", []))
        analysis = run_agent(
            "Enquiry Agent",
            "Classify student enquiries and identify what evidence is needed.",
            "You triage campus questions carefully and never invent policy.",
            f"Question: {state['question']}\nEvidence found:\n{evidence or 'No evidence found.'}\n\nClassify the topic and state whether evidence is sufficient in two short sentences.",
            "A short topic classification and evidence sufficiency note.",
        )
        return {"enquiry_analysis": analysis, "trace": state.get("trace", []) + ["CrewAI Enquiry Agent classified the request."]}

    def specialist_node(state: HelpdeskState) -> dict:
        answer = ask_policy_specialist(state["question"], state.get("passages", []))
        return {"specialist_answer": answer, "trace": state.get("trace", []) + ["Policy Specialist answered through A2A in a separate process."]}

    def reviewer_node(state: HelpdeskState) -> dict:
        evidence = "\n".join(f"[{p['source']} - {p['section']}] {p['text']}" for p in state.get("passages", [])) or "No evidence retrieved."
        review = run_agent(
            "Response Reviewer",
            "Check the draft for grounding, citations, conflicts, and escalation.",
            "You are cautious. Never approve unsupported policy or erase a real conflict.",
            f"Question: {state['question']}\nEnquiry analysis: {state.get('enquiry_analysis', '')}\nSpecialist draft: {state.get('specialist_answer', '')}\nEvidence:\n{evidence}\nFlags: {state.get('conflict_flags', [])}\n\nWrite a concise corrected answer using only the evidence. For missing evidence or a conflict, clearly say staff clarification is required.",
            "A short, corrected, student-facing response.",
        )
        if not state.get("passages"):
            final = "I could not find supporting information in the supplied college documents. Please wait for staff clarification before relying on an answer."
        else:
            final = review
            if state.get("citations"):
                final += "\n\nSources: " + "; ".join(state["citations"])
            if state.get("needs_escalation"):
                final += "\n\nStaff review required: " + state.get("escalation_reason", "Please confirm this policy.")
        return {
            "review": review,
            "final_answer": final,
            "trace": state.get("trace", []) + ["CrewAI Response Reviewer checked the draft; it is held for staff approval."],
        }

    graph.add_node("retrieve", retrieve_node)
    graph.add_node("enquiry_agent", enquiry_node)
    graph.add_node("a2a_policy_specialist", specialist_node)
    graph.add_node("response_reviewer", reviewer_node)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "enquiry_agent")
    graph.add_edge("enquiry_agent", "a2a_policy_specialist")
    graph.add_edge("a2a_policy_specialist", "response_reviewer")
    graph.add_edge("response_reviewer", END)
    return graph.compile()


def answer_question(question: str) -> dict:
    return build_workflow().invoke({"question": question.strip()})
