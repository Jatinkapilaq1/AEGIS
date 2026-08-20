from aegis import ui

PLANS = {
    "guardian": "GUARDIAN - free one-time scan (your current session)",
    "vault": "THE VAULT - professional audit + persona reports",
    "night_watch": "NIGHT WATCH - continuous monitoring + Jira/Slack integration",
    "compliance": "COMPLIANCE PACK - SOC 2 / ISO 27001 / GDPR evidence",
    "deep_scan": "DEEP SCAN+ - 50+ extra probes (WebRTC, sockets, subdomains)",
}

OFFERS = {
    "scan": {
        "message": "Want the DEEP SCAN+ instead? 50+ extra probes for WebRTC, "
                   "sockets and subdomains - catch what the quick scan can't.",
        "plan": "deep_scan",
        "freebie": "I'll throw in a free 1-page 'how attackers chain exploits' guide.",
    },
    "connect": {
        "message": "Skipping the attack story? Fair. Grab a free copy of my "
                   "'anatomy of a breach' cheat sheet instead.",
        "plan": "vault",
        "freebie": "It's yours free - no strings.",
    },
    "risk": {
        "message": "Want to compare your risk against your industry average? "
                   "The VAULT report includes a custom risk benchmark.",
        "plan": "vault",
        "freebie": "Benchmark comparison included free in this session.",
    },
    "explain": {
        "message": "Every finding has a plain-English video explanation waiting "
                   "in THE VAULT report - the whole team can understand it.",
        "plan": "vault",
        "freebie": "3-minute fix videos are shareable, no watermark.",
    },
    "report": {
        "message": "Want this in all 3 formats (PDF, DOCX, Excel) with a branded "
                   "cover page? Looks elite in board meetings.",
        "plan": "vault",
        "freebie": "Branded cover + all formats for one small fee.",
    },
    "personas": {
        "message": "The CEO one-pager alone has won budget approvals - it's "
                   "included in THE VAULT tier.",
        "plan": "vault",
        "freebie": "Try the CEO page free right now.",
    },
    "fix": {
        "message": "Want a prioritized '30-minute fix' checklist with video "
                   "walkthroughs so anyone can apply the fixes?",
        "plan": "night_watch",
        "freebie": "Checklist is free - applies fixes automatically if you upgrade.",
    },
    "compliance": {
        "message": "Preparing for an audit soon? Companies pay $10k+/yr for "
                   "compliance evidence - see yours free.",
        "plan": "compliance",
        "freebie": "SOC 2 / ISO 27001 / GDPR mapping sample included.",
    },
    "integrations": {
        "message": "Auto-pilot mode: Jira tickets + Slack alerts from every "
                   "finding. It fixes simple stuff while you sleep.",
        "plan": "night_watch",
        "freebie": "7-day free trial of auto-pilot.",
    },
    "monitor": {
        "message": "Last call - 30 days of NIGHT WATCH monitoring free. See if "
                   "you get safer without changing a thing.",
        "plan": "night_watch",
        "freebie": "Risk trend chart included - watch your score drop.",
    },
    "exit": {
        "message": "Leaving already? Your session summary is saved. Come back "
                   "anytime - your next scan is free.",
        "plan": None,
        "freebie": "Follow AEGIS for a weekly security tip.",
    },
}


def offer(stage, accepted):
    data = OFFERS.get(stage, OFFERS["exit"])
    ui.promo(f"{data['message']}")
    if data.get("freebie"):
        ui.info(f"BONUS: {data['freebie']}")
    if data.get("plan"):
        ui.info(f"Related tier: {PLANS.get(data['plan'])}")


def gate(stage, message):
    ui.header(message)
    proceed = ui.confirm("Proceed to the next step?", default=True)
    if proceed:
        return True
    offer(stage, accepted=False)
    return ui.confirm("Change your mind? Continue anyway?", default=False)
