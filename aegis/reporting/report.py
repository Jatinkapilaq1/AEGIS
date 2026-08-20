"""Professional audit report generation (PDF / DOCX / Excel).

The PDF output is the "golden booklet": a dense, consultancy-grade document
with a branded cover, table of contents, executive summary with figures,
a findings register with doctor-style plain-English explanations, an
evidence-linked attack path with command demonstrations, quantified risk,
grouped compliance mapping, an annotated remediation playbook, configuration
observations and a full appendix (glossary, tools, references).

All body text uses registered TrueType fonts so Unicode (em dashes, bullets)
renders correctly in every PDF viewer instead of the mojibake produced by
reportlab's standard fonts.
"""
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.shared import Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from config import settings

# ---------------------------------------------------------------------------
#  Palette
# ---------------------------------------------------------------------------
BRAND = colors.HexColor("#0B2239")
BRAND_LIGHT = colors.HexColor("#16334F")
BRAND_SOFT = colors.HexColor("#EAF0F6")
ACCENT = colors.HexColor("#C8102E")
GOLD = colors.HexColor("#B8860B")
GREY = colors.HexColor("#5A6672")
LIGHT = colors.HexColor("#F4F7FA")
LINE = colors.HexColor("#D8DEE6")
WHITE = colors.white
DARK = colors.HexColor("#16222E")
CODE_BG = colors.HexColor("#F0F5F3")
CODE_FG = colors.HexColor("#0B3D2E")
SEV_COLORS = {
    "critical": colors.HexColor("#B00020"),
    "high": colors.HexColor("#E53935"),
    "medium": colors.HexColor("#E67E00"),
    "low": colors.HexColor("#B8860B"),
    "info": colors.HexColor("#5A6672"),
}
SEV_HEX = {
    "critical": "#B00020", "high": "#E53935", "medium": "#E67E00",
    "low": "#B8860B", "info": "#5A6672",
}
FRAMEWORK_NAMES = {
    "iso27001": "ISO/IEC 27001", "soc2": "SOC 2", "gdpr": "GDPR",
    "pcidss": "PCI DSS", "nist": "NIST CSF",
}

ENGINE_LABELS = {
    "Nuclei": "Nuclei \u2014 template-driven vulnerability scanner",
    "AEGIS Passive": "AEGIS Passive \u2014 security headers, cookies, TLS & exposure checks",
    "AEGIS DeepScan": "AEGIS DeepScan \u2014 authenticated application probes",
    "AEGIS SourceScan": "AEGIS SourceScan \u2014 static source-code analysis",
    "sqlmap": "sqlmap \u2014 automated SQL injection detection",
    "NVD/CISA": "NVD + CISA KEV feed enrichment",
}

METHODOLOGY = [
    ("httpx probe", "Reachability and HTTP fingerprinting: server software, versions and headers are recorded after following redirects."),
    ("AEGIS Passive", "Security header presence, cookie flags, TLS posture, sensitive-path exposure and content crawling over the in-scope URLs."),
    ("Content discovery", "ffuf word-list brute forcing with auto-calibration plus link extraction from robots.txt, sitemap.xml and page markup."),
    ("Nuclei templates", "Community-maintained signature scans for known vulnerabilities, misconfigurations and exposures."),
    ("sqlmap", "Automated detection and confirmation of SQL injection on parameterized endpoints."),
    ("DeepScan", "Authenticated application-level probes against login-protected lab targets (DVWA-class applications)."),
    ("NVD + CISA KEV", "Version findings enriched against the live National Vulnerability Database and the CISA Known Exploited Vulnerabilities catalog."),
]

SEVERITY_GUIDE = [
    ("Critical", "Remotely exploitable with no credentials; impact is immediate and catastrophic (database takeover, remote code execution, full account compromise). Fix today."),
    ("High", "Exploitable by an unauthenticated attacker or with significant business impact. Prioritize within days."),
    ("Medium", "Requires partial conditions or user interaction, or leaks meaningful information. Address this sprint."),
    ("Low", "Security hygiene gaps that weaken defense in depth. Address in the normal hardening cycle."),
    ("Info", "Observational intelligence. Not a vulnerability, but useful context for the next assessment."),
]

GLOSSARY = [
    ("CVE", "Common Vulnerabilities and Exposures \u2014 a public catalog of known security flaws with a unique identifier."),
    ("CWE", "Common Weakness Enumeration \u2014 a taxonomy of software weakness classes (e.g. CWE-89 for SQL injection)."),
    ("KEV", "CISA's Known Exploited Vulnerabilities catalog \u2014 flaws attackers are actively exploiting right now."),
    ("OWASP Top 10", "The industry-standard ranking of the most critical web application security risks."),
    ("Passive scan", "Non-intrusive checks that read headers, cookies and public pages without sending attack payloads."),
    ("Active scan", "Checks that send crafted payloads to confirm a weakness (SQLi, XSS, command injection)."),
    ("SQL injection", "Injecting SQL through user input to read or change database data."),
    ("XSS", "Cross-site scripting \u2014 injecting script that runs in another user's browser."),
    ("CSRF", "Cross-site request forgery \u2014 forcing a logged-in user to perform an action they did not intend."),
    ("RCE", "Remote code execution \u2014 running commands or code on the server itself."),
    ("LFI", "Local file inclusion \u2014 reading files from the server's filesystem through a vulnerable parameter."),
    ("HSTS", "HTTP Strict Transport Security \u2014 instructs browsers to only ever use HTTPS for a domain."),
    ("CSP", "Content Security Policy \u2014 a header that controls which scripts and resources a page may load."),
    ("TLS", "Transport Layer Security \u2014 the encryption protocol behind HTTPS."),
    ("PII", "Personally Identifiable Information \u2014 data that can identify an individual; protected by GDPR."),
    ("Fuzzing", "Sending many malformed or unexpected inputs to discover weaknesses."),
]


def _base_data(target, fingerprint, findings, attack_path, risk, narrative,
               compliance=None, fixes=None, certificate=None, observations=None,
               engines=None):
    return {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "target": target,
        "final_url": fingerprint.get("final_url", target),
        "title": fingerprint.get("title"),
        "products": fingerprint.get("products", []),
        "findings": findings,
        "attack_path": attack_path,
        "fix_order": attack_path.get("fix_order", []),
        "risk": risk,
        "risk_narrative": narrative,
        "compliance": compliance,
        "fixes": fixes,
        "certificate": certificate,
        "observations": observations or [],
        "engines": engines,
    }


def build(target, fingerprint, findings, attack_path, risk, narrative, fmt="pdf",
          compliance=None, fixes=None, certificate=None, observations=None,
          engines=None):
    data = _base_data(target, fingerprint, findings, attack_path, risk, narrative,
                      compliance, fixes, certificate, observations, engines)
    settings.PATHS["reports"].mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = settings.PATHS["reports"] / f"AEGIS_audit_{stamp}"

    if fmt == "pdf":
        path = f"{stem}.pdf"
        _to_pdf(data, path)
    elif fmt == "docx":
        path = f"{stem}.docx"
        _to_docx(data, path)
    elif fmt == "excel":
        path = f"{stem}.xlsx"
        _to_excel(data, path)
    else:
        raise ValueError(f"Unknown format: {fmt}")
    return path


# ===========================================================================
#  Fonts (TrueType -> correct Unicode in every viewer)
# ===========================================================================
def _font_paths():
    import sys
    if sys.platform == "win32":
        font_dirs = [Path("C:/Windows/Fonts")]
    elif sys.platform == "darwin":
        font_dirs = [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ]
    else:
        font_dirs = [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".local" / "share" / "fonts",
        ]
    candidates = {
        "sans": ["arial.ttf", "DejaVuSans.ttf"],
        "sans_bold": ["arialbd.ttf", "DejaVuSans-Bold.ttf"],
        "sans_italic": ["ariali.ttf", "DejaVuSans-Italic.ttf", "DejaVuSans.ttf"],
        "sans_bolditalic": ["arialbi.ttf", "DejaVuSans-Bold.ttf"],
        "mono": ["consola.ttf", "cour.ttf", "DejaVuSansMono.ttf"],
    }
    found = {}
    for key, names in candidates.items():
        for n in names:
            for d in font_dirs:
                p = d / n
                if p.exists():
                    found[key] = str(p)
                    break
            if key in found:
                break
    if len(found) < 3:
        try:
            import matplotlib
            ttf = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
            for key, n in (("sans", "DejaVuSans.ttf"),
                           ("sans_bold", "DejaVuSans-Bold.ttf"),
                           ("sans_italic", "DejaVuSans-Oblique.ttf"),
                           ("mono", "DejaVuSansMono.ttf")):
                if key not in found and (ttf / n).exists():
                    found[key] = str(ttf / n)
        except Exception:
            pass
    return found


