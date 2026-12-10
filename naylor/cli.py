"""Command line: python -m naylor <command>

  serve      run the web app (http://localhost:8000)
  scout      run Scout bot once (stores this week's Change Signals)
  plan       run Planner bot once (builds this week's lesson pack)
  weekly     scout then plan: the scheduled job
  status     print progress summary
"""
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
    elif cmd == "status":
        print(json.dumps(progress.summary(db.iso_week()), indent=2))
    else:
        print(__doc__)
    return 0
