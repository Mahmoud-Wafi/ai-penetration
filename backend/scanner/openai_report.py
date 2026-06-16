from __future__ import annotations

import json
import logging
from typing import Any

from django.conf import settings

from .services import build_scan_summary

logger = logging.getLogger("scanner")


# ─────────────────────────────────────────────
# Public entry point
# ─────────────────────────────────────────────

def generate_report(target: str, results: dict[str, Any]) -> str:
    """
    Try to produce a real AI report via Groq (or OpenAI).
    Falls back to a rich rule-based report only if the API is unreachable.
    """
    ai_text = _generate_groq_report(target, results)
    if ai_text:
        logger.info("AI report generated successfully via Groq/OpenAI for %s", target)
        return ai_text

    logger.warning("AI report generation failed; using dynamic fallback for %s", target)
    return _generate_dynamic_fallback_report(target, results)


# ─────────────────────────────────────────────
# Groq / OpenAI real AI generation
# ─────────────────────────────────────────────

def _generate_groq_report(target: str, results: dict[str, Any]) -> str | None:
    """
    Call Groq (preferred) or OpenAI and return a deep technical report.
    Returns None on any failure so the caller can fall back gracefully.
    """
    groq_api_key = getattr(settings, "GROQ_API_KEY", "").strip()
    openai_api_key = getattr(settings, "OPENAI_API_KEY", "").strip()

    if groq_api_key:
        api_key = groq_api_key
        base_url = "https://api.groq.com/openai/v1"
        model = getattr(settings, "AI_MODEL", "llama-3.3-70b-versatile")
        provider = "Groq"
    elif openai_api_key:
        api_key = openai_api_key
        base_url = None
        model = getattr(settings, "OPENAI_MODEL", "gpt-4o-mini")
        provider = "OpenAI"
    else:
        logger.warning("No AI API key configured — skipping AI report")
        return None

    try:
        from openai import OpenAI
    except ImportError:
        logger.error("openai package not installed")
        return None

    try:
        client = OpenAI(api_key=api_key, base_url=base_url)

        system_prompt = (
            "أنت خبير أمن سيبراني وفريق أحمر (Red Team) من المستوى الأول. "
            "مهمتك هي تحليل نتائج فحص الاختراق الفعلية وتقديم تقرير تقني عميق وشامل باللغة العربية. "
            "يجب أن يكون تقريرك محدداً وعملياً بناءً على البيانات الفعلية التي تُعطى لك — "
            "لا تكتب توصيات عامة. كل نقطة يجب أن تستند إلى ثغرة أو منفذ أو نتيجة موجودة في البيانات."
        )

        user_prompt = _build_deep_prompt(target, results)

        logger.info("Calling %s API (model=%s) for target %s", provider, model, target)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=3500,
        )

        content = (response.choices[0].message.content or "").strip()
        if not content:
            logger.warning("%s returned empty content", provider)
            return None

        return content

    except Exception as exc:
        logger.error("AI generation error (%s): %s", provider, exc)
        return None


# ─────────────────────────────────────────────
# Prompt builder — feeds REAL data to the AI
# ─────────────────────────────────────────────

