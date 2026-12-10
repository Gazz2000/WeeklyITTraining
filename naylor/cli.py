"""Command line: python -m naylor <command>

  serve      run the web app (http://localhost:8000)
  scout      run Scout bot once (stores this week's Change Signals)
  plan       run Planner bot once (builds this week's lesson pack)
  weekly     scout then plan: the scheduled job
  reset-week clear this week's signals, lesson pack, chat and module ticks so you can re-run
             "weekly" (keeps mastery, achievements, streak and teaching notes)
  status     print progress summary
  pack       print the outline of the current lesson pack (add --full for all lecture notes)
  notes      list teaching notes; "notes add <text>" to add one, "notes delete <id>" to remove one
  signals    list Scout's Change Signals for a week (add a week, e.g. 2026-W50, and/or --csv)
"""
import csv
import json
import sys

from . import config, db, progress


def ensure_starter_pack() -> None:
    """Load the hand-written starter pack if no pack exists yet."""
    if db.latest_pack():
        return
    path = config.PACKS_DIR / "starter.json"
    if path.exists():
        pack = json.loads(path.read_text(encoding="utf-8"))
        pack["week"] = db.iso_week()
        db.save_pack(pack["week"], pack)


def show_signals(opts: list[str]) -> None:
    week = next((o for o in opts if not o.startswith("--")), db.iso_week())
    cols = ["kind", "track_id", "title", "trend", "severity", "relevance", "effective_date", "what_changed", "source_url"]
    with db.connect() as c:
        rows = c.execute(
            f"SELECT {', '.join(cols)} FROM signals WHERE week=? ORDER BY relevance DESC, track_id", (week,)
        ).fetchall()
    if "--csv" in opts:
        path = config.DATA_DIR / f"signals-{week}.csv"
        with open(path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig so Excel reads it cleanly
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows([tuple(r) for r in rows])
        print(f"Wrote {len(rows)} signals to {path}")
        return
    print(f"{len(rows)} signals for {week}\n")
    for r in rows:
        print(f"[{r['kind'] or '-'} | {r['track_id']}] {r['title']}  ({r['severity']}, relevance {r['relevance']}/5)")
        if r["trend"]:
            print(f"    Trend: {r['trend']}")
        print(f"    Evidence: {r['what_changed']}")
        print(f"    {r['source_url']}\n")


def show_pack(full: bool = False) -> None:
    latest = db.latest_pack()
    if not latest:
        print("No lesson pack yet.")
        return
    week, p = latest
    print(f"{week}: {p['title']}\n{p['summary']}\n")
    for i, m in enumerate(p["modules"], 1):
        print(f"{i}. {m['title']}  [{m['track_id']} | {m['kind']} | {m['minutes']} min]")
        print(f"   Why: {m['why_it_matters']}")
        for o in m["objectives"]:
            print(f"   - {o}")
        for seg in m["segments"]:
            print(f"   > {seg['heading']}")
            if full:
                print("     " + seg["content_markdown"].replace("\n", "\n     "))
        print(f"   Exercises: {len(m['exercises'])} | Quiz questions: {len(m['quiz'])} | Sources: {len(m['sources'])}\n")
    if p.get("in_brief"):
        print("In brief:")
        for b in p["in_brief"]:
            print(f"   - {b['headline']}: {b['takeaway']}")


def reset_week(opts: list[str]) -> None:
    week = next((o for o in opts if not o.startswith("-")), db.iso_week())
    if "--yes" not in opts:
        answer = input(f"Clear signals, lesson pack, chat and module ticks for {week}? "
                       "Mastery, achievements and teaching notes are kept. [y/N] ")
        if answer.strip().lower() != "y":
            print("Nothing changed.")
            return
    with db.connect() as c:
        counts = {t: c.execute(f"DELETE FROM {t} WHERE week=?", (week,)).rowcount
                  for t in ("signals", "lesson_packs", "conversations", "module_progress")}
    print(f"Cleared {week}: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    print("Next: python -m naylor weekly")


def manage_notes(opts: list[str]) -> None:
    if opts[:1] == ["add"] and len(opts) > 1:
        print(f"Added note {db.add_note(' '.join(opts[1:]))}")
    elif opts[:1] == ["delete"] and len(opts) == 2 and opts[1].isdigit():
        print("Deleted" if db.delete_note(int(opts[1])) else "No note with that id")
    else:
        notes = db.get_notes()
        if not notes:
            print("No teaching notes yet. Correct Naylor in the chat, or: python -m naylor notes add <text>")
        for n in notes:
            print(f"{n['id']:>3}  {n['note']}  ({n['created_at'][:10]})")


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    cmd = args[0] if args else "help"
    db.init()
    if cmd == "serve":
        import uvicorn
        uvicorn.run("naylor.web:app", host="0.0.0.0", port=8000)
    elif cmd == "scout":
        from . import scout
        print(f"Scout stored {scout.run()} new signals for {db.iso_week()}")
    elif cmd == "plan":
        from . import planner
        pack = planner.run()
        print(f"Planner built '{pack.title}' with {len(pack.modules)} modules for {pack.week}")
    elif cmd == "weekly":
        from . import planner, scout
        print(f"Scout stored {scout.run()} new signals")
        pack = planner.run()
        print(f"Planner built '{pack.title}' with {len(pack.modules)} modules for {pack.week}")
    elif cmd == "signals":
        show_signals(args[1:])
    elif cmd == "pack":
        show_pack("--full" in args)
    elif cmd == "notes":
        manage_notes(args[1:])
    elif cmd == "reset-week":
        reset_week(args[1:])
    elif cmd == "status":
        print(json.dumps(progress.summary(db.iso_week()), indent=2))
    else:
        print(__doc__)
    return 0
