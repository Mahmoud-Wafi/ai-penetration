from __future__ import annotations

from html import escape
import logging
import re
from typing import Any

from django.conf import settings
from django.utils import timezone

from .models import ScanTask
from .services import build_scan_summary, sanitize_tools


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def render_scan_report_pdf(task: ScanTask) -> bytes:
    try:
        from weasyprint import HTML
    except Exception as exc:  # pragma: no cover - depends on deployment libs
        raise RuntimeError(
            "PDF generation is not available. Install WeasyPrint and its system libraries."
        ) from exc

    _quiet_pdf_library_logs()
    context = _build_report_context(task)
    html = _render_report_html(context)
    previous_disable_level = logging.root.manager.disable
    logging.disable(logging.INFO)
    try:
        return HTML(string=html, base_url=str(settings.BASE_DIR.parent)).write_pdf()
    finally:
        logging.disable(previous_disable_level)


def _quiet_pdf_library_logs() -> None:
    for logger_name in ("fontTools", "fontTools.subset", "weasyprint"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)


def _build_report_context(task: ScanTask) -> dict[str, Any]:
    results = task.results or {}
    tools = sanitize_tools(task.tools or list(results.keys()))
    summary = build_scan_summary(results, tools, task.progress)
    findings = _harvest_findings(results)

    return {
        "task": task,
        "tools": tools,
        "summary": summary,
        "findings": findings,
        "recommendations": _build_recommendations(summary, findings),
        "ai_report": (task.ai_report or "").strip(),
        "generated_at": timezone.localtime(timezone.now()),
    }