def _styles():
    fonts = _font_paths()
    pdfmetrics.registerFont(TTFont("AXSans", fonts["sans"]))
    pdfmetrics.registerFont(TTFont("AXSans-Bold", fonts["sans_bold"]))
    pdfmetrics.registerFont(TTFont("AXSans-Italic",
                                   fonts.get("sans_italic", fonts["sans"])))
    pdfmetrics.registerFont(TTFont("AXSans-BoldItalic",
                                   fonts.get("sans_bolditalic", fonts["sans_bold"])))
    pdfmetrics.registerFont(TTFont("AXMono", fonts["mono"]))
    pdfmetrics.registerFontFamily(
        "AXSans", normal="AXSans", bold="AXSans-Bold",
        italic="AXSans-Italic", boldItalic="AXSans-BoldItalic")

    S = {}
    def add(name, **kw):
        S[name] = ParagraphStyle(name=name, **kw)

    add("AXKicker", fontName="AXSans-Bold", fontSize=9, textColor=ACCENT,
        spaceAfter=4, leading=12)
    add("AXH", fontName="AXSans-Bold", fontSize=17, textColor=BRAND,
        spaceBefore=14, spaceAfter=6, leading=21)
    add("AXH2", fontName="AXSans-Bold", fontSize=12.5, textColor=BRAND,
        spaceBefore=10, spaceAfter=4, leading=16)
    add("AXH3", fontName="AXSans-Bold", fontSize=10.5, textColor=DARK,
        spaceBefore=8, spaceAfter=3, leading=14)
    add("AXBody", fontName="AXSans", fontSize=9.5, leading=13.8, spaceAfter=4)
    add("AXSmall", fontName="AXSans", fontSize=8, textColor=GREY, leading=11.5, spaceAfter=3)
    add("AXMono", fontName="AXMono", fontSize=8, leading=11, textColor=CODE_FG,
        backColor=CODE_BG, spaceAfter=4)
    add("AXMonoPlain", fontName="AXMono", fontSize=8.5, leading=12.5)
    add("AXBullet", fontName="AXSans", fontSize=9.5, leading=13.8, leftIndent=10,
        bulletIndent=2, spaceAfter=3)
    add("AXTOC", fontName="AXSans", fontSize=10, leading=17, textColor=DARK)
    add("AXTOCNum", fontName="AXSans-Bold", fontSize=10, leading=17, textColor=ACCENT)
    add("AXCoverTitle", fontName="AXSans-Bold", fontSize=34, textColor=WHITE,
        alignment=TA_CENTER, leading=40)
    add("AXCoverSub", fontName="AXSans", fontSize=13, textColor=WHITE,
        alignment=TA_CENTER, leading=19)
    add("AXCoverMeta", fontName="AXSans", fontSize=10, textColor=WHITE, leading=16)
    add("AXCoverMetaK", fontName="AXSans-Bold", fontSize=10, textColor=GOLD, leading=16)
    return S


