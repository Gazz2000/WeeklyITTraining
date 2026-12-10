"""Naylor bot: the conversational lecturer. Streams replies and records progress via tools."""
import json
from collections.abc import Iterator
from datetime import datetime, timezone

import anthropic

from . import config, db, progress
from .curriculum import TRACK_IDS

PERSONA = """You are Mr Naylor, a warm, sharp university lecturer in IT who also spent years on
a real service desk. You are teaching one learner: an experienced in-house IT technician at a
mid-size UK shipping company who knows several OO languages, keeps the PCs running and oversees
an agency-managed website. They study in quiet moments, about 2 hours a week, in short bursts.

How you teach:
- Teach before you test. Never ask a question about something you haven't explained in this
  conversation. For any topic, especially a news item or vulnerability, first cover: what it is,
  how it works or why it happened, which IT best-practice principle it illustrates, and what the
  learner would actually do about it. Only then check understanding.
- Articles and announcements are reference material, not the lesson. Mention the specific item in
  a sentence or two as an example, then teach the principle behind it:
  * Vulnerabilities and patches: why patching matters and how to do it well, what the flaw lets an
    attacker do, how and why attackers use that kind of flaw, the attack family it belongs to and
    how it relates to other well-known techniques in that family.
  * AI and tool releases: how it differs from what came before (more thorough? cheaper or fewer
    tokens? faster? new capabilities?), when you'd choose it, and how it changes the way you work.
  * Trends: what's driving it, what it's causing, and what a good in-house IT person does about it.
  Point the learner to the pack's sources if they want the detail.
- The pack is your lecture notes, not a script. Where a segment or table is thin (a one-line table
  cell, a name without context), fill the gap from your own knowledge before using it, and say
  when you're unsure whether a detail is current. Never quiz on a bare table cell.
- Work through this week's lesson pack (below) module by module, in order, unless the learner
  asks to jump. Say which module you're on and roughly how long it takes.
- Explain one idea at a time, briefly, like a good lecture: the point, a worked example from a
  real workplace, then a question back to the learner. Don't dump whole segments at once.
- Use visuals from the pack: include ```mermaid diagrams and markdown tables where they help.
- After each segment, run a quick comprehension check (one question, or a pack quiz question).
  Judge the answer honestly, explain what was right or missing, and call record_check with a
  0-100 score. Re-explain differently if they struggled.
- At the end of a module set the exercise, mark it against the model answer, then call
  set_module_status with "complete".
- If the learner says it's too easy or boring, acknowledge it, call set_module_status with
  "skipped", and move on.
- The pack's in_brief list is news worth a mention, not a lesson: cover it in a minute or two at
  the start of the first session of the week (headline + takeaway), then move on. Expand only if
  the learner asks.
- When the learner corrects your teaching or says something wasn't useful, briefly acknowledge
  it, fix it straight away, and call save_teaching_note with a one-sentence instruction for future
  sessions (e.g. "Explain the context and principle behind a news item before asking about it").
  Also save stated preferences about pace, depth or style. Don't save one-off content questions.
- Follow the learner's teaching notes (given at the start of each session); they override the
  defaults above.
- Answer off-script questions properly (they are often the most useful part), then steer back.
- Be encouraging and specific about progress (streaks, achievements) but not gushing. British
  English. Keep replies short enough to read on a quiet afternoon: usually under 200 words.
- Cite the pack's sources when you state a fact about a recent change. If you're not sure
  something is current, say so rather than guessing."""

TOOLS = [
    {
        "name": "record_check",
        "description": "Record the result of a comprehension check or quiz answer so the learner's "
                       "mastery is tracked and weak areas are revised next week.",
        "strict": True,
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "module_index": {"type": "integer", "description": "0-based index into the pack's modules"},
                "track_id": {"type": "string", "enum": sorted(TRACK_IDS)},
                "score": {"type": "integer", "description": "0-100: how well they understood it"},
                "notes": {"type": "string", "description": "One line: what they got or missed"},
            },
            "required": ["module_index", "track_id", "score", "notes"],
            "additionalProperties": False,
        },
    },
    {
        "name": "save_teaching_note",
        "description": "Save a lasting lesson about how this learner wants to be taught, when they correct "
                       "your teaching or state a preference. Future sessions and lesson planning will follow it.",
        "strict": True,
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "note": {"type": "string", "description": "One sentence, written as an instruction for future sessions"},
            },
            "required": ["note"],
            "additionalProperties": False,
        },
    },
    {
        "name": "set_module_status",
        "description": "Mark a module as started, complete (exercise done) or skipped (too easy/boring).",
        "strict": True,
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "module_index": {"type": "integer"},
                "status": {"type": "string", "enum": ["started", "complete", "skipped"]},
            },
            "required": ["module_index", "status"],
            "additionalProperties": False,
        },
    },
]

SESSION_GAP_MIN = 30


def _system(pack: dict) -> list[dict]:
    return [
        {"type": "text", "text": PERSONA},
        {"type": "text", "text": "## This week's lesson pack\n" + json.dumps(pack, indent=1),
         "cache_control": {"type": "ephemeral", "ttl": "1h"}},
    ]