def _render_report_html(context: dict[str, Any]) -> str:
    task: ScanTask = context["task"]
    summary: dict[str, Any] = context["summary"]
    findings: list[dict[str, str]] = context["findings"]
    recommendations: dict[str, list[dict[str, str]]] = context["recommendations"]

    findings_html = _render_findings(findings)
    offensive_html = _render_recommendations(recommendations["offensive"])
    defensive_html = _render_recommendations(recommendations["defensive"])
    ai_html = _render_ai_summary(context)
    tools = ", ".join(_tool_label(tool) for tool in context["tools"]) or "None"
    completed_at = _format_dt(task.completed_at) if task.completed_at else "Not completed"

    return f"""<!doctype html>
<html lang="en" dir="ltr">
<head>
    <meta charset="utf-8">
    <title>AI Penetration Report</title>
    <style>
        @page {{
            size: A4;
            margin: 14mm 13mm 16mm;
            @bottom-center {{
                content: "AI Penetration System | " counter(page) " / " counter(pages);
                color: #64748b;
                font-size: 8pt;
            }}
        }}

        * {{ box-sizing: border-box; }}

        body {{
            direction: ltr;
            color: #0f172a;
            font-family: "DejaVu Sans", "Arial", sans-serif;
            font-size: 10.5pt;
            line-height: 1.65;
            margin: 0;
        }}

        h1, h2, h3, p {{ margin-top: 0; }}

        h1 {{
            color: #0369a1;
            font-size: 24pt;
            line-height: 1.25;
            margin-bottom: 3mm;
        }}

        h2 {{
            border-bottom: 1.5pt solid #dbeafe;
            color: #0f766e;
            font-size: 15pt;
            margin: 10mm 0 4mm;
            padding-bottom: 2mm;
            break-after: avoid;
        }}

        h3 {{
            color: #164e63;
            font-size: 12pt;
            margin: 5mm 0 2mm;
            break-after: avoid;
        }}

        p, li, td, th, .finding-description, .recommendation-body {{
            overflow-wrap: anywhere;
        }}

        .report-header {{
            border-bottom: 3pt solid #0ea5e9;
            margin-bottom: 6mm;
            padding-bottom: 5mm;
            text-align: center;
        }}

        .brand {{
            color: #64748b;
            font-size: 10pt;
            letter-spacing: 0;
            margin-bottom: 2mm;
            text-transform: uppercase;
        }}

        .meta-table, .score-table {{
            border-collapse: collapse;
            margin-bottom: 6mm;
            width: 100%;
        }}

        .meta-table th,
        .meta-table td {{
            border: 1px solid #dbe3ef;
            padding: 2.5mm 3mm;
            vertical-align: top;
        }}

        .meta-table th {{
            background: #f8fafc;
            color: #334155;
            font-weight: 700;
            width: 27%;
        }}

        .ltr {{
            direction: ltr;
            font-family: "DejaVu Sans Mono", "Courier New", monospace;
            text-align: left;
        }}

        .score-table {{
            border-spacing: 3mm;
            border-collapse: separate;
        }}

        .score-card {{
            background: #f8fafc;
            border: 1px solid #dbe3ef;
            border-radius: 4px;
            padding: 3mm;
            text-align: center;
            width: 25%;
        }}

        .score-value {{
            color: #0369a1;
            display: block;
            font-size: 20pt;
            font-weight: 800;
            line-height: 1.2;
        }}

        .score-label {{
            color: #475569;
            font-size: 9pt;
        }}

        .ai-box {{
            background: #f0fdf4;
            border: 1px solid #bbf7d0;
            border-radius: 4px;
            color: #14532d;
            padding: 4mm;
        }}

        .finding-card,
        .recommendation-card {{
            background: #ffffff;
            border: 1px solid #dbe3ef;
            border-radius: 4px;
            margin-bottom: 4mm;
            padding: 4mm;
            break-inside: avoid;
        }}

        .finding-card {{
            border-left-width: 4px;
        }}

        .finding-header,
        .recommendation-header {{
            align-items: center;
            display: flex;
            gap: 2.5mm;
            justify-content: space-between;
            margin-bottom: 2mm;
        }}

        .finding-title,
        .recommendation-title {{
            color: #0f172a;
            font-size: 11.5pt;
            font-weight: 800;
            line-height: 1.45;
        }}

        .badge {{
            border-radius: 999px;
            color: #fff;
            display: inline-block;
            font-size: 8.5pt;
            font-weight: 700;
            padding: 1mm 2.5mm;
            white-space: nowrap;
        }}

        .badge-critical {{ background: #b91c1c; }}
        .badge-high {{ background: #dc2626; }}
        .badge-medium {{ background: #d97706; }}
        .badge-low {{ background: #059669; }}
        .badge-info {{ background: #2563eb; }}

        .border-critical {{ border-left-color: #b91c1c; }}
        .border-high {{ border-left-color: #dc2626; }}
        .border-medium {{ border-left-color: #d97706; }}
        .border-low {{ border-left-color: #059669; }}
        .border-info {{ border-left-color: #2563eb; }}

        .recommendation-card.offensive {{
            background: #fff7ed;
            border-left: 4px solid #ea580c;
        }}

        .recommendation-card.defensive {{
            background: #ecfdf5;
            border-left: 4px solid #059669;
        }}

        .empty-state {{
            background: #f8fafc;
            border: 1px dashed #cbd5e1;
            border-radius: 4px;
            color: #475569;
            padding: 5mm;
            text-align: center;
        }}

        .footer-note {{
            border-top: 1px solid #dbe3ef;
            color: #64748b;
            font-size: 8.5pt;
            margin-top: 10mm;
            padding-top: 4mm;
            text-align: center;
        }}
    </style>
</head>
<body>
    <header class="report-header">
        <div class="brand">AI Penetration System</div>
        <h1>Comprehensive Security Scan Report</h1>
        <p>A readable, searchable, copyable PDF generated from the saved scan data.</p>
    </header>

    <section>
        <table class="meta-table">
            <tr>
                <th>Target</th>
                <td class="ltr">{_html(task.target)}</td>
            </tr>
            <tr>
                <th>Scan ID</th>
                <td class="ltr">{_html(task.task_id)}</td>
            </tr>
            <tr>
                <th>Tools</th>
                <td>{_html(tools)}</td>
            </tr>
            <tr>
                <th>Status</th>
                <td>{_html(_status_label(task.status))}</td>
            </tr>
            <tr>
                <th>Scan Completed At</th>
                <td>{_html(completed_at)}</td>
            </tr>
            <tr>
                <th>Report Generated At</th>
                <td>{_html(_format_dt(context["generated_at"]))}</td>
            </tr>
        </table>

        <table class="score-table">
            <tr>
                <td class="score-card">
                    <span class="score-value">{_html(summary.get("risk_score", 0))}%</span>
                    <span class="score-label">Risk Score</span>
                </td>
                <td class="score-card">
                    <span class="score-value">{_html(summary.get("open_ports", 0))}</span>
                    <span class="score-label">Open Ports</span>
                </td>
                <td class="score-card">
                    <span class="score-value">{_html(summary.get("web_findings", 0))}</span>
                    <span class="score-label">Web Findings</span>
                </td>
                <td class="score-card">
                    <span class="score-value">{_html(summary.get("confidence_score", 0))}%</span>
                    <span class="score-label">Confidence</span>
                </td>
            </tr>
        </table>
    </section>

    <section>
        <h2>AI Analysis Summary</h2>
        <div class="ai-box">{ai_html}</div>
    </section>

    <section>
        <h2>Detailed Findings</h2>
        {findings_html}
    </section>

    <section>
        <h2>Recommendations and Action Plan</h2>
        <h3>Offensive Validation</h3>
        {offensive_html}
        <h3>Defensive Remediation</h3>
        {defensive_html}
    </section>

    <div class="footer-note">
        This report was generated automatically by AI Penetration System for ethical and academic use only.
    </div>
</body>
</html>"""