# ===========================================================================
#  Content enrichment (deterministic, no LLM needed)
# ===========================================================================
DOCTOR_KB = [
    (["hsts", "strict-transport"],
     "HSTS tells browsers: only ever connect to this site over HTTPS. When it is missing, a browser is free to retry the plain-HTTP version.",
     "An attacker on the same network silently redirects the victim to the http:// version of the site (a technique called SSL stripping) and reads or rewrites everything in transit.",
     "Passwords, session tokens and page content can be intercepted. This is a 'medium' hygiene gap because it needs a network position to exploit.",
     "a building with a secure door that quietly swings open whenever someone pulls the handle the wrong way"),
    (["content-security-policy", "csp"],
     "A Content Security Policy is a whitelist of what scripts and content a page may load. Without it, a single injected script can run unfiltered.",
     "A developer mistake or a stored-XSS payload can execute arbitrary JavaScript with the full trust of the page's origin.",
     "Account takeover, session theft, keylogging and drive-by malware. CSP is one of the strongest defenses against XSS.",
     "a nightclub that lets anyone walk in without checking a guest list"),
    (["x-content-type", "mime-sniff", "nosniff"],
     "X-Content-Type-Options: nosniff tells the browser to trust the declared Content-Type and not guess. Missing it allows MIME sniffing.",
     "An attacker uploads HTML disguised as an image; the browser sniffs it as HTML and renders script in your site's origin.",
     "Stored XSS and malware delivery without a validated file-type check.",
     "a document scanner that prints a bank check as whatever file type it decides the paper is"),
    (["x-frame-options", "clickjack", "frame-ancestors", "frame"],
     "The page can be embedded in another site's <iframe>. Without X-Frame-Options or CSP frame-ancestors, an attacker can frame your login form.",
     "The victim loads a malicious page that invisibly overlays your login on top; clicks land on your form while the attacker watches keystrokes (clickjacking).",
     "Credential theft, silent authorization of payments or permission grants.",
     "a transparent pane of glass you can reach through without being seen"),
    (["referrer-policy"],
     "Referrer-Policy controls how much of the previous URL is sent as the Referer header. Missing it leaks full URLs, including tokens and query strings.",
     "An attacker who runs an external link (analytics, ad, image) receives the full URL the victim came from \u2014 including secret parameters.",
     "Session tokens and one-time codes leaking to third parties.",
     "writing your password on a postcard that everyone who handles it can read"),
    (["permissions-policy"],
     "Permissions-Policy limits which browser features (camera, microphone, geolocation) the page and its iframes may use. Missing it is a hardening gap.",
     "A compromised embedded component can request sensitive device access the page never needed.",
     "Device-privacy abuse and expanded attack surface.",
     "leaving every door in the house unlocked 'just in case'"),
    (["cookie", "secure"],
     "The session cookie is sent over plain HTTP as well as HTTPS because it lacks the Secure flag.",
     "An attacker on the network sniffs the cookie on an http:// request and replays it to log in as the victim.",
     "Complete session hijacking and account takeover.",
     "walking around with your office badge visible on the street"),
    (["cookie", "httponly"],
     "The cookie lacks the HttpOnly flag, so JavaScript on the page can read it via document.cookie.",
     "Any single XSS bug becomes instant session theft \u2014 the attacker reads the cookie directly.",
     "Account takeover from one small script injection.",
     "leaving your house key under the mat and telling everyone where it is"),
    (["cookie", "samesite"],
     "The cookie lacks SameSite, so it is sent on cross-site requests, enabling CSRF-style abuse.",
     "A malicious page triggers a request to the target while the victim's browser automatically attaches the cookie.",
     "State-changing actions (password change, money transfer) performed without consent.",
     "an automatic gate that opens for anyone who looks like a guest"),
    (["plain http", "no tls", "http protocol", "cleartext"],
     "The service is served over plain HTTP with no TLS, so all traffic is unencrypted.",
     "Anyone on the path between user and server can read and modify every byte: credentials, tokens, content.",
     "Total interception risk for a live service.",
     "sending a confidential letter through the mail in an unsealed envelope"),
    (["sqli", "sql injection"],
     "User input is concatenated into SQL queries, so a crafted value can change the query's meaning.",
     "The attacker submits ' OR '1'='1 or a UNION payload to read the database, or stacked queries to modify it.",
     "Full database read/write \u2014 customer data, hashes, credit cards; in some cases command execution.",
     "asking a stranger to read out your bank balance from your screen, unredacted"),
    (["xss", "cross-site"],
     "User input is reflected or stored and rendered without encoding, allowing script injection.",
     "The attacker crafts a URL that echoes <script>alert(...)</script>; any user who opens it runs the attacker's code in the app's origin.",
     "Session theft, account takeover, malware drops, phishing from your own domain.",
     "letting visitors type whatever they want onto the shop's front window"),
    (["command", "rce", "execution", "command injection"],
     "User input reaches an operating-system shell, so a payload can execute commands on the server.",
     "The attacker appends ; whoami, | id or a reverse-shell payload to a parameter that ends up in a system() call.",
     "Complete server compromise, lateral movement into the internal network.",
     "giving a visitor the keys to the server room to 'look around'"),
    (["file inclusion", "lfi", "path traversal", "phpinfo"],
     "A parameter reads a file from disk without validation, so ../ traversal reaches files outside the web root.",
     "The attacker requests /vulnerabilities/fi/?page=../../../../etc/passwd or phpinfo.php to read system and configuration files.",
     "Disclosure of source code, credentials, configs and OS files.",
     "a library where you can wander into the archive and photocopy anything"),
    (["brute", "brute-force", "weak-credentials"],
     "The login endpoint has no lockout or rate limiting, so attackers can guess credentials endlessly.",
     "The attacker tries thousands of username/password combinations (dictionary attack) until one succeeds.",
     "Account compromise via weak or reused passwords.",
     "a door whose lock lets you try a million keys without stopping"),
    (["git", "exposure", "source"],
     "Sensitive files such as .git metadata, backups or config are reachable from the web root.",
     "The attacker downloads .git/config or the .git pack files and rebuilds the application's source code and secrets.",
     "Source-code theft, hardcoded secrets, a roadmap for further attacks.",
     "posting your server's blueprints on the office bulletin board"),
    (["backup", "env", "wp-config", "xmlrpc", "directory listing", "phpinfo"],
     "A sensitive path is publicly reachable: backups, environment files or directory listings.",
     "The attacker downloads backup.zip or reads .env to harvest database credentials and API keys.",
     "Credential disclosure and easy lateral movement.",
     "leaving your filing cabinet in the lobby"),
    (["security.txt", "security-contacts"],
     "A security.txt file is present, which is good practice: it tells researchers how to report flaws responsibly.",
     "This is a positive signal \u2014 it reduces the risk of uncoordinated disclosure.",
     "Improved coordination with the security community.",
     "putting a 'please knock before entering' sign on your door"),
    (["outdated", "cve", "kev", "version"],
     "A known-vulnerable version of a component is running. Patches exist.",
     "The attacker matches the version to public CVEs and uses an existing exploit kit \u2014 sometimes within minutes.",
     "Known-exploited vulnerabilities are the #1 entry point in real breaches.",
     "running old firmware on a lock that has a published master key"),
]
CMD_WHY = [
    ("grep -rniE", "Searches your entire source tree for the dangerous pattern so you can fix every call site \u2014 not just the one the scanner found."),
    ("git grep", "The same search, but git-aware: it only matches tracked files and respects .gitignore, so results are clean and reproducible."),
    ("curl -I", "Sends a HEAD request and prints only the response headers \u2014 the fastest way to see what a server publicly advertises."),
    ("curl -s -X POST", "Issues a real HTTP POST with a payload and prints the status code, so you can observe the server's behavior directly."),
    ("curl -s -o /dev/null -w", "Fetches a URL but discards the body, printing only the HTTP status code \u2014 a quick reachability check for sensitive paths."),
    ("-w '%{http_code}'", "Formats curl's output to show only the HTTP response code, making automation-friendly, unambiguous checks."),
    ("sqlmap", "An automated SQL injection tool that tests parameters, fingerprints the database and can confirm a blind or error-based injection."),
    ("nmap --script ssl-enum-ciphers", "Enumerates the TLS versions and cipher suites a server supports, exposing weak crypto configuration."),
    ("php -r", "Runs a one-line PHP script without a web request \u2014 handy for reading a live PHP setting like disable_functions."),
    ("ini_get(", "Reads a PHP runtime setting to confirm whether dangerous functions are disabled."),
    ("passwd", "Changes a user's password interactively \u2014 the direct fix for default or compromised credentials."),
    ("npm update --save", "Updates project dependencies and records the new versions, closing known-vulnerable packages."),
    ("pip install --upgrade -r", "Upgrades all Python dependencies listed in requirements.txt to current versions."),
    ("apt-get update && apt-get upgrade", "Refreshes the package index and applies all pending OS-level security patches."),
    ("echo 'see report for details'", "A placeholder \u2014 replace it with the specific command from the finding's vendor advisory."),
    ("taskkill", "Forcibly stops a Windows process \u2014 used here only to halt misconfigured services before applying a fix."),
    ("sc config", "Changes a Windows service's startup type, e.g. disabling a service that should not run."),
    ("whoami", "Prints the current user \u2014 in a real test, an attacker runs this first to confirm what privileges they gained."),
    ("reboot", "Restarts the server so configuration changes and patches take effect cleanly."),
]


def _find_doctor(finding):
    hay = " ".join([finding.get("name") or "",
                    finding.get("template_id") or "",
                    " ".join(finding.get("tags") or []),
                    finding.get("info") or ""]).lower()
    best, best_len = None, 0
    for keys, plain, attacker, impact, metaphor in DOCTOR_KB:
        if all(k in hay for k in keys):
            if len(keys) > best_len:
                best = (plain, attacker, impact, metaphor)
                best_len = len(keys)
    return best


def _cwe(finding):
    hay = " ".join([finding.get("name") or "",
                    " ".join(finding.get("tags") or []),
                    finding.get("info") or ""]).lower()
    table = [
        (["sqli", "sql injection"], "CWE-89", "SQL Injection"),
        (["xss", "cross-site"], "CWE-79", "Cross-site Scripting"),
        (["command", "rce"], "CWE-78", "OS Command Injection"),
        (["file inclusion", "lfi", "path traversal"], "CWE-98", "Improper Control of Filename"),
        (["brute"], "CWE-307", "Improper Restriction of Excessive Authentication Attempts"),
        (["cookie", "secure"], "CWE-614", "Sensitive Cookie Without Secure Flag"),
        (["cookie", "httponly"], "CWE-1004", "Sensitive Cookie Without HttpOnly"),
        (["cookie", "samesite"], "CWE-1275", "Sensitive Cookie with Improper SameSite"),
        (["hsts"], "CWE-319", "Cleartext Transmission of Sensitive Information"),
        (["frame", "clickjack"], "CWE-1021", "Improper Restriction of Rendered UI Layers"),
        (["x-content-type", "mime"], "CWE-16", "Configuration"),
        (["git", "exposure", "backup", "env", "wp-config"], "CWE-538", "Insertion of Sensitive Information"),
        (["tls", "plain http", "no tls"], "CWE-319", "Cleartext Transmission of Sensitive Information"),
    ]
    for keys, cwe, name in table:
        if all(k in hay for k in keys):
            return cwe, name
    return None, None


def _cmd_why(cmd):
    for frag, why in CMD_WHY:
        if frag in cmd:
            return why
    return None


def _derive_observations(data):
    obs = list(data.get("observations") or [])
    if obs:
        return obs
    seen = set()
    out = []
    for f in data.get("findings") or []:
        name = f.get("name", "")
        sev = str(f.get("severity", "")).lower()
        if sev != "info" or name in seen:
            continue
        seen.add(name)
        sig = {
            "Missing HSTS": "HSTS not advertised on plain HTTP transport",
            "Missing Content-Security-Policy": "No Content-Security-Policy header set",
            "Missing X-Content-Type-Options": "X-Content-Type-Options not set",
            "Missing X-Frame-Options": "Clickjacking protections not declared",
            "Missing Referrer-Policy": "Referrer-Policy not set",
            "Missing Permissions-Policy": "Permissions-Policy not set",
        }
        for k, v in sig.items():
            if k in name:
                out.append(v)
                break
    if not out:
        out.append("No configuration observations recorded.")
    return out[:40]


def _severity_label(sev):
    return {
        "critical": "CRITICAL", "high": "HIGH", "medium": "MEDIUM",
        "low": "LOW", "info": "INFO",
    }.get(str(sev).lower(), str(sev).upper())


