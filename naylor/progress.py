"""Mastery, streaks, study time and achievements."""
from datetime import date, datetime, timedelta

from . import db
from .curriculum import TRACKS

DECAY_PER_WEEK = 3.0  # mastery fades if a topic isn't practised
WEAK_THRESHOLD = 60
ACTIVE_GAP_MIN = 10  # gaps longer than this between messages don't count as study time
STREAK_MIN_MINUTES = 20  # a week counts towards the streak after this much study

ACHIEVEMENTS = {
    "first_session": ("First lecture", "Started your first Naylor session."),
    "first_module": ("Module done", "Completed your first module."),
    "perfect_check": ("Top of the class", "Scored 100 on a comprehension check."),
    "streak_3": ("Hat-trick", "3-week learning streak."),
    "streak_5": ("Habit formed", "5-week learning streak."),
    "streak_10": ("Lifelong learner", "10-week learning streak."),
    "ai_explorer": ("Agent wrangler", "5 checks passed on AI & Agents."),
    "all_rounder": ("All-rounder", "Passed checks in 8 different tracks."),
    "root_cause": ("Five whys deep", "Passed a root-cause thinking check."),
    "hours_10": ("Ten hours in", "10 hours of total study time."),
}


# ---------- activity / time ----------
def log_activity() -> None:
    with db.connect() as c:
        c.execute("INSERT INTO activity (ts) VALUES (?)", (db.now(),))


def _timestamps() -> list[datetime]:
    with db.connect() as c:
        rows = c.execute("SELECT ts FROM activity ORDER BY ts").fetchall()
    return [datetime.fromisoformat(r[0]) for r in rows]


def minutes_by_week() -> dict[str, float]:
    out: dict[str, float] = {}
    ts = _timestamps()
    for a, b in zip(ts, ts[1:]):
        gap = (b - a).total_seconds() / 60
        if gap <= ACTIVE_GAP_MIN:
            wk = db.iso_week(b.date())
            out[wk] = out.get(wk, 0) + gap
    return out


def streak(today: date | None = None) -> int:
    """Consecutive ISO weeks (ending this week or last week) with enough study."""
    mins = minutes_by_week()
    d = today or date.today()
    if mins.get(db.iso_week(d), 0) < STREAK_MIN_MINUTES:
        d -= timedelta(weeks=1)  # this week isn't over yet; don't break the streak
    n = 0
    while mins.get(db.iso_week(d), 0) >= STREAK_MIN_MINUTES:
        n += 1
        d -= timedelta(weeks=1)
    return n


# ---------- mastery ----------
def record_check(week: str, track_id: str, module_index: int, score: int, notes: str) -> list[str]:
    score = max(0, min(100, int(score)))
    with db.connect() as c:
        c.execute(
            "INSERT INTO checks (week, track_id, module_index, score, notes, created_at) VALUES (?,?,?,?,?,?)",
            (week, track_id, module_index, score, notes, db.now()),
        )
        row = c.execute("SELECT score FROM mastery WHERE track_id=?", (track_id,)).fetchone()
        old = current_mastery().get(track_id, 50.0) if row else 50.0
        new = 0.6 * old + 0.4 * score
        c.execute(
            "INSERT OR REPLACE INTO mastery (track_id, score, last_practiced, skipped) VALUES (?,?,?,0)",
            (track_id, new, date.today().isoformat()),
        )
    return check_achievements()


def skip_track(track_id: str) -> None:
    """User found it too easy/boring: bump mastery so the planner moves on."""
    m = current_mastery().get(track_id, 50.0)
    with db.connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO mastery (track_id, score, last_practiced, skipped) VALUES (?,?,?,1)",
            (track_id, max(m, 75.0), date.today().isoformat()),
        )


