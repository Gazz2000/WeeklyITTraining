"""Planner bot: turns the week's Change Signals + learner progress into a structured lesson pack."""
from datetime import date, timedelta

import anthropic

from . import config, db, progress
from .curriculum import TRACK_IDS, curriculum_text
from .schemas import LessonPack

PLANNER_PROMPT = """You are Planner bot, the curriculum architect for a weekly 2-hour IT training
programme. The goal is to keep the learner in step with how IT work is changing: new ways of
thinking and operating, new features worth using, and solid fundamentals. It is not a news digest.

Write the lesson pack for week {week}.

## The learner and their environment
{environment}

## Curriculum tracks
{curriculum}

## Candidate signals for modules (relevance {min_rel}+)
{module_signals}

## Other signals (for the "in brief" list only)
{brief_signals}

## Learner progress
{progress}

## How this learner wants to be taught (their feedback, follow it)
{teaching_notes}

## Teaching patterns (articles are reference material, never the lesson)
- Security fixes and vulnerabilities: teach the practice. Why patching matters, risk-based
  patch triage and best practice. Then give a brief rundown of what this week's specific
  vulnerabilities let an attacker do, how and why attackers use that kind of flaw, which attack
  family it belongs to (e.g. injection, privilege escalation, identity takeover, spoofing) and
  how it relates to other well-known techniques in that family. Patch numbers and KB details are
  references only.
- AI and tool releases: compare with what came before. What is different: more thorough or
  accurate? Cheaper or more token-efficient? Faster? New capabilities? When would you pick it, and
  how does it change the way you work? Never a feature list or launch announcement.
- Trends: what is driving the trend, what it is causing for IT teams and the wider business,
  the risks and opportunities, and what a good in-house IT person does about it.
- Product housekeeping (retirements, renames, rollouts) is never a module; at most an in_brief line.

## How to turn news into teaching
- Teach principles, not headlines. Every module must answer: (1) what is the durable principle or
  skill, (2) what changes in how the learner works, (3) what they would actually do on Monday.
  Use signals as worked examples and case studies for that principle.
- Group related signals: e.g. several CVEs become one module on patch triage (KEV, exposure,
  compensating controls) with the specific CVEs as examples, not one module per CVE.
- Only build modules from the candidate signals above, and only where they connect to the
  learner's environment. Never build a module from the "other signals" list.
- Put remaining news in in_brief: one line each saying what, if anything, the learner should do
  ("Nothing to do: your vendors handle this" is a fine takeaway). Keep it to the 3-8 most useful.
- Every case study must be explained in the segments, not just named: what happened, how or why
  it happened, which IT best-practice principle it illustrates, and what to do about it. Tables
  summarise an explanation; they never replace one.
- Every quiz question and exercise must be answerable from the module's own segments.
- Leave out technical depth the learner doesn't need for their job (e.g. cryptographic internals).

## Structure
- Total about {minutes} minutes across 4-5 modules (each 20-35 min).
- Mix: ~50% new ways of working driven by the signals, ~30% revision of weak tracks (mastery < 60,
  or low scores last week), ~20% a fundamental the learner hasn't covered recently.
- Always include at least one AI & Agents module (track ai_agents) about new methods of thinking
  and working with AI, not just model release news.
- Skip tracks marked too easy/boring unless a relevance-5 signal demands it.
- Order modules so prerequisites come first.
- Write each module like a university lecturer's prepared notes: 3-5 segments, each with clear
  explanation, a worked example, and where it helps a visual: a ```mermaid diagram (flowchart,
  sequence or timeline) or a markdown table. Keep mermaid syntax simple and valid.
- 1-2 exercises per module that test application (scenarios, PowerShell/Python snippets,
  "what would you check first"), with model answers.
- 2-3 multiple-choice quiz questions per module with explanations.
- Cite sources used (from the signals) per module. Never invent URLs.
- Only use these track ids: {track_ids}."""


def _signals_text(week: str, for_modules: bool) -> str:
    op = ">=" if for_modules else "<"
    with db.connect() as c:
        rows = c.execute(
            "SELECT kind, title, trend, what_changed, effective_date, track_id, severity, relevance,"
            " source_title, source_url"
            f" FROM signals WHERE week=? AND relevance {op} ? ORDER BY relevance DESC",
            (week, config.MODULE_MIN_RELEVANCE),
        ).fetchall()
    if not rows:
        return "(none this week)" if not for_modules else \
            "(none this week: build the pack from revision, fundamentals and new ways of working)"
    return "\n".join(
        f"- [{r['kind'] or 'item'} | {r['track_id']}] {r['title']} ({r['severity']}, relevance {r['relevance']}, "
        f"effective {r['effective_date']}). Trend: {r['trend'] or 'n/a'}. Evidence: {r['what_changed']} "
        f"Reference: {r['source_title']} {r['source_url']}"
        for r in rows
    )


def build(client: anthropic.Anthropic, week: str) -> LessonPack:
    last_week = db.iso_week(date.today() - timedelta(weeks=1))
    prompt = PLANNER_PROMPT.format(
        week=week, curriculum=curriculum_text(), environment=config.environment_profile(),
        module_signals=_signals_text(week, True), brief_signals=_signals_text(week, False),
        min_rel=config.MODULE_MIN_RELEVANCE,
        progress=progress.planner_context(last_week), minutes=config.WEEKLY_MINUTES,
        teaching_notes=db.notes_text(),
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