# ===========================================================================
#  PDF
# ===========================================================================
def _esc(text):
    return str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _severity_chart(data, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    sev = {k: 0 for k in ("critical", "high", "medium", "low", "info")}
    for f in data["findings"]:
        sev[f.get("severity", "info")] = sev.get(f.get("severity", "info"), 0) + 1
    order = ["critical", "high", "medium", "low", "info"]
    values = [sev[k] for k in order]
    cols = ["#B00020", "#E53935", "#E67E00", "#B8860B", "#90A4AE"]
    fig, ax = plt.subplots(figsize=(6.4, 2.2), dpi=170)
    bars = ax.bar(order, values, color=cols, edgecolor="white", linewidth=1.4,
                  width=0.62)
    for b, v in zip(bars, values):
        if v:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.04, str(v),
                    ha="center", fontsize=10, fontweight="bold", color="#263238")
    ax.set_ylim(0, max(max(values), 1) * 1.28)
    ax.set_ylabel("Findings", fontsize=9)
    ax.set_title("Verified findings by severity", fontsize=10.5,
                 fontweight="bold", color="#0B2239")
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(labelsize=9)
    fig.tight_layout()
    fig.savefig(path, format="png", transparent=True)
    plt.close(fig)


def _tstyle(bg=BRAND):
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), bg),
        ("TEXTCOLOR", (0, 0), (-1, 0), WHITE),
        ("FONTNAME", (0, 0), (-1, 0), "AXSans-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, LIGHT]),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ])


def _callout(elements, S, title, body, bg=CODE_BG, accent=ACCENT, title_color=DARK):
    inner = [
        [Paragraph(f"<b>{_esc(title)}</b>", ParagraphStyle(
            "cb", parent=S["AXBody"], textColor=title_color, spaceAfter=2))],
        [Paragraph(body, S["AXBody"])],
    ]
    t = Table(inner, colWidths=[A4[0] - 44 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 2.5, accent),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.append(t)
    elements.append(Spacer(1, 4 * mm))


def _cover(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(BRAND)
    canvas.rect(0, 0, A4[0], A4[1], fill=1, stroke=0)
    canvas.setFillColor(ACCENT)
    canvas.rect(0, A4[1] - 7 * mm, A4[0], 7 * mm, fill=1, stroke=0)
    canvas.setFillColor(colors.HexColor("#1C4566"))
    canvas.rect(0, 0, A4[0], 12 * mm, fill=1, stroke=0)
    canvas.restoreState()


def _header_footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(BRAND)
    canvas.rect(0, A4[1] - 6 * mm, A4[0], 6 * mm, fill=1, stroke=0)
    canvas.setFillColor(GOLD)
    canvas.rect(0, A4[1] - 6 * mm, 40 * mm, 6 * mm, fill=1, stroke=0)
    canvas.setFont("AXSans", 7.5)
    canvas.setFillColor(WHITE)
    canvas.drawString(12 * mm, A4[1] - 4.2 * mm, "AEGIS SECURITY AUDIT")
    canvas.setFillColor(GREY)
    canvas.drawString(12 * mm, 11 * mm, "AEGIS Security Audit  |  Confidential \u2014 authorized testing only")
    canvas.drawRightString(A4[0] - 12 * mm, 11 * mm, f"Page {doc.page}")
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(0.5)
    canvas.line(12 * mm, 13.5 * mm, A4[0] - 12 * mm, 13.5 * mm)
    canvas.restoreState()


def _section(elements, S, number, title, intro=None):
    elements.append(KeepTogether([
        Paragraph(f"{number}&nbsp;&nbsp;{_esc(title)}", S["AXH"]),
        Spacer(1, 1 * mm),
    ]))
    if intro:
        elements.append(Paragraph(intro, S["AXSmall"]))
        elements.append(Spacer(1, 2 * mm))


def _toc_row(elements, S, num, title):
    dot = "." * 60
    t = Table([[Paragraph(f"<font color='#C8102E'><b>{num}</b></font>", S["AXTOCNum"])],
               [Paragraph(_esc(title), S["AXTOC"])],
               [Paragraph(f"<font color='#5A6672'>{dot}</font>", S["AXSmall"])]],
              colWidths=[12 * mm, 95 * mm, 55 * mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    elements.append(t)


def _to_pdf(data, path):
    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title="AEGIS Security Audit", author="AEGIS AI Security Agent")
    S = _styles()
    elements = []

    chart_path = settings.SCAN_WORKDIR / "severity_chart.png"
    has_chart = False
    try:
        _severity_chart(data, chart_path)
        has_chart = chart_path.exists()
    except Exception:
        has_chart = False

    # ---------------- cover ----------------
    elements.append(Spacer(1, 52 * mm))
    elements.append(Paragraph("AEGIS", S["AXCoverTitle"]))
    elements.append(Spacer(1, 2 * mm))
    elements.append(Paragraph("AI Security Audit Report", S["AXCoverSub"]))
    elements.append(Spacer(1, 4 * mm))
    elements.append(Paragraph(
        f"<font color='#B8860B'><b>CONFIDENTIAL</b></font>  |  "
        f"<font color='#B8C4D0'>Authorized testing only</font>", S["AXCoverSub"]))
    elements.append(Spacer(1, 26 * mm))

    risk = data["risk"]
    sev_counts = {}
    for f in data["findings"]:
        sev_counts[f.get("severity", "info")] = sev_counts.get(f.get("severity", "info"), 0) + 1
    chips = "    ".join(
        f"<font color='{SEV_HEX.get(k, '#5A6672')}'><b>{sev_counts[k]}</b></font>"
        f"<font color='#B8C4D0'> {k}</font>"
        for k in ("critical", "high", "medium", "low", "info") if sev_counts.get(k))

    cover_rows = [
        [Paragraph("TARGET", S["AXCoverMetaK"]),
         Paragraph(f"<font color='white'><b>{_esc(data['target'])}</b></font>", S["AXCoverMeta"])],
        [Paragraph("ASSESSED ON", S["AXCoverMetaK"]),
         Paragraph(_esc(data["generated"]), S["AXCoverMeta"])],
        [Paragraph("FINAL URL", S["AXCoverMetaK"]),
         Paragraph(_esc(data.get("final_url") or data["target"]), S["AXCoverMeta"])],
        [Paragraph("RISK SCORE", S["AXCoverMetaK"]),
         Paragraph(f"<font color='white'><b>{risk.get('score', 0)} / 100</b></font>  "
                   f"<font color='#B8C4D0'>({risk.get('probability', 0)}% breach prob. / 12 mo)</font>",
                   S["AXCoverMeta"])],
        [Paragraph("FINDINGS", S["AXCoverMetaK"]),
         Paragraph(f"<font color='white'><b>{len(data['findings'])}</b></font>  "
                   f"<font color='#B8C4D0'>{chips}</font>", S["AXCoverMeta"])],
    ]
    ct = Table(cover_rows, colWidths=[46 * mm, 110 * mm])
    ct.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#12324F")),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, colors.HexColor("#2A4E72")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elements.append(ct)
    elements.append(Spacer(1, 10 * mm))
    elements.append(Paragraph(
        "Prepared by the AEGIS AI security agent. All findings in this report were "
        "produced by live scanning engines; the AI layer only interprets the evidence.",
        ParagraphStyle("cf", parent=S["AXCoverMeta"], textColor=colors.HexColor("#8FA3B8"))))
    elements.append(PageBreak())

    # ---------------- table of contents ----------------
    _section(elements, S, "\u21b3", "Table of contents", None)
    for num, title in [
        ("1", "Executive summary"), ("2", "Assessment scope & methodology"),
        ("3", "Technology profile"), ("4", "Findings register"),
        ("5", "Attack path analysis"), ("6", "Risk analysis"),
        ("7", "Compliance mapping"), ("8", "Remediation playbook"),
        ("9", "Configuration observations"), ("10", "Appendix"),
    ]:
        _toc_row(elements, S, num, title)
    elements.append(Spacer(1, 8 * mm))
    elements.append(Paragraph(
        "<b>How to read this report.</b> Section 4 lists every verified finding. "
        "Each one is explained in plain English (the doctor layer), shows the evidence "
        "AEGIS collected, and points to the exact remediation commands in Section 8. "
        "Section 5 chains the findings into the attack path an adversary would follow. "
        "If you only read one thing, read the executive summary on the next page.",
        S["AXSmall"]))
    elements.append(PageBreak())

    # ---------------- 1. executive summary ----------------
    _section(elements, S, "1", "Executive summary")
    rows = [
        ["Risk score", f"{risk.get('score', 0)} / 100"],
        ["Breach probability (12 months)", f"{risk.get('probability', 0)}%"],
        ["Expected financial loss", f"${risk.get('expected_loss', 0):,}"],
        ["Assumed business value", f"${risk.get('base', 0):,}"],
        ["Verified findings", str(len(data["findings"]))],
        ["Assessment confidence", f"{risk.get('confidence', 'n/a')}"],
    ]
    t = Table([["Metric", "Value"]] + rows, colWidths=[80 * mm, 70 * mm])
    t.setStyle(_tstyle())
    for i in range(1, len(rows) + 1):
        t.setStyle(TableStyle([("FONTNAME", (1, i), (1, i), "AXSans-Bold")]))
    elements.append(t)
    if has_chart:
        elements.append(Spacer(1, 5 * mm))
        elements.append(Image(chart_path, width=150 * mm, height=52 * mm))

    elements.append(Paragraph("1.1  Interpretation", S["AXH2"]))
    elements.append(Paragraph(data["risk_narrative"], S["AXBody"]))

    if data["findings"]:
        elements.append(Paragraph("1.2  Highest-priority findings", S["AXH2"]))
        top = sorted(data["findings"], key=lambda f: {"critical": 0, "high": 1,
                     "medium": 2, "low": 3, "info": 4}.get(f.get("severity"), 5))[:5]
        for f in top:
            sev = f.get("severity", "info")
            col = SEV_HEX.get(sev, "#5A6672")
            elements.append(Paragraph(
                f"<bullet>&bull;</bullet>"
                f"<font color='{col}'><b>{_severity_label(sev)}</b></font>  "
                f"{_esc(f.get('name') or f.get('template_id') or 'Finding')} \u2014 "
                f"<font color='#5A6672'>{_esc(f.get('matched_at') or '')}</font>",
                ParagraphStyle("hl", parent=S["AXBody"], leftIndent=8, bulletIndent=0)))
    elements.append(PageBreak())

    # ---------------- 2. scope & methodology ----------------
    _section(elements, S, "2", "Assessment scope & methodology")
    elements.append(Paragraph(
        f"Target: <b>{_esc(data['target'])}</b>  (final URL: {_esc(data.get('final_url') or 'n/a')}).",
        S["AXBody"]))
    elements.append(Paragraph(
        f"Assessment started and reported on {_esc(data['generated'])}. "
        f"AEGIS performed the scan locally using the multi-engine pipeline below. "
        f"Every finding was confirmed by a live engine; nothing in this report is "
        f"generated from training memory.", S["AXBody"]))
    elements.append(Spacer(1, 2 * mm))

    elements.append(Paragraph("2.1  Engines executed", S["AXH2"]))
    statuses = data.get("engines") or {}
    completed = {k for k, v in statuses.items() if v == "completed"}
    skipped = {k: v for k, v in statuses.items() if v != "completed"}
    engines = sorted({f.get("source") for f in data["findings"]} | {"AEGIS Passive"} | completed)
    mrows = [["Engine", "Purpose in this assessment"]]
    for eng in engines:
        purpose = "; ".join(p for e, p in METHODOLOGY if e.lower() in eng.lower())
        mrows.append([eng, purpose or "Contributed evidence to the findings set."])
    mt = Table(mrows, colWidths=[45 * mm, 125 * mm])
    mt.setStyle(_tstyle())
    elements.append(mt)
    if skipped:
        elements.append(Spacer(1, 3 * mm))
        notes = []
        for eng, status in sorted(skipped.items()):
            if status == "unavailable":
                notes.append(f"{eng}: engine binary unavailable - this scan phase did not run.")
            elif status == "not-applicable":
                notes.append(f"{eng}: no in-scope input to process in this assessment.")
            else:
                notes.append(f"{eng}: failed to complete - no evidence from it.")
        _callout(elements, S, "Engines not executed",
                 " ".join(notes), accent=ACCENT, title_color=DARK)
    elements.append(Spacer(1, 4 * mm))

    elements.append(Paragraph("2.2  Scope notes", S["AXH2"]))
    for note in [
        "Testing was limited to the supplied target and URLs discovered within it.",
        "DeepScan authentication probes only run against lab-class targets such as DVWA; production targets are scanned passively.",
        "This report is intended for the system owner or an authorized tester. Do not reuse it as authorization to test any other system.",
    ]:
        elements.append(Paragraph(f"<bullet>&bull;</bullet> {_esc(note)}",
                                  ParagraphStyle("sc", parent=S["AXBody"],
                                                 leftIndent=8, bulletIndent=0)))

    # ---------------- 3. technology profile ----------------
    _section(elements, S, "3", "Technology profile")
    if data["products"]:
        rows = [["Product", "Version", "Evidence"]]
        for p in data["products"]:
            rows.append([p["product"], p.get("version") or "unknown",
                         _esc(p.get("evidence") or "")])
        t = Table(rows, colWidths=[45 * mm, 30 * mm, 95 * mm])
        t.setStyle(_tstyle())
        elements.append(t)
    else:
        elements.append(Paragraph("No specific products were fingerprinted.", S["AXBody"]))
    if data.get("title"):
        elements.append(Paragraph(
            f"Page title: <i>{_esc(data['title'])}</i>", S["AXBody"]))
    if data.get("observations"):
        elements.append(Paragraph("3.1  Server observations", S["AXH2"]))
        for o in data["observations"][:8]:
            elements.append(Paragraph(f"<bullet>&bull;</bullet> {_esc(o)}",
                                      ParagraphStyle("ob", parent=S["AXBody"],
                                                     leftIndent=8, bulletIndent=0)))

    # ---------------- 4. findings register ----------------
    _section(elements, S, "4", "Findings register")
    if not data["findings"]:
        elements.append(Paragraph(
            "No vulnerabilities were verified during this assessment. "
            "Sections 5, 7 and 8 therefore contain no attack path, compliance "
            "exceptions or remediation tasks.", S["AXBody"]))
    else:
        elements.append(Paragraph(
            f"{len(data['findings'])} findings were verified. Each finding below states "
            f"the severity, the location, the evidence AEGIS collected, and a "
            f"plain-English explanation of what it means and why it matters.",
            S["AXSmall"]))
        elements.append(Spacer(1, 2 * mm))
        rows = [["#", "Severity", "Finding", "Location", "Source"]]
        for i, f in enumerate(data["findings"], 1):
            rows.append([
                str(i), _severity_label(f.get("severity", "info")),
                (f.get("name") or f.get("template_id") or "")[:68],
                (f.get("matched_at") or "")[:52], f.get("source", "AEGIS"),
            ])
        t = Table(rows, colWidths=[9 * mm, 20 * mm, 58 * mm, 52 * mm, 31 * mm],
                  repeatRows=1)
        t.setStyle(_tstyle())
        for i, f in enumerate(data["findings"], 1):
            color = SEV_COLORS.get(f.get("severity", "info"), GREY)
            t.setStyle(TableStyle([("TEXTCOLOR", (1, i), (1, i), color),
                                   ("FONTNAME", (1, i), (1, i), "AXSans-Bold")]))
        elements.append(t)
        elements.append(Spacer(1, 6 * mm))

        for i, f in enumerate(data["findings"], 1):
            sev = f.get("severity", "info")
            color = SEV_HEX.get(sev, "#5A6672")
            title = f.get("name") or f.get("template_id") or "Finding"
            head = [Paragraph(f"<font color='{color}'>{_severity_label(sev)}</font>"
                              f"&nbsp;&nbsp;<b>{_esc(title)}</b>",
                              ParagraphStyle("fh", parent=S["AXH2"],
                                             spaceBefore=8, spaceAfter=3))]
            t = Table([head], colWidths=[170 * mm])
            t.setStyle(TableStyle([
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, color),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]))
            elements.append(t)
            meta = f"Source: <b>{_esc(f.get('source', 'AEGIS'))}</b>"
            if f.get("exploited"):
                meta += "  |  <font color='#B00020'><b>Exploited during testing</b></font>"
            elements.append(Paragraph(meta, S["AXSmall"]))
            elements.append(Paragraph(
                f"Location: <font face='AXMono' color='#0B3D2E'>{_esc(f.get('matched_at') or 'n/a')}</font>",
                S["AXSmall"]))

            elements.append(Paragraph("What was found", S["AXH3"]))
            elements.append(Paragraph(_esc(f.get("info") or "No description provided."),
                                      S["AXBody"]))

            doctor = _find_doctor(f)
            if doctor:
                plain, attacker, impact, metaphor = doctor
                elements.append(Paragraph("Doctor's note \u2014 in plain English", S["AXH3"]))
                elements.append(Paragraph(plain, S["AXBody"]))
                _callout(elements, S, "What an attacker does with it", attacker,
                         bg=colors.HexColor("#FDECEA"), accent=ACCENT)
                _callout(elements, S, "Impact if exploited", impact,
                         bg=BRAND_SOFT, accent=BRAND)
                elements.append(Paragraph(
                    f"<i>Think of it like: {_esc(metaphor)}.</i>", S["AXSmall"]))
                elements.append(Spacer(1, 2 * mm))

            if f.get("evidence"):
                elements.append(Paragraph("Verification & evidence", S["AXH3"]))
                ev = str(f["evidence"])[:700]
                elements.append(Paragraph(_esc(ev), S["AXMono"]))

            cwe, cwe_name = _cwe(f)
            tags = ", ".join((f.get("tags") or [])[:10])
            refs = []
            if cwe:
                refs.append(f"<a color='#0B2239'><b>{cwe}</b></a> ({_esc(cwe_name)})")
            refs.append("OWASP Top 10")
            elements.append(Paragraph(
                f"References: {', '.join(refs)}"
                + (f"  |  Tags: <font color='#5A6672'>{_esc(tags)}</font>" if tags else ""),
                S["AXSmall"]))
            elements.append(Spacer(1, 4 * mm))

    elements.append(PageBreak())

    # ---------------- 5. attack path ----------------
    _section(elements, S, "5", "Attack path analysis")
    ap = data["attack_path"]
    if ap.get("narrative"):
        elements.append(Paragraph(_esc(ap["narrative"]), S["AXBody"]))
        elements.append(Spacer(1, 3 * mm))
    steps = ap.get("steps") or []
    if steps:
        for i, s in enumerate(steps, 1):
            parts = [[Paragraph(f"STEP {i}", S["AXKicker"]),
                      Paragraph(f"<b>{_esc(s.get('title') or '')}</b>",
                                ParagraphStyle("st", parent=S["AXH2"],
                                               spaceBefore=0, spaceAfter=3))]]
            rows = []
            for label, val in (("Attacker action", s.get("action")),
                               ("Tool / technique", s.get("tool")),
                               ("Why it works", s.get("why")),
                               ("Impact", s.get("impact")),
                               ("Remediation", s.get("fix"))):
                if val:
                    rows.append([Paragraph(f"<b>{label}</b>", S["AXSmall"]),
                                 Paragraph(_esc(val), S["AXBody"])])
            if rows:
                r = Table(rows, colWidths=[30 * mm, 140 * mm])
                r.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (0, -1), LIGHT),
                    ("GRID", (0, 0), (-1, -1), 0.4, LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ]))
                parts.append([r])
            if s.get("example"):
                parts.append([Paragraph("Demonstration (how the attacker does it):", S["AXSmall"]),
                              Paragraph(_esc(str(s["example"])[:650]), S["AXMono"])])
            wrap = Table(parts, colWidths=[170 * mm])
            wrap.setStyle(TableStyle([
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("BACKGROUND", (0, 0), (-1, -1), WHITE),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]))
            elements.append(wrap)
            elements.append(Spacer(1, 4 * mm))
    else:
        elements.append(Paragraph(
            "No attack path could be built because the assessment verified no "
            "exploitable weaknesses.", S["AXBody"]))
    if data.get("fix_order"):
        elements.append(Paragraph("Fix order (recommended sequence)", S["AXH2"]))
        for i, step in enumerate(data["fix_order"], 1):
            elements.append(Paragraph(f"{i}. {_esc(step)}", S["AXBody"]))

    # ---------------- 6. risk analysis ----------------
    _section(elements, S, "6", "Risk analysis")
    sb = risk.get("severity_breakdown") or {}
    rows = [["Severity", "Count"]]
    for k in ("critical", "high", "medium", "low", "info"):
        rows.append([k, str(sb.get(k, 0))])
    t = Table(rows, colWidths=[85 * mm, 85 * mm])
    t.setStyle(_tstyle())
    for i, k in enumerate(("critical", "high", "medium", "low", "info"), 1):
        color = SEV_COLORS.get(k, GREY)
        t.setStyle(TableStyle([("TEXTCOLOR", (0, i), (0, i), color),
                               ("FONTNAME", (0, i), (0, i), "AXSans-Bold")]))
    elements.append(t)
    elements.append(Spacer(1, 5 * mm))

    elements.append(Paragraph("6.1  How the score is derived", S["AXH2"]))
    elements.append(Paragraph(
        "AEGIS scores the finding set on three axes: likelihood (how reachable and "
        "exploitable each weakness is), impact (what an attacker gains, mapped to a "
        "monetary value for your assumed business value), and exposure (whether the "
        "weakness is internet-facing, credential-free or known-exploited). The result "
        "is normalized to a 0-100 score and a 12-month breach probability.",
        S["AXBody"]))

    if risk.get("drivers"):
        elements.append(Paragraph("6.2  Top risk drivers", S["AXH2"]))
        rows = [["#", "Finding", "Severity", "Weight"]]
        for i, d in enumerate(risk["drivers"], 1):
            sev = d.get("severity", "")
            rows.append([str(i), _esc(d.get("name", "")),
                         f"<font color='{SEV_HEX.get(sev, '#5A6672')}'><b>{_esc(sev)}</b></font>",
                         f"{d.get('weight_pct', 0)}%"])
        t = Table(rows, colWidths=[10 * mm, 96 * mm, 32 * mm, 32 * mm])
        t.setStyle(_tstyle())
        elements.append(t)

    if risk.get("top_risks"):
        elements.append(Paragraph(
            "Highest-severity findings: " + ", ".join(
                f"<font color='#0B2239'><b>{_esc(r)}</b></font>" for r in risk["top_risks"]),
            S["AXBody"]))
    if data.get("risk_narrative"):
        _callout(elements, S, "Risk narrative", data["risk_narrative"],
                 bg=BRAND_SOFT, accent=BRAND)

    # ---------------- 7. compliance ----------------
    _section(elements, S, "7", "Compliance mapping")
    comp = data.get("compliance")
    if comp:
        groups = {}
        for m in comp:
            fname = m["finding"].get("name") or m["finding"].get("template_id") or ""
            for c in m["controls"]:
                fw = c.get("framework", "other")
                groups.setdefault(fw, []).append(
                    (fname, c.get("control_id", ""), c.get("control_name", ""),
                     c.get("status", "")))
        for fw, items in groups.items():
            label = FRAMEWORK_NAMES.get(str(fw).lower(), str(fw).upper())
            rows = [[label, "Affected finding / control", "Status"]]
            for fname, cid, cname, status in items:
                rows.append([
                    f"{fname}  \u2014  {cid} {cname}",
                    fname, status])
            # tidy: single control text per row
            rows = [["Control", "Affected finding", "Status"]]
            for fname, cid, cname, status in items:
                rows.append([f"{cid} \u2014 {cname}", fname, status])
            t = Table(rows, colWidths=[62 * mm, 78 * mm, 30 * mm], repeatRows=1)
            t.setStyle(_tstyle())
            for i in range(1, len(rows)):
                st = str(rows[i][2]).lower()
                if "non" in st:
                    t.setStyle(TableStyle([("TEXTCOLOR", (2, i), (2, i), ACCENT),
                                           ("FONTNAME", (2, i), (2, i), "AXSans-Bold")]))
                elif "compli" in st:
                    t.setStyle(TableStyle([("TEXTCOLOR", (2, i), (2, i),
                                            colors.HexColor("#1B7F3B"))]))
            elements.append(t)
            elements.append(Spacer(1, 5 * mm))
        elements.append(Paragraph(
            "Mapping is advisory: a status of NON-COMPLIANT means the control "
            "objective is at risk given this finding; it is not a formal audit "
            "certification. Re-verify with your compliance officer.",
            S["AXSmall"]))
    else:
        elements.append(Paragraph("No findings mapped to compliance frameworks.",
                                  S["AXBody"]))

    # ---------------- 8. remediation playbook ----------------
    _section(elements, S, "8", "Remediation playbook")
    fixes = data.get("fixes")
    if fixes:
        elements.append(Paragraph(
            "Every fix below includes the exact commands to run and an explanation of "
            "what each command does, so the team never has to search elsewhere.",
            S["AXSmall"]))
        elements.append(Spacer(1, 2 * mm))
        for fx in fixes:
            fname = fx["finding"].get("name") or fx["finding"].get("template_id") or ""
            cat = fx.get("category", "generic")
            elements.append(KeepTogether([
                Paragraph(f"<b>{_esc(fname)}</b>  "
                          f"<font color='#5A6672'>({_esc(cat)})</font>",
                          ParagraphStyle("fx", parent=S["AXH3"])),
            ]))
            elements.append(Paragraph(_esc(fx.get("summary", "")), S["AXBody"]))
            elements.append(Paragraph("Steps", S["AXSmall"]))
            for s in fx.get("steps", []):
                elements.append(Paragraph(f"<bullet>&bull;</bullet> {_esc(s)}",
                                          ParagraphStyle("fs", parent=S["AXBody"],
                                                         leftIndent=8, bulletIndent=0)))
            for cmd in (fx.get("commands") or [])[:5]:
                elements.append(Paragraph(_esc(cmd), S["AXMono"]))
                why = _cmd_why(cmd)
                if why:
                    elements.append(Paragraph(
                        f"<font color='#5A6672'>Why: {_esc(why)}</font>", S["AXSmall"]))
            elements.append(Paragraph(
                f"<b>Verify:</b> {_esc(fx.get('verify', 'Re-run the scanner.'))}",
                S["AXBody"]))
            elements.append(Spacer(1, 5 * mm))
    else:
        elements.append(Paragraph("Nothing to remediate \u2014 no verified findings.",
                                  S["AXBody"]))

    # ---------------- 9. observations ----------------
    _section(elements, S, "9", "Configuration observations")
    obs = _derive_observations(data)
    if obs:
        elements.append(Paragraph(
            "Signals captured during the scan that are not confirmed vulnerabilities "
            "but should be reviewed during hardening:", S["AXSmall"]))
        elements.append(Spacer(1, 2 * mm))
        for o in obs[:40]:
            elements.append(Paragraph(f"<bullet>&bull;</bullet> {_esc(o)}",
                                      ParagraphStyle("obs", parent=S["AXBody"],
                                                     leftIndent=8, bulletIndent=0)))
    else:
        elements.append(Paragraph("No configuration observations recorded.", S["AXBody"]))

    # ---------------- 10. appendix ----------------
    _section(elements, S, "10", "Appendix")
    elements.append(Paragraph("10.1  Severity guide", S["AXH2"]))
    rows = [["Severity", "Meaning"]]
    for name, desc in SEVERITY_GUIDE:
        rows.append([name, desc])
    t = Table(rows, colWidths=[25 * mm, 145 * mm])
    t.setStyle(_tstyle())
    for i, (name, _) in enumerate(SEVERITY_GUIDE, 1):
        color = SEV_COLORS.get(name.lower(), GREY)
        t.setStyle(TableStyle([("TEXTCOLOR", (0, i), (0, i), color),
                               ("FONTNAME", (0, i), (0, i), "AXSans-Bold")]))
    elements.append(t)
    elements.append(Spacer(1, 5 * mm))

    elements.append(Paragraph("10.2  Glossary", S["AXH2"]))
    for term, definition in GLOSSARY:
        elements.append(Paragraph(f"<b>{_esc(term)}</b> \u2014 {_esc(definition)}",
                                  S["AXBody"]))

    elements.append(Paragraph("10.3  Tools used", S["AXH2"]))
    elements.append(Paragraph(
        "httpx (HTTP probing)  |  AEGIS Passive (headers, cookies, TLS, exposure)  |  "
        "ffuf (content discovery)  |  Nuclei (template scanning)  |  "
        "sqlmap (SQL injection)  |  AEGIS DeepScan (authenticated application probes)  |  "
        "NVD + CISA KEV (feed enrichment)  |  Ollama (local reasoning)", S["AXBody"]))
    elements.append(Spacer(1, 3 * mm))

    elements.append(Paragraph("10.4  Report metadata & disclaimer", S["AXH2"]))
    meta = [
        ("Target", data["target"]),
        ("Final URL", data.get("final_url") or "n/a"),
        ("Generated", data["generated"]),
        ("Report class", "Confidential \u2014 authorized testing only"),
        ("Producer", "AEGIS AI Security Agent"),
    ]
    rows = [[k, v] for k, v in meta]
    t = Table(rows, colWidths=[40 * mm, 130 * mm])
    t.setStyle(_tstyle())
    elements.append(t)
    elements.append(Spacer(1, 4 * mm))
    elements.append(Paragraph(
        "This report was produced automatically by AEGIS. Findings should be "
        "independently verified by a licensed penetration tester before acting on "
        "them. Testing was performed against an authorized target. Distribution of "
        "this report is restricted to the system owner and their authorized "
        "representatives.", S["AXSmall"]))

    doc.build(elements, onFirstPage=_cover, onLaterPages=_header_footer)


