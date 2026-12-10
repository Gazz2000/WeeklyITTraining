"""Offline tests: no API calls. Run with: pytest -q"""
import json
from types import SimpleNamespace as NS

import pytest

from naylor import config, db, progress, tutor
from naylor.schemas import LessonPack


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    db.init()


def starter() -> dict:
    return json.loads((config.PACKS_DIR / "starter.json").read_text(encoding="utf-8"))


def test_starter_pack_is_valid():
    pack = LessonPack.model_validate(starter())
    assert sum(m.minutes for m in pack.modules) == config.WEEKLY_MINUTES
    assert any(m.track_id == "ai_agents" for m in pack.modules)


def test_mastery_and_achievements():
    new = progress.record_check("2026-W50", "root_cause", 1, 100, "nailed it")
    assert "perfect_check" in new and "root_cause" in new
    assert progress.current_mastery()["root_cause"] == pytest.approx(70.0)  # 0.6*50 + 0.4*100
    progress.skip_track("sap")
    assert progress.current_mastery()["sap"] >= 75


def test_tool_validation_rejects_bad_index():
    pack = starter()
    with pytest.raises(ValueError):
        tutor._run_tool("record_check", {"module_index": 99, "track_id": "backup", "score": 50, "notes": ""}, "W", pack)
    out, _ = tutor._run_tool("set_module_status", {"module_index": 0, "status": "complete"}, "W", pack)
    assert out == "ok" and progress.module_statuses("W") == {0: "complete"}


class FakeBlock(NS):
    def to_dict(self):
        return {k: v for k, v in vars(self).items()}


class FakeStream:
    def __init__(self, resp, deltas):
        self.resp, self.deltas = resp, deltas

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for d in self.deltas:
            yield NS(type="content_block_delta", delta=NS(type="text_delta", text=d))

    def get_final_message(self):
        return self.resp


class FakeClient:
    """First turn calls record_check, second turn answers in text."""

    def __init__(self):
        self.calls = []
        turns = [
            (NS(stop_reason="tool_use", content=[
                FakeBlock(type="text", text="Good answer."),
                FakeBlock(type="tool_use", id="t1", name="record_check",
                          input={"module_index": 0, "track_id": "ai_agents", "score": 80, "notes": "ok"}),
            ]), ["Good answer."]),
            (NS(stop_reason="end_turn", content=[FakeBlock(type="text", text="Next segment.")]), ["Next segment."]),
        ]
        self.beta = NS(messages=NS(stream=lambda **kw: self._stream(turns, kw)))

    def _stream(self, turns, kw):
        self.calls.append(json.loads(json.dumps(kw["messages"])))
        return FakeStream(*turns[len(self.calls) - 1])


def test_chat_loop_runs_tools_and_persists():
    pack, client = starter(), FakeClient()
    events = list(tutor.chat("hello", "W", pack, client=client))
    text = "".join(e["text"] for e in events if e["type"] == "text")
    assert "Good answer." in text and "Next segment." in text
    assert events[-1]["type"] == "done"
    # First request: user message then the session-status system note
    assert [m["role"] for m in client.calls[0]] == ["user", "system"]
    # Second request carries the tool result
    assert client.calls[1][-1]["content"][0]["type"] == "tool_result"
    assert progress.current_mastery()["ai_agents"] == pytest.approx(62.0)
    assert [m["role"] for m in tutor.transcript("W")] == ["user", "assistant"]


def test_planner_prompt_formats_and_splits_signals():
    from naylor import planner, scout
    from naylor.schemas import ChangeSignal, ScoutReport
    week = db.iso_week()
    sig = lambda t, r: ChangeSignal(kind="trend", title=t, trend="t", what_changed="x", effective_date="unknown", track_id="security",
                                    severity="low", relevance=r, source_title="s", source_url=f"https://e.com/{t}")
    scout.store(ScoutReport(signals=[sig("big", 5), sig("pqc", 2)]), week)
    assert "big" in planner._signals_text(week, True) and "pqc" not in planner._signals_text(week, True)
    assert "pqc" in planner._signals_text(week, False)
    captured = {}

    class Stream:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get_final_message(self):
            pack = starter(); pack["in_brief"] = [{"headline": "pqc", "takeaway": "nothing to do", "url": "https://e.com/pqc"}]
            return NS(stop_reason="end_turn", parsed_output=LessonPack.model_validate(pack))

    def stream(**kw):
        captured.update(kw)
        return Stream()

    pack = planner.build(NS(beta=NS(messages=NS(stream=stream))), week)
    prompt = captured["messages"][0]["content"]
    assert "Teach principles, not headlines" in prompt and "{" not in prompt.split("## Learner progress")[0][-50:]
    assert pack.in_brief[0].takeaway == "nothing to do"


def test_teaching_notes_flow_into_tutor_and_planner():
    pack = starter()
    out, _ = tutor._run_tool("save_teaching_note",
                             {"note": "Explain the context and principle before asking about a news item."}, "W", pack)
    assert out == "saved"
    assert "context and principle" in tutor._status_note("W", pack)
    with pytest.raises(ValueError):
        tutor._run_tool("save_teaching_note", {"note": ""}, "W", pack)
    from naylor import cli
    cli.manage_notes(["add", "Use", "shipping", "examples"])
    assert [n["note"] for n in db.get_notes()][-1] == "Use shipping examples"
    assert "Use shipping examples" in db.notes_text()


def test_tutor_request_sends_binding_and_fallback_betas():
    client = FakeClient()
    calls = []
    orig = client.beta.messages.stream
    client.beta.messages.stream = lambda **kw: (calls.append(kw), orig(**kw))[1]
    list(tutor.chat("hi", "W", starter(), client=client))
    kw = calls[0]
    assert kw["thinking"]["block_binding"]["prefix_mismatch_behavior"] == "drop_block"
    assert config.THINKING_BINDING_BETA in kw["betas"]
    assert any(t["name"] == "save_teaching_note" for t in kw["tools"])


def test_old_database_is_migrated(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE signals (id INTEGER PRIMARY KEY, week TEXT, title TEXT, what_changed TEXT,"
                " effective_date TEXT, track_id TEXT, severity TEXT, relevance INTEGER, source_title TEXT,"
                " source_url TEXT UNIQUE, used INTEGER DEFAULT 0, created_at TEXT)")
    con.execute("INSERT INTO signals (week, title, relevance, source_url) VALUES ('W', 'old', 5, 'u')")
    con.commit(); con.close()
    monkeypatch.setattr(config, "DB_PATH", path)
    db.init()
    from naylor import planner
    assert "old" in planner._signals_text("W", True)


def test_prompts_carry_teaching_patterns():
    from naylor import planner, scout
    assert "reference material, never the lesson" in planner.PLANNER_PROMPT
    assert "attack family" in tutor.PERSONA and "what came before" in tutor.PERSONA
    assert "Drop single-company product housekeeping" in scout.RESEARCH_PROMPT


def test_reset_week_keeps_progress():
    from naylor import cli
    week = db.iso_week()
    db.save_pack(week, starter())
    db.save_messages(week, [{"role": "user", "content": "hi"}])
    progress.record_check(week, "backup", 3, 80, "ok")
    db.add_note("keep me")
    cli.reset_week([week, "--yes"])
    assert db.get_pack(week) is None and db.get_messages(week) == []
    assert "backup" in progress.current_mastery() and db.get_notes()