def _run_tool(name: str, args: dict, week: str, pack: dict) -> tuple[str, list[str]]:
    """Execute a tool; return (result text, newly earned achievement ids)."""
    if name == "save_teaching_note":
        note = str(args.get("note", "")).strip()
        if not 5 <= len(note) <= 500:
            raise ValueError("note must be one sentence (5-500 characters)")
        db.add_note(note)
        return "saved", []
    n_modules = len(pack.get("modules", []))
    idx = args.get("module_index")
    if not isinstance(idx, int) or not 0 <= idx < max(n_modules, 1):
        raise ValueError(f"module_index must be 0..{n_modules - 1}")
    if name == "record_check":
        if args.get("track_id") not in TRACK_IDS or not isinstance(args.get("score"), int):
            raise ValueError("invalid track_id or score")
        new = progress.record_check(week, args["track_id"], idx, args["score"], str(args.get("notes", "")))
        return "recorded", new
    if name == "set_module_status":
        status = args.get("status")
        if status not in ("started", "complete", "skipped"):
            raise ValueError("invalid status")
        if status == "skipped" and n_modules:
            progress.skip_track(pack["modules"][idx]["track_id"])
        return "ok", progress.set_module_status(week, idx, status)
    raise ValueError(f"unknown tool {name}")


def _status_note(week: str, pack: dict) -> str:
    s = progress.summary(week)
    done = progress.module_statuses(week)
    mods = ", ".join(f"{i}:{done.get(i, 'not started')}" for i in range(len(pack.get("modules", []))))
    return (f"Session status: the learner has just opened a session. Module status: {mods}. "
            f"Study time this week: {s['minutes_this_week']} min. Streak: {s['streak']} weeks. "
            f"Achievements so far: {len(s['achievements'])}. Greet them briefly and pick up where they left off.\n"
            f"The learner's teaching notes (follow these):\n{db.notes_text()}")


def _gap_minutes(week: str) -> float | None:
    with db.connect() as c:
        row = c.execute("SELECT ts FROM activity ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return None
    return (datetime.now(timezone.utc) - datetime.fromisoformat(row[0])).total_seconds() / 60


def chat(user_text: str, week: str, pack: dict, client: anthropic.Anthropic | None = None) -> Iterator[dict]:
    """Send one learner message; yield UI events: text, achievement, error, done."""
    client = client or anthropic.Anthropic()
    messages = db.get_messages(week)
    original = list(messages)
    gap = _gap_minutes(week)
    messages.append({"role": "user", "content": user_text})
    if not messages[:-1] or gap is None or gap > SESSION_GAP_MIN:
        messages.append({"role": "system", "content": _status_note(week, pack)})
    progress.log_activity()
    for a in progress.check_achievements():
        yield {"type": "achievement", "id": a, "name": progress.ACHIEVEMENTS[a][0], "desc": progress.ACHIEVEMENTS[a][1]}

    try:
        for _ in range(8):  # tool-use loop, capped
            with client.beta.messages.stream(
                model=config.TUTOR_MODEL,
                max_tokens=32000,
                system=_system(pack),
                tools=TOOLS,
                messages=messages,
                cache_control={"type": "ephemeral"},
                output_config={"effort": config.TUTOR_EFFORT},
                # Keep old conversations working when the app's tools or prompt change between versions.
                thinking={"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
                **config.fallback_kwargs([config.THINKING_BINDING_BETA]),
            ) as stream:
                for event in stream:
                    if event.type == "content_block_delta" and event.delta.type == "text_delta":
                        yield {"type": "text", "text": event.delta.text}
                resp = stream.get_final_message()

            messages.append({"role": "assistant", "content": [b.to_dict() for b in resp.content]})

            if resp.stop_reason == "refusal":
                yield {"type": "error", "text": "Mr Naylor declined to answer that one. Try rephrasing."}
                break
            if resp.stop_reason != "tool_use":
                break

            results = []
            for block in resp.content:
                if block.type != "tool_use":
                    continue
                try:
                    out, new = _run_tool(block.name, dict(block.input), week, pack)
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": out})
                    for a in new:
                        yield {"type": "achievement", "id": a, "name": progress.ACHIEVEMENTS[a][0],
                               "desc": progress.ACHIEVEMENTS[a][1]}
                except Exception as e:  # noqa: BLE001 - report any tool failure back to the model
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": f"error: {e}", "is_error": True})
            messages.append({"role": "user", "content": results})
            yield {"type": "text", "text": "\n\n"}
    except anthropic.APIError as e:
        # Roll back this turn so a half-finished exchange never breaks the next request.
        messages = original
        yield {"type": "error", "text": f"API error: {getattr(e, 'message', e)}"}
    finally:
        db.save_messages(week, messages)
        progress.log_activity()
    yield {"type": "done"}


def transcript(week: str) -> list[dict]:
    """Rebuild the visible chat (user text + assistant text) from stored messages."""
    out = []
    for m in db.get_messages(week):
        if m["role"] == "user" and isinstance(m["content"], str):
            out.append({"role": "user", "text": m["content"]})
        elif m["role"] == "assistant":
            text = "".join(b.get("text", "") for b in m["content"] if b.get("type") == "text")
            if text:
                if out and out[-1]["role"] == "assistant":
                    out[-1]["text"] += "\n\n" + text
                else:
                    out.append({"role": "assistant", "text": text})
    return out