def _render_findings(findings: list[dict[str, str]]) -> str:
    if not findings:
        return '<div class="empty-state">No security findings were identified in this scan.</div>'

    cards: list[str] = []
    for finding in findings:
        severity = _severity_key(finding.get("severity"))
        meta = _severity_meta(severity)
        cards.append(
            f"""<article class="finding-card border-{severity}">
    <div class="finding-header">
        <div class="finding-title">{_html(finding.get("title"))}</div>
        <span class="badge badge-{severity}">{_html(meta["en"])}</span>
    </div>
    <div class="finding-description">{_paragraphs(finding.get("description"))}</div>
</article>"""
        )
    return "\n".join(cards)


def _render_recommendations(items: list[dict[str, str]]) -> str:
    if not items:
        return '<div class="empty-state">No additional recommendations for this section.</div>'

    cards: list[str] = []
    for item in items:
        kind = item.get("kind", "defensive")
        priority = _severity_key(item.get("priority", "info"))
        priority_label = _priority_label(priority)
        cards.append(
            f"""<article class="recommendation-card {_html_attr(kind)}">
    <div class="recommendation-header">
        <div class="recommendation-title">{_html(item.get("title"))}</div>
        <span class="badge badge-{priority}">{_html(priority_label)}</span>
    </div>
    <div class="recommendation-body">{_paragraphs(item.get("description"))}</div>
</article>"""
        )
    return "\n".join(cards)


def _render_ai_summary(context: dict[str, Any]) -> str:
    task: ScanTask = context["task"]
    summary: dict[str, Any] = context["summary"]
    findings: list[dict[str, str]] = context["findings"]
    tools = ", ".join(_tool_label(tool) for tool in context["tools"]) or "None"
    risk_level = str(summary.get("risk_level") or "unknown").title()
    risk_score = summary.get("risk_score", 0)
    confidence = summary.get("confidence_score", 0)
    open_ports = summary.get("open_ports", 0)
    web_findings = summary.get("web_findings", 0)
    findings_total = len(findings)
    sql_exposed = "detected" if summary.get("sql_injection_exposure") else "not detected"

    paragraphs = [
        (
            f"The scan of {task.target} completed with a {risk_level} risk rating, "
            f"a risk score of {risk_score}%, and a confidence score of {confidence}%."
        ),
        (
            f"The assessment used {tools} and identified {open_ports} open port(s), "
            f"{web_findings} web finding(s), and {findings_total} normalized security finding(s). "
            f"SQL injection exposure was {sql_exposed} in the current test scope."
        ),
    ]

    top_findings = [
        item for item in findings
        if item.get("severity") in {"critical", "high", "medium"}
    ][:5]
    if top_findings:
        items = "".join(
            f"<li>{_html(item['title'])} ({_html(_severity_meta(item['severity'])['en'])})</li>"
            for item in top_findings
        )
        paragraphs.append(f"<strong>Priority findings:</strong><ul>{items}</ul>")
    else:
        paragraphs.append(
            "No critical or high-confidence exploit path was identified from the normalized scan data."
        )

    next_actions = summary.get("next_actions") or []
    if next_actions:
        items = "".join(f"<li>{_html(action)}</li>" for action in next_actions)
        paragraphs.append(f"<strong>Recommended next actions:</strong><ul>{items}</ul>")

    return "\n".join(
        text if text.startswith("<strong>") else f"<p>{_html(text)}</p>"
        for text in paragraphs
    )


