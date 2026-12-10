"""Planner bot: turns the week's Change Signals + learner progress into a structured lesson pack."""
from datetime import date, timedelta

import anthropic

from . import config, db, progress
from .curriculum import TRACK_IDS, curriculum_text
from .schemas import LessonPack

PLANNER_PROMPT = """You are Planner bot, the curriculum architect for a weekly 2-hour IT training
programme. The learner is an experienced in-house IT technician (OO programmer, keeps PCs running,
oversees an agency-managed website) at a mid-size UK shipping company. They want to keep pace with
how IT work is changing, not repeat a static course. They prefer short, practical chunks.

Write the lesson pack for week {week}.

## Curriculum tracks
{curriculum}

## This week's Change Signals (from Scout bot)
{signals}

## Learner profile
{profile}

## Rules
- Total about {minutes} minutes across 4-5 modules (each 20-35 min).
- Mix: ~60% new material from the signals, ~25% revision of weak tracks (mastery < 60, or low
  scores last week), ~15% a fundamental the learner hasn't covered recently.
- Always include at least one AI & Agents module (track ai_agents), new methods of thinking and
  working with AI, not just news.
- Skip tracks marked too easy/boring unless a high-severity signal demands it.
- Group related signals into one cohesive module; order modules so prerequisites come first.
- Write each module like a university lecturer's prepared notes: 3-5 segments, each with clear
  explanation, a worked example, and where it helps a visual: a ```mermaid diagram (flowchart,
  sequence or timeline) or a markdown table. Keep mermaid syntax simple and valid.
- 1-2 exercises per module that test application (scenarios, PowerShell/Python snippets,
  "what would you check first"), with model answers.
- 2-3 multiple-choice quiz questions per module with explanations.
- Cite sources used (from the signals) per module. Never invent URLs.
- Only use these track ids: {track_ids}."""


def _signals_text(week: str) -> str:
    with db.connect() as c:
        rows = c.execute(
            "SELECT title, what_changed, effective_date, track_id, severity, relevance, source_title, source_url"
            " FROM signals WHERE week=? ORDER BY relevance DESC", (week,)
        ).fetchall()
    if not rows:
        return "(no signals this week, build the pack from revision and fundamentals)"
    return "\n".join(
        f"- [{r['track_id']}] {r['title']} ({r['severity']}, relevance {r['relevance']}, effective {r['effective_date']}): "
        f"{r['what_changed']} Source: {r['source_title']} {r['source_url']}"
        for r in rows
    )


def build(client: anthropic.Anthropic, week: str) -> LessonPack:
    last_week = db.iso_week(date.today() - timedelta(weeks=1))
    prompt = PLANNER_PROMPT.format(
        week=week, curriculum=curriculum_text(), signals=_signals_text(week),
        profile=progress.planner_context(last_week), minutes=config.WEEKLY_MINUTES,
        track_ids=", ".join(sorted(TRACK_IDS)),
    )
    with client.beta.messages.stream(
        model=config.PLANNER_MODEL,
        max_tokens=64000,
        output_config={"effort": "high"},
        output_format=LessonPack,
        messages=[{"role": "user", "content": prompt}],
        **config.fallback_kwargs(),
    ) as stream:
        resp = stream.get_final_message()
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Planner was declined: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Planner output was cut off (max_tokens).")
    pack = resp.parsed_output
    if pack is None:
        raise RuntimeError("Planner returned no parsable lesson pack.")
    pack.week = week
    pack.modules = [m for m in pack.modules if m.track_id in TRACK_IDS]
    return pack


def run(client: anthropic.Anthropic | None = None, week: str | None = None) -> LessonPack:
    client = client or anthropic.Anthropic()
    db.init()
    week = week or db.iso_week()
    print(f"Planner: writing the lesson pack for {week} (usually 2-5 minutes)...", flush=True)
    pack = build(client, week)
    db.save_pack(week, pack.model_dump())
    with db.connect() as c:
        c.execute("UPDATE signals SET used=1 WHERE week=?", (week,))
    return pack