def current_mastery(today: date | None = None) -> dict[str, float]:
    today = today or date.today()
    with db.connect() as c:
        rows = c.execute("SELECT track_id, score, last_practiced FROM mastery").fetchall()
    out = {}
    for tid, score, last in rows:
        weeks = (today - date.fromisoformat(last)).days / 7 if last else 0
        out[tid] = max(0.0, score - DECAY_PER_WEEK * weeks)
    return out


def set_module_status(week: str, idx: int, status: str) -> list[str]:
    with db.connect() as c:
        c.execute("INSERT OR REPLACE INTO module_progress VALUES (?,?,?)", (week, idx, status))
    return check_achievements()


def module_statuses(week: str) -> dict[int, str]:
    with db.connect() as c:
        rows = c.execute("SELECT module_index, status FROM module_progress WHERE week=?", (week,)).fetchall()
    return {r[0]: r[1] for r in rows}


# ---------- achievements ----------
def earned() -> dict[str, str]:
    with db.connect() as c:
        return {r[0]: r[1] for r in c.execute("SELECT id, earned_at FROM achievements")}


def check_achievements() -> list[str]:
    """Award anything newly earned; return the new ids."""
    have = earned()
    with db.connect() as c:
        passed = c.execute("SELECT track_id, score FROM checks WHERE score >= 70").fetchall()
        any_activity = c.execute("SELECT 1 FROM activity LIMIT 1").fetchone()
        any_complete = c.execute("SELECT 1 FROM module_progress WHERE status='complete' LIMIT 1").fetchone()
        perfect = c.execute("SELECT 1 FROM checks WHERE score = 100 LIMIT 1").fetchone()
    s = streak()
    total_hours = sum(minutes_by_week().values()) / 60
    tests = {
        "first_session": bool(any_activity),
        "first_module": bool(any_complete),
        "perfect_check": bool(perfect),
        "streak_3": s >= 3,
        "streak_5": s >= 5,
        "streak_10": s >= 10,
        "ai_explorer": sum(1 for t, _ in passed if t == "ai_agents") >= 5,
        "all_rounder": len({t for t, _ in passed}) >= 8,
        "root_cause": any(t == "root_cause" for t, _ in passed),
        "hours_10": total_hours >= 10,
    }
    new = [k for k, ok in tests.items() if ok and k not in have]
    if new:
        with db.connect() as c:
            c.executemany("INSERT INTO achievements VALUES (?,?)", [(k, db.now()) for k in new])
    return new


def summary(week: str) -> dict:
    """Everything the UI sidebar and the planner need."""
    m = current_mastery()
    return {
        "week": week,
        "streak": streak(),
        "minutes_this_week": round(minutes_by_week().get(week, 0)),
        "mastery": {t.id: round(m[t.id]) for t in TRACKS if t.id in m},
        "weak_tracks": [t for t, v in m.items() if v < WEAK_THRESHOLD],
        "achievements": [
            {"id": k, "name": ACHIEVEMENTS[k][0], "desc": ACHIEVEMENTS[k][1], "earned_at": v}
            for k, v in earned().items() if k in ACHIEVEMENTS
        ],
    }


def planner_context(last_week: str) -> str:
    """Plain-text learner profile handed to the planner bot."""
    m = current_mastery()
    with db.connect() as c:
        skipped = [r[0] for r in c.execute("SELECT track_id FROM mastery WHERE skipped=1")]
        recent = c.execute(
            "SELECT track_id, score, notes FROM checks WHERE week=? ORDER BY id", (last_week,)
        ).fetchall()
    lines = ["Mastery by track (0-100, untested tracks omitted):"]
    lines += [f"- {t}: {round(v)}" for t, v in sorted(m.items(), key=lambda x: x[1])] or ["- (no data yet)"]
    lines.append(f"Tracks marked too easy/boring (move on): {', '.join(skipped) or 'none'}")
    lines.append(f"Checks from {last_week}:")
    lines += [f"- {t}: {s} — {n}" for t, s, n in recent] or ["- (none)"]
    lines.append(f"Current streak: {streak()} weeks")
    return "\n".join(lines)
