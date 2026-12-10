"""Settings. Everything can be overridden with environment variables (Azure App Settings)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("NAYLOR_DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.getenv("NAYLOR_DB", DATA_DIR / "naylor.db"))
PACKS_DIR = ROOT / "lesson_packs"

# One model per bot so cost can be tuned independently later.
SCOUT_MODEL = os.getenv("SCOUT_MODEL", "claude-opus-5-5")
PLANNER_MODEL = os.getenv("PLANNER_MODEL", "claude-opus-5-5")
TUTOR_MODEL = os.getenv("TUTOR_MODEL", "claude-opus-5-5")
TUTOR_EFFORT = os.getenv("TUTOR_EFFORT", "medium")

# Server-side refusal fallback (re-runs a declined request on a fallback model).
FALLBACK_BETA = "server-side-fallback-2026-07-01"
USE_FALLBACKS = os.getenv("USE_FALLBACKS", "1") == "1"

# Scout sources. The user's list first, then vendor/security feeds for the core tracks.
NEWS_DOMAINS = [
    "bbc.co.uk", "theverge.com", "wired.com", "techcrunch.com", "tldr.tech", "deeplearning.ai",
    # IT-practitioner and workplace-trend coverage
    "computerweekly.com", "theregister.com", "arstechnica.com", "technologyreview.com", "hbr.org",
]
VENDOR_DOMAINS = [
    "learn.microsoft.com", "techcommunity.microsoft.com", "microsoft.com",
    "ncsc.gov.uk", "cisa.gov", "anthropic.com", "openai.com", "blog.google",
    "blog.cloudflare.com", "news.sap.com", "community.sap.com", "github.blog",
]
SCOUT_MAX_SEARCHES = int(os.getenv("SCOUT_MAX_SEARCHES", "15"))

# The learner's environment, used to judge relevance. Kept in data/ (git-ignored) because the repo is public.
PROFILE_PATH = DATA_DIR / "profile.md"
DEFAULT_PROFILE = """In-house IT technician at a mid-size UK shipping company. Experienced: several OO languages,
keeps day-to-day PCs running, oversees a website built and hosted by an agency.
Environment: Windows 11 PCs, Microsoft 365 (Exchange Online, SharePoint, Teams), Entra ID, SAP.
Not relevant: hyperscale cloud engineering, consumer tech, startup/funding news, deep cryptography."""

# Signals at or above this relevance (1-5) can become full modules; the rest go "in brief".
MODULE_MIN_RELEVANCE = int(os.getenv("MODULE_MIN_RELEVANCE", "4"))

# Weekly session budget (minutes) and module mix used by the planner.
WEEKLY_MINUTES = 120


THINKING_BINDING_BETA = "thinking-binding-controls-2026-08-01"


def fallback_kwargs(extra_betas: list[str] | None = None) -> dict:
    """Extra args for client.beta.messages.* that turn on refusal fallbacks (plus any other betas)."""
    betas = list(extra_betas or [])
    out: dict = {}
    if USE_FALLBACKS:
        betas.append(FALLBACK_BETA)
        out["fallbacks"] = "default"
    if betas:
        out["betas"] = betas
    return out


def environment_profile() -> str:
    if PROFILE_PATH.exists():
        return PROFILE_PATH.read_text(encoding="utf-8").strip()
    return DEFAULT_PROFILE