# ===========================================================================
#  DOCX
# ===========================================================================
def _to_docx(data, path):
    doc = Document()
    doc.add_heading("AEGIS Security Audit", 0)
    doc.add_heading(f"Target: {data['target']}", level=1)
    doc.add_paragraph(f"Scan performed: {data['generated']}")

    risk = data["risk"]
    doc.add_heading("1. Executive Summary", level=1)
    doc.add_paragraph(
        f"Risk score: {risk.get('score', 0)}/100. Probability of a significant breach "
        f"within 12 months: {risk.get('probability', 0)}%. Expected financial impact: "
        f"${risk.get('expected_loss', 0):,}. Findings: {len(data['findings'])} total.")
    doc.add_paragraph(data["risk_narrative"])
    _docx_table(doc, ["Severity", "Count"],
                [[k, str((risk.get("severity_breakdown") or {}).get(k, 0))]
                 for k in ("critical", "high", "medium", "low", "info")])

    doc.add_heading("2. Technology Profile", level=1)
    if data["products"]:
        _docx_table(doc, ["Product", "Version"],
                    [[p["product"], p.get("version") or "unknown"]
                     for p in data["products"]])

    doc.add_heading("3. Findings Register", level=1)
    if data["findings"]:
        _docx_table(doc, ["#", "Severity", "Finding", "Location", "Source"],
                    [[str(i), f.get("severity", "info"),
                      f.get("name") or f.get("template_id") or "",
                      f.get("matched_at") or "", f.get("source", "AEGIS")]
                     for i, f in enumerate(data["findings"], 1)])
        for i, f in enumerate(data["findings"], 1):
            doc.add_heading(f"3.{i} {f.get('name') or f.get('template_id') or 'Finding'}",
                            level=2)
            doc.add_paragraph(
                f"Severity: {f.get('severity', 'info').upper()} | "
                f"Source: {f.get('source', 'AEGIS')}")
            doc.add_paragraph(f"Location: {f.get('matched_at') or 'n/a'}")
            doc.add_paragraph(f.get("info") or "")
            doctor = _find_doctor(f)
            if doctor:
                doc.add_paragraph("Doctor's note (in plain English):", style="Intense Quote")
                doc.add_paragraph(doctor[0])
                doc.add_paragraph(f"What an attacker does: {doctor[1]}")
                doc.add_paragraph(f"Impact if exploited: {doctor[2]}")
            if f.get("evidence"):
                doc.add_paragraph(f"Evidence: {f['evidence']}")
    else:
        doc.add_paragraph("No vulnerabilities were verified.")

    doc.add_heading("4. Attack Path Analysis", level=1)
    ap = data["attack_path"]
    if ap.get("narrative"):
        doc.add_paragraph(ap["narrative"])
    for i, s in enumerate(ap.get("steps") or [], 1):
        doc.add_heading(f"Step {i} - {s.get('title') or ''}", level=2)
        for label, val in [("Action", s.get("action")), ("Tool", s.get("tool")),
                           ("Why", s.get("why")), ("Impact", s.get("impact")),
                           ("Fix", s.get("fix"))]:
            if val:
                doc.add_paragraph(f"{label}: {val}")
        if s.get("example"):
            p = doc.add_paragraph(f"Demonstration:\n{s['example']}")
            p.style = doc.styles["No Spacing"]
    if data.get("fix_order"):
        doc.add_heading("Fix order", level=2)
        for i, step in enumerate(data["fix_order"], 1):
            doc.add_paragraph(f"{i}. {step}")

    doc.add_heading("5. Risk Analysis", level=1)
    if risk.get("drivers"):
        _docx_table(doc, ["#", "Finding", "Severity", "Weight"],
                    [[str(i), d.get("name", ""), d.get("severity", ""),
                      f"{d.get('weight_pct', 0)}%"]
                     for i, d in enumerate(risk["drivers"], 1)])

    doc.add_heading("6. Compliance Mapping", level=1)
    if data.get("compliance"):
        rows = []
        for m in data["compliance"]:
            for c in m["controls"][:3]:
                rows.append([m["finding"].get("name") or "", c["framework"],
                             f"{c['control_id']} - {c['control_name'][:40]}",
                             c["status"]])
        _docx_table(doc, ["Finding", "Framework", "Control", "Status"], rows)

    doc.add_heading("7. Remediation Playbook", level=1)
    for fx in data.get("fixes") or []:
        doc.add_heading(f"{fx['finding'].get('name')} ({fx['category']})", level=2)
        doc.add_paragraph(fx["summary"])
        for s in fx["steps"]:
            doc.add_paragraph(s, style="List Bullet")
        for cmd in fx.get("commands", [])[:4]:
            doc.add_paragraph(cmd)
            why = _cmd_why(cmd)
            if why:
                doc.add_paragraph(f"Why: {why}", style="Intense Quote")
        doc.add_paragraph(f"Verify: {fx['verify']}")

    doc.add_heading("8. Configuration Observations", level=1)
    for o in _derive_observations(data):
        doc.add_paragraph(f"- {o}")

    doc.add_paragraph("This report was produced automatically by AEGIS. Findings "
                      "should be independently verified by a licensed penetration "
                      "tester before acting.")
    doc.save(path)


