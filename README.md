# WeeklyITTraining

A 2-hour-a-week IT training app built from three AI agents:

| Bot | Runs | Job |
|---|---|---|
| **Scout bot** (`naylor/scout.py`) | Weekly | Searches tech news, vendor changelogs and security advisories; stores structured *Change Signals* |
| **Planner bot** (`naylor/planner.py`) | Weekly, after Scout | Turns signals + your progress into a lesson pack (objectives, lecture notes, diagrams, exercises, quiz) |
| **Naylor bot** (`naylor/tutor.py`) | When you open it | Conversational lecturer: teaches the pack, runs checks, records mastery, adapts |

Progress tracking (`naylor/progress.py`): mastery per track (fades if unpractised; weak tracks get revised next week), weekly streaks, study time, achievements. A hand-written starter pack (`lesson_packs/starter.json`) loads automatically so it works before the first Scout run.

Curriculum tracks are in `naylor/curriculum.py`. AI & Agents always gets a slot.

## Run it locally (Windows PowerShell)

```powershell
git clone https://github.com/Gazz2000/WeeklyITTraining.git
cd WeeklyITTraining
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "sk-ant-..."   # from platform.claude.com, WeeklyITTraining workspace
python -m naylor serve                  # open http://localhost:8000
```

Other commands:

```powershell
python -m naylor weekly   # Scout then Planner (the weekly job)
python -m naylor scout    # Scout only
python -m naylor plan     # Planner only
python -m naylor status   # progress summary
python -m naylor reset-week  # redo this week's content (keeps mastery, achievements, notes)
python -m naylor pack     # outline of this week's lesson pack (--full for the lecture notes)
python -m naylor notes    # teaching notes Naylor has saved from your feedback (notes add/delete too)
python -m naylor signals  # review this week's Change Signals (add --csv for Excel)
pytest -q                 # offline tests, no API calls
```

**Tell it about your environment:** copy `profile.example.md` to `data/profile.md` and fill it in.
Scout and Planner use it to judge relevance. It lives in `data/` (git-ignored) so your real setup never
reaches this public repo.

**How news becomes lessons:** Scout looks for *trends and shifts in practice* ("X is causing Y"), AI
changes, and exploited security issues, not single-company product housekeeping. Only signals rated 4-5
for relevance (`MODULE_MIN_RELEVANCE`) can become modules. Articles are reference material: patches
become lessons on patching practice and the attack family involved; AI releases are compared with what
came before (thoroughness, token cost, speed); trends cover drivers, consequences and what to do.
Everything else goes in a one-line "In brief" list.

**It learns from your feedback:** when you correct Naylor ("that question made no sense without
context"), it saves a *teaching note*. Notes are given to Naylor at the start of every session and to
the Planner when it writes next week's pack. Review or edit them with `python -m naylor notes`.

Data lives in `data/naylor.db` (SQLite, git-ignored). Settings are environment variables; see `.env.example`.

## Cost controls

- Scout runs once a week; `SCOUT_MAX_SEARCHES` caps web searches per run (default 15).
- Models are set per bot (`SCOUT_MODEL`, `PLANNER_MODEL`, `TUTOR_MODEL`), so a cheaper model can be swapped in for one bot without code changes.
- Set a monthly spend limit on the Claude Console workspace.

## Azure

Deployment steps (App Service + weekly scheduled job + Entra ID sign-in) come in Sprint 8.

## Roadmap

- [x] Sprint 0–2: project, curriculum, data model, Naylor bot MVP, Scout + Planner first cut
- [ ] Sprint 3: quiz cards in the UI, weekly history view
- [ ] Sprint 6: more achievements, end-of-week summary card
- [ ] Sprint 8: Azure deployment and schedule
- [ ] Sprint 9: cost report, lesson quality checks
