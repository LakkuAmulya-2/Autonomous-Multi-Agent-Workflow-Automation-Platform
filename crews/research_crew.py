"""CrewAI Research Crew — deep multi-agent research pipeline.

This crew is invoked by the Executor agent when a plan step requires
thorough research beyond what a single RAG retrieval can provide.

Crew composition:
  1. ResearcherAgent  — broad web and knowledge-base search
  2. AnalystAgent     — synthesizes and cross-validates findings
  3. SummarizerAgent  — distils the analysis into a concise brief

Usage from Executor:
    from crews.research_crew import run_research_crew
    result = await run_research_crew(topic="AI regulation in EU 2024")
"""
from __future__ import annotations

import asyncio
from typing import Any

import structlog
from crewai import Agent, Task, Crew, Process
from langchain_openai import ChatOpenAI

from configs.settings import get_settings

logger = structlog.get_logger(__name__)


def _get_llm(model: str | None = None) -> ChatOpenAI:
    settings = get_settings()
    return ChatOpenAI(
        model=model or settings.model_complex,
        api_key=settings.openai_api_key,
        temperature=0.1,
    )


# ── Agent definitions ─────────────────────────────────────────────────────────

def _make_researcher() -> Agent:
    return Agent(
        role="Senior Research Analyst",
        goal=(
            "Conduct comprehensive research on the given topic. "
            "Gather facts, statistics, and diverse perspectives from multiple angles."
        ),
        backstory=(
            "You are a veteran research analyst with 15 years of experience in "
            "enterprise intelligence gathering. You know how to identify authoritative "
            "sources and distinguish signal from noise."
        ),
        llm=_get_llm(),
        verbose=False,
        allow_delegation=False,
        max_iter=5,
    )


def _make_analyst() -> Agent:
    return Agent(
        role="Critical Analysis Specialist",
        goal=(
            "Critically evaluate the research findings. "
            "Identify gaps, contradictions, and key insights. "
            "Cross-validate claims against known facts."
        ),
        backstory=(
            "You are a critical thinker who specialises in separating fact from speculation. "
            "You challenge assumptions and surface the most important implications."
        ),
        llm=_get_llm(),
        verbose=False,
        allow_delegation=False,
        max_iter=3,
    )


def _make_summarizer() -> Agent:
    return Agent(
        role="Executive Briefing Writer",
        goal=(
            "Transform the analyst's findings into a concise, actionable brief. "
            "Structure it clearly with key takeaways and recommendations."
        ),
        backstory=(
            "You write executive briefings for C-suite audiences. "
            "Your briefs are always under 500 words but capture every critical point."
        ),
        llm=_get_llm(model=get_settings().model_simple),
        verbose=False,
        allow_delegation=False,
        max_iter=2,
    )


# ── Task definitions ──────────────────────────────────────────────────────────

def _make_tasks(topic: str, context: str, researcher: Agent, analyst: Agent, summarizer: Agent) -> list[Task]:
    research_task = Task(
        description=(
            f"Research the following topic thoroughly:\n\n"
            f"**Topic**: {topic}\n\n"
            f"**Context provided**: {context or 'None'}\n\n"
            f"Gather key facts, recent developments, and multiple perspectives. "
            f"Identify the most important data points and sources."
        ),
        expected_output=(
            "A detailed research report covering: key facts, recent developments, "
            "statistics, and diverse perspectives on the topic."
        ),
        agent=researcher,
    )

    analysis_task = Task(
        description=(
            f"Critically analyse the research report on: {topic}\n\n"
            f"Identify: (1) the most credible findings, (2) any contradictions or gaps, "
            f"(3) the 3–5 most important insights, (4) potential risks or caveats."
        ),
        expected_output=(
            "A structured analysis with: credibility assessment, key insights (numbered), "
            "identified gaps, and risk/caveat notes."
        ),
        agent=analyst,
        context=[research_task],
    )

    summary_task = Task(
        description=(
            f"Write an executive brief on: {topic}\n\n"
            f"Based on the analysis, produce a brief that: "
            f"(1) states the core finding in one sentence, "
            f"(2) lists 3–5 bullet-point key takeaways, "
            f"(3) provides a 1-sentence recommendation or next step. "
            f"Keep the total under 400 words."
        ),
        expected_output=(
            "An executive brief with: one-sentence summary, key takeaways (bullets), "
            "and a clear recommendation."
        ),
        agent=summarizer,
        context=[analysis_task],
    )

    return [research_task, analysis_task, summary_task]


# ── Public API ────────────────────────────────────────────────────────────────

def run_research_crew_sync(topic: str, context: str = "") -> dict[str, Any]:
    """Run the research crew synchronously. Use run_research_crew() from async code."""
    researcher = _make_researcher()
    analyst = _make_analyst()
    summarizer = _make_summarizer()

    tasks = _make_tasks(topic, context, researcher, analyst, summarizer)

    crew = Crew(
        agents=[researcher, analyst, summarizer],
        tasks=tasks,
        process=Process.sequential,
        verbose=False,
    )

    logger.info("crew.research.started", topic=topic[:80])
    result = crew.kickoff()
    logger.info("crew.research.completed", topic=topic[:80])

    return {
        "topic": topic,
        "brief": str(result),
        "source": "research_crew",
    }


async def run_research_crew(topic: str, context: str = "") -> dict[str, Any]:
    """Async wrapper — runs the crew in a thread pool to avoid blocking the event loop."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, run_research_crew_sync, topic, context)