def _build_deep_prompt(target: str, results: dict[str, Any]) -> str:
    """
    Build a rich, structured prompt that feeds ALL real scan data to the AI
    in a clean, token-efficient format so the model can reason deeply.
    """
    summary = build_scan_summary(results)

    # ── Nmap data ──
    nmap_result = results.get("nmap", {})
    open_ports: list[dict] = nmap_result.get("parsed", {}).get("open_ports", [])
    nmap_mode = nmap_result.get("mode", "simulation")

    ports_text = ""
    if open_ports:
        rows = []
        for p in open_ports:
            port = p.get("port", "?")
            svc = p.get("service", "unknown")
            ver = p.get("version", "")
            rows.append(f"  • Port {port}/tcp  — {svc}  {ver}".strip())
        ports_text = "\n".join(rows)
    else:
        ports_text = "  لا توجد منافذ مفتوحة مكتشفة."

    # ── OWASP ZAP data ──
    zap_result = results.get("owaspzap", {})
    zap_alerts: list[dict] = zap_result.get("parsed", {}).get("alerts", [])
    zap_mode = zap_result.get("mode", "simulation")

    zap_text = ""
    if zap_alerts:
        rows = []
        for a in zap_alerts[:30]:  # up to 30 real alerts
            risk = a.get("risk", "Info")
            name = a.get("name", "Unknown")
            url  = a.get("url", target)
            desc = (a.get("description") or "")[:150]
            sol  = (a.get("solution") or "")[:120]
            row = f"  [{risk}] {name}\n    URL: {url}"
            if desc:
                row += f"\n    الوصف: {desc}"
            if sol:
                row += f"\n    الحل: {sol}"
            rows.append(row)
        zap_text = "\n\n".join(rows)
        if len(zap_alerts) > 30:
            zap_text += f"\n\n  ... و {len(zap_alerts) - 30} نتيجة إضافية أخرى."
    else:
        zap_text = "  لا توجد تنبيهات ZAP."

    # ── SQLMap data ──
    sql_result = results.get("sqlmap", {})
    sql_parsed = sql_result.get("parsed", {})
    sql_vulnerable = sql_parsed.get("vulnerable", False)
    sql_param = sql_parsed.get("parameter", "")
    sql_dbms = sql_parsed.get("dbms", "")
    sql_mode = sql_result.get("mode", "simulation")
    sql_raw_snippet = (sql_result.get("raw") or "")[:400]

    sql_text = ""
    if sql_vulnerable:
        sql_text = (
            f"  ⚠️  ثغرة SQL Injection مكتشفة!\n"
            f"  البارامتر المصاب: {sql_param or 'غير محدد'}\n"
            f"  قاعدة البيانات: {sql_dbms or 'غير محددة'}\n"
            f"  مقتطف من الخرج:\n  {sql_raw_snippet}"
        )
    else:
        sql_text = "  لم يتم اكتشاف ثغرات SQL Injection في الاختبار الحالي."

    # ── WhatWeb data ──
    ww_result = results.get("whatweb", {})
    ww_parsed = ww_result.get("parsed", {})
    ww_fingerprints: list[str] = ww_parsed.get("fingerprints", [])
    ww_mode = ww_result.get("mode", "simulation")
    ww_raw = (ww_result.get("raw") or "")[:600]

    ww_text = ""
    if ww_fingerprints:
        ww_text = "  التقنيات المكتشفة:\n"
        ww_text += "\n".join(f"  • {fp}" for fp in ww_fingerprints)
        if ww_raw and ww_mode == "real":
            ww_text += f"\n\n  خرج WhatWeb الخام:\n  {ww_raw[:300]}"
    else:
        ww_text = "  لم يتم اكتشاف بصمات تقنية."

    # ── Risk summary ──
    risk_level = summary.get("risk_level", "unknown").upper()
    risk_score = summary.get("risk_score", 0)
    confidence = summary.get("confidence_score", 0)
    tool_coverage = summary.get("tool_coverage", 0)
    findings_total = summary.get("findings_total", 0)

    # ── Mode warnings ──
    sim_tools = [
        tool for tool in ["nmap", "owaspzap", "sqlmap", "whatweb"]
        if results.get(tool, {}).get("mode") == "simulation"
    ]
    mode_note = ""
    if sim_tools:
        sim_names = ", ".join(sim_tools)
        mode_note = (
            f"\n⚠️  ملاحظة: الأدوات التالية تعمل في وضع المحاكاة (simulation) "
            f"وليس فحصاً حقيقياً: {sim_names}. "
            "ضع ذلك في الاعتبار عند التحليل وأشر إليه في تقريرك."
        )

    prompt = f"""أنت تُحلّل نتائج فحص اختراق حقيقية للهدف التالي. اقرأ جميع البيانات بعناية ثم اكتب تقريراً تقنياً عميقاً باللغة العربية.

══════════════════════════════
الهدف: {target}
مستوى الخطر العام: {risk_level} ({risk_score}/100)
درجة الثقة: {confidence}/100
تغطية الأدوات: {tool_coverage}%
إجمالي النتائج: {findings_total} نتيجة
══════════════════════════════
{mode_note}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📡 نتائج Nmap (فحص المنافذ) [{nmap_mode}]:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{ports_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🔍 نتائج OWASP ZAP (ثغرات الويب) [{zap_mode}] — إجمالي {len(zap_alerts)} تنبيه:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{zap_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━
💉 نتائج SQLMap (حقن SQL) [{sql_mode}]:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{sql_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🕵️ نتائج WhatWeb (بصمة التقنيات) [{ww_mode}]:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{ww_text}

══════════════════════════════
المطلوب منك — اكتب تقريراً منظماً يحتوي على الأقسام التالية بالضبط:

## 1. المُلخص التنفيذي
اكتب فقرة عميقة (5-7 جمل) تصف الوضع الأمني الحقيقي لهذا الهدف بناءً على البيانات أعلاه.
اذكر أهم 3 مخاطر بالاسم الصريح.

## 2. تحليل الثغرات التفصيلي
لكل ثغرة ZAP من درجة High أو Medium:
- اشرح كيف يمكن استغلالها فعلياً
- ما الـ CVE أو OWASP Category المرتبطة بها
- ما الأضرار المحتملة (سرية البيانات / توقف الخدمة / سيطرة المهاجم)

لكل منفذ مفتوح:
- هل هذا المنفذ ضروري؟
- ما الخدمة وما إصدارها إن وُجد؟
- ما خطر تركه مكشوفاً؟

## 3. سيناريو الهجوم المحتمل
ابنِ سيناريو هجوم واقعي خطوة بخطوة يستخدم النتائج الفعلية أعلاه.
مثال: المهاجم يبدأ من ثغرة X ثم ينتقل إلى Y ثم يصل إلى Z.

## 4. خطة المعالجة الفورية (مُرتّبة حسب الأولوية)
- 🔴 فوري (خلال 24 ساعة): ...
- 🟠 قريب (خلال أسبوع): ...
- 🟡 متوسط الأمد (خلال شهر): ...

## 5. توصيات الأمن المتقدمة
اذكر 3-5 توصيات تقنية مخصصة لهذا الهدف تحديداً (ليست توصيات عامة).

كن دقيقاً، تقنياً، وعملياً. لا توصيات مكررة أو عامة.
"""

    return prompt


