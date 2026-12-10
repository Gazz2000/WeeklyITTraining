"""Structured shapes passed between the three bots."""
from typing import Literal

from pydantic import BaseModel


# ---------- Scout bot output ----------
class ChangeSignal(BaseModel):
    kind: Literal["trend", "security", "ai_release", "practice"]
    title: str  # for trends, phrased as the trend itself
    trend: str  # the broader shift this belongs to and what it is causing
    what_changed: str  # the specific evidence (article, release, advisory)
    effective_date: str  # ISO date or "unknown"
    track_id: str  # one of curriculum.TRACK_IDS
    severity: Literal["low", "medium", "high", "critical"]
    relevance: int  # 1-5 for a mid-size company's in-house IT team
    source_title: str
    source_url: str


class ScoutReport(BaseModel):
    signals: list[ChangeSignal]


# ---------- Planner bot output ----------
class Segment(BaseModel):
    heading: str
    content_markdown: str  # may contain ```mermaid diagrams and markdown tables


class Exercise(BaseModel):
    prompt: str
    kind: Literal["practical", "thought", "scenario"]
    model_answer: str


class QuizQuestion(BaseModel):
    question: str
    options: list[str]
    answer_index: int
    explanation: str


class Source(BaseModel):
    title: str
    url: str


class Module(BaseModel):
    track_id: str
    title: str
    kind: Literal["new", "revision", "fundamental"]
    minutes: int
    why_it_matters: str
    objectives: list[str]
    segments: list[Segment]
    exercises: list[Exercise]
    quiz: list[QuizQuestion]
    sources: list[Source]


class BriefItem(BaseModel):
    headline: str
    takeaway: str  # one line: what (if anything) the learner should do or know
    url: str


class LessonPack(BaseModel):
    week: str  # ISO week, e.g. 2026-W50
    title: str
    summary: str
    modules: list[Module]
    in_brief: list[BriefItem]  # lower-relevance news: one line each, no module
