"""Scout bot: searches the web for the week's IT changes and stores structured Change Signals.

Two calls: (1) research with server-side web search, (2) convert the notes into validated
ChangeSignal objects with structured output.
"""
import anthropic

from . import config, db
from .curriculum import TRACK_IDS, curriculum_text
from .schemas import ScoutReport

RESEARCH_PROMPT = """You are Scout bot, the research arm of a weekly IT training programme. Your
question each week is: what is changing in how IT is done, and what is it causing?

## Who it's for
{environment}

## What to look for (last 7 days; today is {today})
Across these tracks:
{curriculum}

1. Trends and shifts in practice (most of your findings): how organisations and IT teams are
   changing the way they work, emerging concepts, adoption patterns, workforce and process
   changes, new risks. Write each one as the trend and its consequence, e.g. "Companies using AI
   agents to run first-round Teams interviews is causing new identity-verification and deepfake
   concerns for IT". Use specific announcements only as evidence for a trend.
2. AI and agents, with particular attention: not "X launched model Y", but what the new
   generation changes: more thorough or accurate, cheaper or more token-efficient, new ways of
   working, how IT teams are actually using them.
3. Security: actively exploited vulnerabilities or attack techniques that affect an environment
   like the one above. Keep the specifics (they are worked examples) but note the attack class
   they belong to.
4. Notable conferences or announcements only if they signal a broader shift.

Start with these sites: {news}.
Vendor and security sources (use to confirm facts): {vendor}.

## Filtering
- Drop single-company product housekeeping: retirements, renames, version bumps, rollouts and
  deprecations, unless they are evidence of a wider trend (then report the trend).
- Drop rumours, "unconfirmed" or speculative items, consumer gadget news and funding rounds.
- Prefer primary or reputable sources; cite the best source you found for each item.
- Score relevance against the environment above: 5 = they need to act or rethink something
  this month; 4 = changes how they should work or think; 3 = useful awareness; 2 = background
  only; 1 = not relevant (drop it).

For each item: kind (trend, security, ai_release or practice), the trend or shift it shows and
what it is causing, the specific evidence, the date, which track it belongs to, severity,
relevance and the source URL. Aim for 8-15 items. Write them up as a plain list."""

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
                "INSERT OR IGNORE INTO signals (week, kind, title, trend, what_changed, effective_date, track_id,"
                " severity, relevance, source_title, source_url, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (week, s.kind, s.title, s.trend, s.what_changed, s.effective_date, s.track_id, s.severity,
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
