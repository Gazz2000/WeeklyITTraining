"""Scout bot: searches the web for the week's IT changes and stores structured Change Signals.

Two calls: (1) research with server-side web search, (2) convert the notes into validated
ChangeSignal objects with structured output.
"""
import anthropic

from . import config, db
from .curriculum import TRACK_IDS, curriculum_text
from .schemas import ScoutReport

RESEARCH_PROMPT = """You are Scout bot, the research arm of a weekly IT training programme.

## Who it's for
{environment}

Find the most important changes from the last 7 days (today is {today}) across these tracks:
{curriculum}

Check these news sites first: {news}.
Then vendor and security sources: {vendor}.
Pay particular attention to AI and agents: new models, agent tooling, and above all how IT teams
are changing the way they work with them.
Also look for upcoming or recent conferences and major announcements.

## Filtering
- Prefer primary sources (the vendor's own post, NCSC/CISA advisories). If you found a story on a
  news or aggregator site, find and cite the primary source where one exists.
- Drop rumours, "unconfirmed" or speculative items, consumer gadget news, funding rounds and
  anything with no practical impact on the person above.
- Score relevance against their environment, not general importance:
  5 = they need to act this month; 4 = changes how they should work or what they should know;
  3 = useful awareness; 2 = background only; 1 = not relevant (drop it).

For each item that survives, note: what changed, the effective/release date, which track it
belongs to, severity, relevance and the source URL. Aim for 8-15 items. Write them up as a plain list."""

EXTRACT_PROMPT = """Convert these research notes into Change Signals.
Use only these track ids: {tracks}. Keep only items with a real source URL from the notes and
relevance 2 or higher.

Notes:
{notes}"""


def _progress(event) -> None:
    """Print each search/fetch as it happens so a long run doesn't look hung."""
    if event.type != "content_block_stop":
        return
    block = event.content_block
    if block.type == "server_tool_use":
        args = block.input if isinstance(block.input, dict) else {}
        what = args.get("query") or args.get("url") or ""
        print(f"  {block.name}: {what}", flush=True)


def research(client: anthropic.Anthropic, today: str) -> str:
    tools = [
        {"type": "web_search_20260318", "name": "web_search", "max_uses": config.SCOUT_MAX_SEARCHES},
        {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 10},
    ]
    messages = [{
        "role": "user",
        "content": RESEARCH_PROMPT.format(
            today=today, curriculum=curriculum_text(), environment=config.environment_profile(),
            news=", ".join(config.NEWS_DOMAINS), vendor=", ".join(config.VENDOR_DOMAINS),
        ),
    }]
    kwargs = dict(model=config.SCOUT_MODEL, max_tokens=64000, tools=tools,
                  output_config={"effort": "high"}, **config.fallback_kwargs())
    container = None
    for _ in range(6):  # resume server-side loop on pause_turn, capped
        if container:
            kwargs["container"] = container
        with client.beta.messages.stream(messages=messages, **kwargs) as stream:
            for event in stream:
                _progress(event)
            resp = stream.get_final_message()
        if getattr(resp, "container", None):
            container = resp.container.id
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Scout research was declined: {resp.stop_details}")
    return "\n".join(b.text for b in resp.content if b.type == "text")


def extract(client: anthropic.Anthropic, notes: str) -> ScoutReport:
    resp = client.beta.messages.parse(
        model=config.SCOUT_MODEL,
        max_tokens=16000,
        output_config={"effort": "low"},
        output_format=ScoutReport,
        messages=[{"role": "user", "content": EXTRACT_PROMPT.format(tracks=", ".join(sorted(TRACK_IDS)), notes=notes)}],
        **config.fallback_kwargs(),
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"Scout extraction failed: stop_reason={resp.stop_reason}")
    return resp.parsed_output


def store(report: ScoutReport, week: str) -> int:
    saved = 0
    with db.connect() as c:
        for s in report.signals:
            if s.track_id not in TRACK_IDS:
                continue
            cur = c.execute(
                "INSERT OR IGNORE INTO signals (week, title, what_changed, effective_date, track_id, severity,"
                " relevance, source_title, source_url, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (week, s.title, s.what_changed, s.effective_date, s.track_id, s.severity,
                 s.relevance, s.source_title, s.source_url, db.now()),
            )
            saved += cur.rowcount
    return saved


def run(client: anthropic.Anthropic | None = None) -> int:
    from datetime import date
    client = client or anthropic.Anthropic()
    db.init()
    print("Scout: researching this week's changes (usually 3-10 minutes)...", flush=True)
    notes = research(client, date.today().isoformat())
    print("Scout: structuring findings into Change Signals...", flush=True)
    report = extract(client, notes)
    return store(report, db.iso_week())