# ─────────────────────────────────────────────
# Rich dynamic fallback (no AI key available)
# ─────────────────────────────────────────────

_HIGH_RISK_PORTS: dict[str, tuple[str, str]] = {
    "21":    ("FTP",        "بروتوكول غير مشفر — عرضة لهجمات MITM وسرقة بيانات الاعتماد."),
    "22":    ("SSH",        "مكشوف للإنترنت — تأكد من تعطيل كلمات المرور واستخدام مفاتيح RSA فقط."),
    "23":    ("Telnet",     "بروتوكول قديم خطير جداً — نقل البيانات بنص صريح. استبدله بـ SSH فوراً."),
    "25":    ("SMTP",       "خادم بريد مكشوف — قد يُستخدم لإرسال Spam أو تسريب معلومات."),
    "80":    ("HTTP",       "موقع غير مشفر — يجب إعادة التوجيه إلى HTTPS."),
    "139":   ("NetBIOS",    "مشاركة ملفات Windows مكشوفة — خطر اختراق الشبكة الداخلية."),
    "443":   ("HTTPS",      "تحقق من إصدار TLS وضمان استخدام TLS 1.2+ فقط."),
    "445":   ("SMB",        "بروتوكول مشاركة ملفات Windows — استُخدم في هجمات WannaCry وNotPetya."),
    "3306":  ("MySQL",      "قاعدة بيانات مكشوفة مباشرة للإنترنت — خطر بالغ."),
    "3389":  ("RDP",        "سطح مكتب بعيد مكشوف — هدف هجمات Brute Force وثغرات BlueKeep."),
    "6379":  ("Redis",      "قاعدة بيانات Redis — غالباً بدون مصادقة وتسمح بتنفيذ أوامر."),
    "8080":  ("HTTP-Alt",   "خادم ويب بديل — قد يكون لوحة إدارة غير محمية."),
    "8443":  ("HTTPS-Alt",  "تحقق إذا كان هذا بيئة staging غير آمنة."),
    "27017": ("MongoDB",    "قاعدة بيانات NoSQL مكشوفة — بدون مصادقة في الإعداد الافتراضي."),
}