def _render_markdownish(text: str) -> str:
    parts: list[str] = []
    in_list = False

    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            if in_list:
                parts.append("</ul>")
                in_list = False
            continue

        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            if in_list:
                parts.append("</ul>")
                in_list = False
            tag = "h3" if len(heading.group(1)) <= 2 else "h4"
            parts.append(f"<{tag}>{_inline_markdown(heading.group(2))}</{tag}>")
            continue

        bullet = re.match(r"^[-*]\s+(.+)$", line)
        if bullet:
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{_inline_markdown(bullet.group(1))}</li>")
            continue

        if in_list:
            parts.append("</ul>")
            in_list = False
        parts.append(f"<p>{_inline_markdown(line)}</p>")

    if in_list:
        parts.append("</ul>")

    return "\n".join(parts) or "<p>No content available.</p>"


def _inline_markdown(value: Any) -> str:
    escaped = _html(value)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)


def _paragraphs(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return "<p>No description available.</p>"
    return "\n".join(
        f"<p>{_inline_markdown(line.strip())}</p>"
        for line in re.split(r"\n+", text)
        if line.strip()
    )


def _harvest_findings(results: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(title: Any, description: Any, severity: str, category: str) -> None:
        clean_title = str(title or "").strip()
        if not clean_title:
            return
        key = re.sub(r"\s+", " ", clean_title).lower()
        if key in seen:
            return
        seen.add(key)
        findings.append(
            {
                "title": clean_title,
                "description": str(description or "").strip(),
                "severity": _severity_key(severity),
                "category": category,
            }
        )

    for tool, data in (results or {}).items():
        if not isinstance(data, dict) or data.get("status") != "completed":
            continue
        parsed = data.get("parsed") or {}
        norm = _normalize_tool_key(tool)

        if norm == "nmap":
            for port in parsed.get("open_ports") or []:
                port_no = str(port.get("port", "")).strip()
                service = str(port.get("service") or "unknown").strip()
                version = str(port.get("version") or "").strip()
                suffix = f" ({version})" if version else ""
                add(
                    f"Open Port {port_no}/TCP - {service}{suffix}",
                    _port_description(port_no, service),
                    _port_severity(port_no),
                    "network",
                )

        if norm == "owaspzap":
            alerts = parsed.get("alerts") or []
            if alerts:
                for alert in alerts:
                    risk = str(alert.get("risk") or "medium").lower()
                    severity = "high" if risk == "high" else risk if risk in SEVERITY_ORDER else "info"
                    description = alert.get("description") or (
                        "This security weakness was identified during the web application assessment. "
                        "Review the affected endpoint and apply appropriate mitigations."
                    )
                    solution = alert.get("solution")
                    if solution:
                        description = f"{description}\n\nRecommended fix: {solution}"
                    add(alert.get("name"), description, severity, "web")
            else:
                for vulnerability in parsed.get("vulnerabilities") or []:
                    add(
                        vulnerability,
                        "This security weakness was identified during the web application assessment.",
                        "medium",
                        "web",
                    )

        if norm == "sqlmap":
            if parsed.get("vulnerable"):
                parameter = f' in parameter "{parsed.get("parameter")}"' if parsed.get("parameter") else ""
                dbms = f" The backend database engine appears to be {parsed.get('dbms')}." if parsed.get("dbms") else ""
                add(
                    "SQL Injection Vulnerability Detected",
                    (
                        f"The application is vulnerable to SQL injection{parameter}.{dbms} "
                        "An attacker can exploit this flaw to read, modify, or delete database records, "
                        "bypass authentication, and potentially execute commands on the server."
                    ),
                    "critical",
                    "injection",
                )
            else:
                add(
                    "No SQL Injection Vulnerabilities Detected",
                    (
                        "Tested input vectors did not exhibit SQL injection behavior. Continue to apply "
                        "parameterized queries and input validation as a defense-in-depth measure."
                    ),
                    "info",
                    "injection",
                )

        if norm == "whatweb":
            fingerprints = parsed.get("fingerprints") or []
            count = int(parsed.get("fingerprint_count") or len(fingerprints) or 0)
            if count > 0:
                fp_list = ", ".join(str(item) for item in fingerprints) if fingerprints else "See raw output for details"
                add(
                    f"Technology Stack Exposed ({count} component{'s' if count != 1 else ''} identified)",
                    (
                        "The following technologies were identified from publicly observable response headers, "
                        f"error pages, and metadata: {fp_list}. Exposing software names and version numbers aids "
                        "attackers in identifying known vulnerabilities. Consider suppressing server banners and "
                        "version disclosures."
                    ),
                    "low",
                    "disclosure",
                )

    findings.sort(key=lambda item: SEVERITY_ORDER.get(item["severity"], 99))
    return findings


def _build_recommendations(
    summary: dict[str, Any],
    findings: list[dict[str, str]],
) -> dict[str, list[dict[str, str]]]:
    offensive: list[dict[str, str]] = []
    defensive: list[dict[str, str]] = []

    has_critical = any(item["severity"] == "critical" for item in findings)
    has_web = int(summary.get("web_findings") or 0) > 0
    has_ports = int(summary.get("open_ports") or 0) > 0
    sql_exposed = bool(summary.get("sql_injection_exposure"))

    if has_critical or sql_exposed:
        offensive.append(
            _rec(
                "Validate critical findings with scoped retesting",
                "Retest injection points and critical findings in an authorized environment, then preserve technical evidence before closing the issue.",
                "high",
                "offensive",
            )
        )
        defensive.append(
            _rec(
                "Remediate SQL injection immediately",
                "Use prepared statements, validate server-side inputs, review database account privileges, and rerun the scan to confirm remediation.",
                "critical",
                "defensive",
            )
        )

    if has_ports:
        offensive.append(
            _rec(
                "Review the exposed attack surface",
                "Start with administrative services and nonessential ports, then validate whether they allow enumeration or unauthorized access.",
                "medium",
                "offensive",
            )
        )
        defensive.append(
            _rec(
                "Reduce publicly exposed services",
                "Close unnecessary ports, apply narrow firewall rules, and move administrative services behind a VPN or internal network.",
                "medium",
                "defensive",
            )
        )

    if has_web:
        offensive.append(
            _rec(
                "Validate web findings by priority",
                "Sort OWASP ZAP and WhatWeb findings by severity and exploitability, then manually verify the highest-risk items before final triage.",
                "medium",
                "offensive",
            )
        )
        defensive.append(
            _rec(
                "Apply core web security controls",
                "Update components, add appropriate security headers, and review CSRF, clickjacking, and XSS controls for each relevant finding.",
                "medium",
                "defensive",
            )
        )

    for action in summary.get("next_actions") or []:
        defensive.append(
            _rec(
                "Follow-up action",
                str(action),
                "low",
                "defensive",
            )
        )

    if not offensive:
        offensive.append(
            _rec(
                "Maintain periodic validation",
                "No high-confidence offensive path was identified in this scan. Run periodic validation after application or infrastructure changes.",
                "low",
                "offensive",
            )
        )

    if not defensive:
        defensive.append(
            _rec(
                "Continue hardening and monitoring",
                "Document accepted risks, repeat scanning after updates, and keep a baseline for comparing future reports.",
                "low",
                "defensive",
            )
        )

    return {"offensive": offensive, "defensive": defensive}


def _rec(title: str, description: str, priority: str, kind: str) -> dict[str, str]:
    return {
        "title": title,
        "description": description,
        "priority": _severity_key(priority),
        "kind": kind,
    }


def _port_severity(port: str) -> str:
    if port in {"21", "23", "3389", "445", "139", "1433", "1521", "5432"}:
        return "high"
    if port in {"22", "25", "110", "143", "8080", "8443"}:
        return "medium"
    if port in {"80", "443", "8000", "8888"}:
        return "low"
    return "info"


def _port_description(port: str, service: str) -> str:
    descriptions = {
        "21": "FTP service is exposed. FTP transmits credentials and data in clear-text, making it susceptible to interception and credential theft.",
        "22": f"SSH service ({service}) is accessible. Ensure key-based authentication is enforced and password authentication is disabled.",
        "23": "Telnet service is exposed. Telnet transmits all data including credentials in clear-text; this service should be disabled immediately.",
        "25": "SMTP mail service is exposed. Verify relay restrictions to prevent use as an open mail relay.",
        "80": "Unencrypted HTTP service is reachable. All traffic over this port is transmitted in clear-text.",
        "110": "POP3 mail retrieval service is exposed on a clear-text port.",
        "143": "IMAP mail service is exposed on a clear-text port.",
        "443": "HTTPS service is reachable. Verify TLS configuration, certificate validity, and cipher strength.",
        "445": "SMB/Windows File Sharing is exposed. This port is associated with ransomware propagation and lateral movement attacks.",
        "139": "NetBIOS session service is exposed, which may leak host information and enable lateral movement.",
        "3389": "Remote Desktop Protocol (RDP) is exposed to the network. RDP is a frequent target for brute-force and ransomware attacks.",
        "8080": "Alternate HTTP service is accessible. Ensure it is not an unprotected management or proxy interface.",
        "8443": "Alternate HTTPS service is accessible. Verify it is not an unprotected management interface.",
        "1433": "Microsoft SQL Server port is exposed. Database services should never be directly accessible from external networks.",
        "1521": "Oracle database port is exposed. Database services should never be directly accessible from external networks.",
        "5432": "PostgreSQL database port is exposed. Database services should never be directly accessible from external networks.",
    }
    return descriptions.get(
        str(port),
        f'Network service "{service}" is running on port {port}. Verify this service is intentionally exposed.',
    )


def _severity_key(value: Any) -> str:
    key = str(value or "info").strip().lower()
    return key if key in SEVERITY_ORDER else "info"


def _severity_meta(severity: str) -> dict[str, str]:
    labels = {
        "critical": {"en": "Critical"},
        "high": {"en": "High"},
        "medium": {"en": "Medium"},
        "low": {"en": "Low"},
        "info": {"en": "Info"},
    }
    return labels.get(severity, labels["info"])


def _priority_label(priority: str) -> str:
    labels = {
        "critical": "Critical Priority",
        "high": "High Priority",
        "medium": "Medium Priority",
        "low": "Low Priority",
        "info": "Informational",
    }
    return labels.get(priority, labels["info"])


def _normalize_tool_key(tool: Any) -> str:
    normalized = str(tool or "").strip().lower()
    aliases = {
        "owasp_zap": "owaspzap",
        "zap": "owaspzap",
        "nikto": "owaspzap",
        "what_web": "whatweb",
        "burp": "whatweb",
        "burp_suite": "whatweb",
        "burpsuite": "whatweb",
    }
    return aliases.get(normalized, normalized)


def _tool_label(tool: str) -> str:
    labels = {
        "nmap": "Nmap",
        "owaspzap": "OWASP ZAP",
        "sqlmap": "SQLMap",
        "whatweb": "WhatWeb",
    }
    return labels.get(_normalize_tool_key(tool), str(tool))


def _status_label(status: str) -> str:
    labels = {
        "pending": "Pending",
        "running": "Running",
        "completed": "Completed",
        "failed": "Failed",
        "cancelled": "Cancelled",
    }
    return labels.get(str(status or ""), str(status or "Unknown"))


def _format_dt(value: Any) -> str:
    if not value:
        return "Not specified"
    if hasattr(value, "tzinfo"):
        value = timezone.localtime(value)
        return value.strftime("%Y-%m-%d %H:%M:%S %Z")
    return str(value)


def _html(value: Any) -> str:
    return escape(str(value if value is not None else ""), quote=True)


def _html_attr(value: Any) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", str(value or ""))