def _docx_table(doc, headers, rows):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Light Shading Accent 1"
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h
    for row in rows:
        cells = table.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = str(val)


# ===========================================================================
#  EXCEL
# ===========================================================================
def _to_excel(data, path):
    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="0B2239")
    header_font = Font(color="FFFFFF", bold=True)

    ws = wb.active
    ws.title = "Executive Summary"
    risk = data["risk"]
    pairs = [
        ("AEGIS Security Audit", ""),
        ("Target", data["target"]),
        ("Scan time", data["generated"]),
        ("Risk score", f"{risk.get('score', 0)}/100"),
        ("Breach probability", f"{risk.get('probability', 0)}%"),
        ("Expected loss", risk.get("expected_loss", 0)),
        ("Total findings", len(data["findings"])),
    ]
    r = 1
    for k, v in pairs:
        ws.cell(row=r, column=1, value=k)
        if r == 1:
            ws.cell(row=r, column=1).fill = header_fill
            ws.cell(row=r, column=1).font = Font(size=16, bold=True, color="FFFFFF")
        else:
            ws.cell(row=r, column=2, value=v)
        r += 1
    ws.cell(row=r, column=1, value="Narrative").font = Font(bold=True)
    ws.cell(row=r, column=2, value=data["risk_narrative"]).alignment = Alignment(wrap_text=True)
    ws.row_dimensions[r].height = 70
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 80

    ws2 = wb.create_sheet("Findings")
    headers = ["Severity", "Finding", "Location", "Source", "Evidence", "Exploited-in-wild"]
    ws2.append(headers)
    for cell in ws2[1]:
        cell.fill = header_fill
        cell.font = header_font
    for f in data["findings"]:
        ws2.append([f.get("severity", "info"), f.get("name") or f.get("template_id") or "",
                    f.get("matched_at") or "", f.get("source", "AEGIS"),
                    f.get("evidence") or "", "YES" if f.get("exploited") else ""])
    for row in ws2.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True)
    widths = {"A": 14, "B": 60, "C": 40, "D": 20, "E": 60, "F": 16}
    for col, w in widths.items():
        ws2.column_dimensions[col].width = w

    ws3 = wb.create_sheet("Risk Analysis")
    ws3.append(["Metric", "Value"])
    for cell in ws3[1]:
        cell.fill = header_fill
        cell.font = header_font
    for k in ("score", "probability", "expected_loss", "base", "top_risk", "confidence"):
        ws3.append([k.replace("_", " ").title(), risk.get(k)])
    ws3.append(["Top risks", ", ".join(risk.get("top_risks") or [])])
    ws3.column_dimensions["A"].width = 22
    ws3.column_dimensions["B"].width = 90

    ws4 = wb.create_sheet("Attack Path")
    ap = data["attack_path"]
    ws4["A1"] = ap.get("narrative") or ""
    ws4["A1"].alignment = Alignment(wrap_text=True)
    ws4.column_dimensions["A"].width = 90
    ws4.row_dimensions[1].height = 80
    steps = ap.get("steps") or []
    if steps:
        ws4.cell(row=3, column=1, value="Steps").font = Font(bold=True)
        ws4.cell(row=4, column=1, value="Title").font = Font(bold=True)
        ws4.cell(row=4, column=2, value="Action").font = Font(bold=True)
        ws4.cell(row=4, column=3, value="Tool").font = Font(bold=True)
        ws4.cell(row=4, column=4, value="Example").font = Font(bold=True)
        ws4.cell(row=4, column=5, value="Impact").font = Font(bold=True)
        for i, s in enumerate(steps):
            row = 5 + i
            ws4.cell(row=row, column=1, value=s.get("title"))
            ws4.cell(row=row, column=2, value=s.get("action"))
            ws4.cell(row=row, column=3, value=s.get("tool"))
            ws4.cell(row=row, column=4, value=s.get("example"))
            ws4.cell(row=row, column=5, value=s.get("impact"))
            for col in range(1, 6):
                ws4.cell(row=row, column=col).alignment = Alignment(wrap_text=True)
        for col in range(1, 6):
            ws4.column_dimensions[chr(64 + col)].width = 40

    if data.get("compliance"):
        ws5 = wb.create_sheet("Compliance")
        ws5.append(["Finding", "Framework", "Control", "Status"])
        for cell in ws5[1]:
            cell.fill = header_fill
            cell.font = header_font
        for m in data["compliance"]:
            for c in m["controls"]:
                ws5.append([m["finding"].get("name"), c["framework"],
                            f"{c['control_id']} - {c['control_name']}", c["status"]])
        for col in ("A", "C"):
            ws5.column_dimensions[col].width = 50
        ws5.column_dimensions["B"].width = 20
        ws5.column_dimensions["D"].width = 14

    if data.get("fixes"):
        ws6 = wb.create_sheet("Fix Playbook")
        ws6.append(["Finding", "Category", "Summary", "Steps", "Commands", "Verify"])
        for cell in ws6[1]:
            cell.fill = header_fill
            cell.font = header_font
        for fx in data["fixes"]:
            ws6.append([fx["finding"].get("name"), fx["category"], fx["summary"],
                        "\n".join(fx["steps"]), "\n".join(fx.get("commands", [])),
                        fx["verify"]])
        for col in range(1, 7):
            ws6.column_dimensions[chr(64 + col)].width = 45
        for row in ws6.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True)

    ws7 = wb.create_sheet("Observations")
    ws7.append(["Observation"])
    for cell in ws7[1]:
        cell.fill = header_fill
        cell.font = header_font
    for o in _derive_observations(data):
        ws7.append([o])
    ws7.column_dimensions["A"].width = 120

    wb.save(path)