_ZAP_RISK_DETAILS: dict[str, dict[str, str]] = {
    "x-frame-options": {
        "ar_name": "غياب رأس X-Frame-Options",
        "owasp": "A05:2021 — Security Misconfiguration",
        "impact": "يسمح بهجمات Clickjacking التي تخدع المستخدم للنقر على أزرار خفية.",
        "fix":  "أضف الرأس: X-Frame-Options: DENY أو SAMEORIGIN",
    },
    "content-security-policy": {
        "ar_name": "غياب رأس Content-Security-Policy",
        "owasp": "A05:2021 — Security Misconfiguration",
        "impact": "يفتح الباب أمام هجمات XSS عبر تنفيذ سكريبتات خارجية.",
        "fix":  "عرّف سياسة CSP صارمة: script-src 'self'",
    },
    "sql injection": {
        "ar_name": "حقن SQL",
        "owasp": "A03:2021 — Injection (CWE-89)",
        "impact": "قراءة أو حذف أو تعديل قاعدة البيانات بالكامل، وأحياناً تنفيذ أوامر على الخادم.",
        "fix":  "استخدم Parameterized Queries وORM الآمن. لا تبنِ SQL بالـ concatenation.",
    },
    "cross site scripting": {
        "ar_name": "Cross-Site Scripting (XSS)",
        "owasp": "A03:2021 — Injection (CWE-79)",
        "impact": "سرقة جلسات المستخدمين، تحميل صفحات مزيفة، توزيع برمجيات خبيثة.",
        "fix":  "استخدم HTML encoding لكل المدخلات وطبّق CSP.",
    },
    "cookie": {
        "ar_name": "إعدادات Cookies غير آمنة",
        "owasp": "A02:2021 — Cryptographic Failures",
        "impact": "سرقة جلسات المستخدمين عبر XSS أو شبكات HTTP العامة.",
        "fix":  "أضف HttpOnly, Secure, SameSite=Strict لكل الـ cookies.",
    },
    "server version": {
        "ar_name": "كشف إصدار الخادم",
        "owasp": "A05:2021 — Security Misconfiguration (CWE-200)",
        "impact": "يُعطي المهاجم معلومات عن الإصدار لاستهداف CVEs المعروفة.",
        "fix":  "أخفِ رأس Server في إعدادات Nginx/Apache.",
    },
}


