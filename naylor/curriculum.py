"""The fixed curriculum backbone. The planner mixes new material into these tracks each week."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Track:
    id: str
    name: str
    fundamentals: list[str] = field(default_factory=list)
    priority: int = 1  # 2 = always gets a slot (AI & agents)


TRACKS: list[Track] = [
    Track("ai_agents", "AI & Agents", [
        "What an LLM is and isn't", "Prompting as specification", "Tool use and agents",
        "Multi-agent patterns", "Evaluating AI output", "AI security & data handling",
    ], priority=2),
    Track("inhouse_support", "In-house support", [
        "Troubleshooting method", "Common Windows faults", "NTFS & share permissions",
        "Managing third-party vendors and SLAs",
    ]),
    Track("coworking", "Effective co-working", [
        "Working with contractors", "Explaining IT risk to employers",
        "Getting the most from colleagues", "Saying no well",
    ]),
    Track("networking", "Networking fundamentals & diagnostics", [
        "OSI/TCP-IP model", "DNS & DHCP", "Subnetting", "Diagnostic ladder (ping, tracert, nslookup, Test-NetConnection)",
    ]),
    Track("documentation", "Practical documentation", [
        "Runbooks", "Network diagrams", "Change records", "Writing for the 3am reader",
    ]),
    Track("webdev", "Web dev & core stacks", [
        "HTML/CSS basics", "JSON & APIs", "HTTP status codes", "Load balancing", "Hosting & DNS for websites",
    ]),
    Track("automation", "Automations", [
        "Power Automate", "Scheduled tasks", "Webhooks", "When not to automate",
    ]),
    Track("domain_admin", "Domain admin", [
        "AD DS basics", "Group Policy", "DNS zones", "Domain registrars & renewals",
    ]),
    Track("m365", "Office 365 / Microsoft 365 admin", [
        "Licensing", "Exchange Online", "SharePoint & OneDrive", "Teams admin", "Message Center & roadmap",
    ]),
    Track("entra", "Entra ID", [
        "Users & groups", "Conditional Access", "MFA & passwordless", "App registrations", "Hybrid identity",
    ]),
    Track("infrastructure", "Directory & infrastructure", [
        "Servers & virtualisation", "Patch management", "Endpoint management (Intune)", "Monitoring",
    ]),
    Track("backup", "Backup principles", [
        "3-2-1-1-0 rule", "RPO/RTO", "Immutable backups", "Restore testing", "M365 backup",
    ]),
    Track("scripting", "Scripting", [
        "PowerShell basics", "PowerShell + Graph", "Python for admins", "Error handling & logging",
    ]),
    Track("root_cause", "End-to-end root cause thinking", [
        "5 Whys", "Fault trees", "Timeline reconstruction", "Blameless post-mortems",
    ]),
    Track("security", "Security essentials", [
        "Phishing & social engineering", "Patching priorities (KEV)", "Least privilege", "Incident response basics",
    ]),
    Track("sap", "SAP fundamentals", [
        "SAP landscape (S/4HANA, ECC, BTP)", "Users, roles & authorisations", "Transports", "Common support issues",
    ]),
]

TRACK_IDS = {t.id for t in TRACKS}


def track(track_id: str) -> Track:
    for t in TRACKS:
        if t.id == track_id:
            return t
    raise KeyError(track_id)


def curriculum_text() -> str:
    """Plain-text summary used inside prompts."""
    lines = []
    for t in TRACKS:
        tag = " [always include]" if t.priority > 1 else ""
        lines.append(f"- {t.id}: {t.name}{tag} — fundamentals: {', '.join(t.fundamentals)}")
    return "\n".join(lines)
