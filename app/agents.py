from __future__ import annotations

from crewai import Agent, Crew, Process, Task

from app.config import get_llm


def run_agent(role: str, goal: str, backstory: str, instruction: str, expected: str) -> str:
    agent = Agent(
        role=role,
        goal=goal,
        backstory=backstory,
        llm=get_llm(),
        verbose=False,
        allow_delegation=False,
    )
    task = Task(description=instruction, expected_output=expected, agent=agent)
    result = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=False).kickoff()
    return str(getattr(result, "raw", result)).strip()