def _generate_dynamic_fallback_report(target: str, results: dict[str, Any]) -> str:
    """
    A rich rule-based fallback that produces detailed, data-driven analysis
    without requiring an AI API key. Far better than static text.
    """
    summary = build_scan_summary(results)
    risk_level = summary.get("risk_level", "low").upper()
    risk_score = summary.get("risk_score", 0)
    conf = summary.get("confidence_score", 0)
    total = summary.get("findings_total", 0)

    open_ports: list[dict] = (
        results.get("nmap", {}).get("parsed", {}).get("open_ports", [])
    )
    zap_alerts: list[dict] = (
        results.get("owaspzap", {}).get("parsed", {}).get("alerts", [])
    )
    sql_vuln: bool = bool(
        results.get("sqlmap", {}).get("parsed", {}).get("vulnerable")
    )
    sql_param: str = results.get("sqlmap", {}).get("parsed", {}).get("parameter", "")
    sql_dbms: str  = results.get("sqlmap", {}).get("parsed", {}).get("dbms", "")
    ww_fps: list[str] = (
        results.get("whatweb", {}).get("parsed", {}).get("fingerprints", [])
    )

    sections: list[str] = []

    # ── Header ──────────────────────────────
    sections.append(
        f"## المُلخص التنفيذي\n\n"
        f"تم إجراء فحص أمني شامل على الهدف **{target}**. "
        f"نتيجة التحليل: مستوى الخطر **{risk_level}** بدرجة {risk_score}/100 "
        f"وثقة {conf}/100 في النتائج. "
        f"اكتُشف إجمالي **{total} نتيجة** عبر الأدوات المستخدمة."
    )

    # ── Nmap section ────────────────────────
    if open_ports:
        port_lines = [f"\n## تحليل المنافذ والخدمات المكشوفة\n"]
        port_lines.append(f"اكتُشف **{len(open_ports)} منفذ مفتوح** — كل منفذ مكشوف يزيد سطح الهجوم:\n")
        for p in open_ports:
            port = str(p.get("port", "?"))
            svc  = p.get("service", "unknown")
            ver  = p.get("version", "")
            risk_info = _HIGH_RISK_PORTS.get(port)
            detail_ver = f" (الإصدار: `{ver}`)" if ver else ""
            if risk_info:
                svc_name, risk_note = risk_info
                port_lines.append(
                    f"- 🔴 **Port {port} — {svc_name}**{detail_ver}\n"
                    f"  - ⚠️  {risk_note}"
                )
            else:
                port_lines.append(
                    f"- 🟡 **Port {port} — {svc}**{detail_ver}\n"
                    f"  - تحقق مما إذا كانت هذه الخدمة ضرورية للتشغيل."
                )
        sections.append("\n".join(port_lines))

    # ── ZAP section ─────────────────────────
    if zap_alerts:
        zap_lines = [f"\n## تحليل ثغرات OWASP ZAP ({len(zap_alerts)} نتيجة)\n"]
        high   = [a for a in zap_alerts if a.get("risk") == "High"]
        medium = [a for a in zap_alerts if a.get("risk") == "Medium"]
        low    = [a for a in zap_alerts if a.get("risk") == "Low"]

        if high:
            zap_lines.append(f"### 🔴 ثغرات عالية الخطورة ({len(high)} ثغرة)\n")
            for a in high[:8]:
                name = a.get("name", "Unknown")
                url  = a.get("url", target)
                desc = (a.get("description") or "")[:200]
                sol  = (a.get("solution") or "")[:200]

                # Match known issue
                key = next(
                    (k for k in _ZAP_RISK_DETAILS if k in name.lower()), None
                )
                if key:
                    info = _ZAP_RISK_DETAILS[key]
                    zap_lines.append(
                        f"**{name}**\n"
                        f"- OWASP Category: `{info['owasp']}`\n"
                        f"- التأثير: {info['impact']}\n"
                        f"- الإصلاح: {info['fix']}\n"
                        f"- URL المتأثر: `{url}`"
                    )
                else:
                    zap_lines.append(
                        f"**{name}**\n"
                        f"- URL المتأثر: `{url}`\n"
                        + (f"- الوصف: {desc}\n" if desc else "")
                        + (f"- الإصلاح المقترح: {sol}" if sol else "")
                    )
                zap_lines.append("")

        if medium:
            zap_lines.append(f"### 🟠 ثغرات متوسطة الخطورة ({len(medium)} ثغرة)\n")
            for a in medium[:6]:
                name = a.get("name", "Unknown")
                url  = a.get("url", target)
                sol  = (a.get("solution") or "")[:150]
                zap_lines.append(
                    f"- **{name}** — `{url}`"
                    + (f"\n  الإصلاح: {sol}" if sol else "")
                )

        if low:
            zap_lines.append(f"\n### 🟡 ثغرات منخفضة الخطورة ({len(low)} ثغرة)")
            zap_lines.append(
                "راجع هذه النتائج في تقرير ZAP الكامل لمعالجتها ضمن دورة الصيانة الدورية."
            )

        sections.append("\n".join(zap_lines))

    # ── SQLMap section ──────────────────────
    sql_lines = ["\n## نتائج فحص SQL Injection\n"]
    if sql_vuln:
        sql_lines.append(
            f"🚨 **تم اكتشاف ثغرة SQL Injection حرجة!**\n\n"
            f"- البارامتر المُخترَق: `{sql_param or 'غير محدد'}`\n"
            f"- قاعدة البيانات: `{sql_dbms or 'غير محددة'}`\n"
            f"- OWASP Category: `A03:2021 — Injection (CWE-89)`\n\n"
            "**التأثير الإجمالي:**\n"
            "- قراءة وتسريب جميع بيانات قاعدة البيانات (بيانات المستخدمين، كلمات المرور)\n"
            "- تعديل أو حذف البيانات\n"
            "- في بعض الإعدادات: تنفيذ أوامر على الخادم (OS Command Injection)\n\n"
            "**خطوات الإصلاح الفوري:**\n"
            "1. استخدم Parameterized Queries أو Prepared Statements\n"
            "2. طبّق WAF (Web Application Firewall)\n"
            "3. قلّل صلاحيات مستخدم قاعدة البيانات (Principle of Least Privilege)\n"
            "4. نفّذ Input Validation شاملاً على جانب الخادم"
        )
    else:
        sql_lines.append(
            "✅ لم تُكتشف ثغرات SQL Injection في نطاق الاختبار الحالي.\n"
            "ملاحظة: هذا لا يعني خلو التطبيق كلياً — "
            "يُنصح بإجراء Code Review يدوي للتحقق من جميع نقاط الإدخال."
        )
    sections.append("\n".join(sql_lines))

    # ── WhatWeb section ─────────────────────
    if ww_fps:
        ww_lines = [f"\n## بصمة التقنيات (WhatWeb) — {len(ww_fps)} تقنية مكتشفة\n"]
        dangerous_tech = {
            "WordPress": "نظام CMS شائع — تحقق من تحديث الإضافات والثيمات",
            "PHP":       "تأكد من استخدام أحدث إصدار آمن (PHP 8.2+)",
            "Apache":    "تأكد من إخفاء رأس Server وتعطيل directory listing",
            "Nginx":     "تحقق من إعدادات الأمان وتعطيل TRACE method",
            "jQuery":    "تحقق من عدم استخدام إصدارات قديمة (< 3.5.0) الضعيفة",
            "Bootstrap": "تأكد من الإصدار وعدم وجود XSS في customizations",
            "OpenSSL":   "تحقق من الإصدار والثغرات المعروفة (Heartbleed, etc.)",
        }
        for fp in ww_fps:
            note = next(
                (v for k, v in dangerous_tech.items() if k.lower() in fp.lower()),
                "راجع هذه التقنية وتأكد من أنها مُحدَّثة ومُضبَّطة بأمان."
            )
            ww_lines.append(f"- **{fp}** — {note}")
        sections.append("\n".join(ww_lines))

    # ── Attack Scenario ─────────────────────
    scenario_lines = ["\n## سيناريو الهجوم المحتمل\n"]
    steps = []
    step_num = 1

    if ww_fps:
        tech_list = ", ".join(ww_fps[:3])
        steps.append(
            f"**الخطوة {step_num} — Reconnaissance:** يستخدم المهاجم WhatWeb أو Wappalyzer "
            f"لاكتشاف مكدس التقنيات: {tech_list}. "
            "هذا يُحدّد الـ CVEs المستهدفة."
        )
        step_num += 1

    if open_ports:
        risky = [p for p in open_ports if str(p.get("port")) in _HIGH_RISK_PORTS]
        if risky:
            p = risky[0]
            port_note = _HIGH_RISK_PORTS.get(str(p.get("port")), ("?", ""))[0]
            steps.append(
                f"**الخطوة {step_num} — Service Exploitation:** "
                f"المهاجم يستهدف Port {p.get('port')} ({port_note}) "
                "ويحاول Brute Force أو استغلال ثغرة في الإصدار."
            )
            step_num += 1

    high_zap = [a for a in zap_alerts if a.get("risk") == "High"]
    if high_zap:
        top = high_zap[0].get("name", "")
        steps.append(
            f"**الخطوة {step_num} — Web Attack:** "
            f"يستغل المهاجم ثغرة '{top}' لتنفيذ هجوم على التطبيق."
        )
        step_num += 1

    if sql_vuln:
        steps.append(
            f"**الخطوة {step_num} — Data Exfiltration:** "
            f"عبر ثغرة SQL Injection في بارامتر '{sql_param}', "
            "يسحب المهاجم قائمة المستخدمين وكلمات المرور المشفرة."
        )
        step_num += 1

    if steps:
        scenario_lines.extend(steps)
    else:
        scenario_lines.append(
            "لم تُكتشف ثغرات كافية لبناء سيناريو هجوم متكامل. "
            "الوضع الأمني العام مقبول لكن يُنصح بإجراء فحص أعمق (slow scan)."
        )

    sections.append("\n".join(scenario_lines))

    # ── Remediation Plan ────────────────────
    rem_lines = ["\n## خطة المعالجة المقترحة\n"]

    immediate = []
    week = []
    month = []

    if sql_vuln:
        immediate.append("🔴 **فوري:** إصلاح ثغرة SQL Injection — استخدم Prepared Statements")
    if any(p.get("port") in ("23", "3306", "27017") for p in open_ports):
        immediate.append("🔴 **فوري:** إغلاق المنافذ الحرجة المكشوفة (Telnet/DB ports)")

    for a in high_zap[:3]:
        week.append(f"🟠 **خلال أسبوع:** معالجة ثغرة '{a.get('name', '')}'")

    if open_ports:
        week.append("🟠 **خلال أسبوع:** مراجعة جميع المنافذ المفتوحة وإغلاق غير الضروري")
    if ww_fps:
        month.append("🟡 **خلال شهر:** تحديث جميع التقنيات المكتشفة إلى أحدث إصدار آمن")

    month.append("🟡 **خلال شهر:** إجراء Security Code Review شامل")
    month.append("🟡 **خلال شهر:** تطبيق WAF وتفعيل Security Headers الكاملة")

    all_steps = immediate + week + month
    if all_steps:
        rem_lines.extend(all_steps)
    else:
        rem_lines.append(
            "- طبّق Security Headers (CSP, HSTS, X-Frame-Options)\n"
            "- فعّل HTTPS على جميع المسارات\n"
            "- أجرِ فحصاً دورياً كل 30 يوماً"
        )

    sections.append("\n".join(rem_lines))

    # ── Footer ──────────────────────────────
    sections.append(
        "\n---\n"
        "**ملاحظة:** هذا التقرير تم إنشاؤه بصورة ديناميكية بناءً على نتائج الفحص الفعلية. "
        "لتحليل أعمق باستخدام الذكاء الاصطناعي، أضف مفتاح Groq API إلى إعدادات النظام."
    )

    return "\n\n".join(sections)
