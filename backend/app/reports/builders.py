"""PDF (ReportLab) and Excel (openpyxl) compliance reports.

Every report states scope, methodology, rule-pack version and status, limitations, review status,
and keeps automated observations visibly separate from human-verified facts and legal assessments."""
import io
from datetime import UTC, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY, GOLD = colors.HexColor("#000000"), colors.HexColor("#86BC25")  # Deloitte black + green
LOGO = Path(__file__).parent / "assets" / "deloitte-logo.png"


def logo_flowable():
    """Deloitte logo for the top of PDF reports (600 x 112 px source, drawn 32 mm wide)."""
    from reportlab.platypus import Image

    return Image(str(LOGO), width=32 * mm, height=32 * mm * 112 / 600, hAlign="LEFT")
SEV_COLORS = {"critical": "#8B1E1E", "high": "#C0392B", "medium": "#D68910", "low": "#2E86C1", "informational": "#7F8C8D"}
REPORT_TYPES = {
    "executive_summary": "Executive Summary",
    "assessment": "Dark Pattern Assessment Report",
    "open_findings": "Open Findings Report",
    "remediation": "Remediation Report",
    "audit_trail": "Audit Trail Report",
}
DISCLAIMER = ("This report lists potential dark patterns identified by automated analysis and, where stated, reviewed by "
              "people. It is not legal advice and does not determine that any law or guideline has been violated. "
              "Regulatory references come from a rule pack whose status is shown above; where it is marked DRAFT, "
              "references must be verified by qualified counsel.")
METHODOLOGY = ("Authorised pages and scripted journeys were loaded in an isolated browser. Visible text, prices, controls, "
               "checkbox states and countdown timers were extracted; screenshots and DOM snapshots were stored with SHA-256 "
               "hashes after masking sensitive fields. Versioned deterministic rules decided each detection; where an AI "
               "provider was configured it supplied extra text signals and explanation wording only. Human reviewers then "
               "verified facts and, where flagged, recorded legal assessments.")
LIMITATIONS = ("Only the pages and journeys listed in the scope were examined. Pages behind logins not provided, mobile apps, "
               "personalised or A/B-tested variants, and information on pages not visited may differ. DarkGuard cannot see "
               "a seller's real inventory or promotion schedules. Automated observations may include false positives "
               "until reviewed.")


def _styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("H1x", parent=ss["Heading1"], textColor=NAVY, fontSize=18, spaceAfter=6))
    ss.add(ParagraphStyle("H2x", parent=ss["Heading2"], textColor=NAVY, fontSize=13, spaceBefore=10, spaceAfter=4))
    ss.add(ParagraphStyle("Small", parent=ss["BodyText"], fontSize=8.5, leading=11, alignment=TA_LEFT))
    ss.add(ParagraphStyle("Body", parent=ss["BodyText"], fontSize=9.5, leading=13))
    return ss


def _p(text, style):
    from xml.sax.saxutils import escape

    return Paragraph(escape(str(text if text is not None else "—")), style)


def _table(rows, widths, header=True):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9CED6")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("FONTSIZE", (0, 0), (-1, -1), 8.5)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
    t.setStyle(TableStyle(style))
    return t


def build_pdf(ctx: dict) -> bytes:
    """ctx: org, report_type, title, scope, pack, period, findings[], tasks[], audit[], generated_by."""
    ss = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=ctx["title"], author="DarkGuard AI")
    org, pack, findings = ctx["org"], ctx["pack"], ctx["findings"]
    story = [logo_flowable(), _p("DarkGuard AI", ss["Small"]), _p(ctx["title"], ss["H1x"]),
             _p(f"{org['legal_name']} ({org['name']}) · generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC", ss["Small"]),
             Spacer(1, 6)]
    meta = [["Report type", REPORT_TYPES[ctx["report_type"]]],
            ["Scope", ctx["scope_text"]],
            ["Scan period", ctx["period"]],
            ["Regulatory framework", f"{pack['title']}"],
            ["Rule pack version / status", f"{pack['version']} / {pack['status']}"],
            ["Findings in scope", str(len(findings))]]
    story.append(_table([[_p(a, ss["Small"]), _p(b, ss["Small"])] for a, b in meta], [45 * mm, 133 * mm], header=False))
    story += [Spacer(1, 6), _p("Important", ss["H2x"]), _p(DISCLAIMER, ss["Small"])]

    sev_counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEV_COLORS}
    verified = sum(1 for f in findings if f.get("verified_fact"))
    story += [_p("Findings summary", ss["H2x"]),
              _p(f"{len(findings)} findings: " + ", ".join(f"{v} {k}" for k, v in sev_counts.items() if v)
                 + f". {verified} human-verified; {len(findings) - verified} automated observations awaiting review.",
                 ss["Body"])]
    by_cat: dict[str, int] = {}
    for f in findings:
        by_cat[f["category_name"]] = by_cat.get(f["category_name"], 0) + 1
    if by_cat:
        story.append(_table([["Category", "Findings"]] + [[k, str(v)] for k, v in sorted(by_cat.items())],
                            [120 * mm, 30 * mm]))
    story += [_p("Methodology", ss["H2x"]), _p(METHODOLOGY, ss["Small"]), _p("Limitations", ss["H2x"]),
              _p(LIMITATIONS, ss["Small"])]

    if ctx["report_type"] != "executive_summary" and findings:
        story.append(PageBreak())
        story.append(_p("Findings", ss["H1x"]))
        for f in findings:
            sev = f["severity"]
            head = _table([[_p(f"{f['category_name']} — {sev.upper()} · risk {f['risk_score']} · confidence "
                               f"{f['confidence']} · status {f['status']}", ss["Small"])]], [178 * mm], header=False)
            head.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(SEV_COLORS.get(sev, "#7F8C8D"))),
                                      ("TEXTCOLOR", (0, 0), (-1, -1), colors.white)]))
            rows = [["Finding ID", f["id"]], ["Asset / URL", f"{f.get('asset_name') or ''} — {f['url']}"],
                    ["Regulatory mapping", f"{f['regulatory_reference'].get('guideline_reference')} "
                                           f"({'verified' if f['regulatory_reference'].get('verified') else 'reference to verify'})"],
                    ["Automated observation", f["observation"]],
                    ["Verified technical fact", f.get("verified_fact") or "Not yet verified by a reviewer"],
                    ["Legal assessment", f.get("legal_assessment") or ("Requires legal review" if f.get("legal_review_required")
                                                                       else "None recorded")],
                    ["Reasoning", f["reasoning"]], ["Potential consumer impact", f["potential_consumer_impact"]],
                    ["Recommended remediation", f["recommended_remediation"]], ["Limitations", f.get("limitations") or ""],
                    ["Detection rules", ", ".join(f["detection_method"])],
                    ["Evidence (SHA-256)", "\n".join(f"{e['type']}: {e['sha256'][:16]}…" for e in f.get("evidence", [])[:6])]]
            story += [head, _table([[_p(a, ss["Small"]), _p(b, ss["Small"])] for a, b in rows], [45 * mm, 133 * mm],
                                   header=False), Spacer(1, 8)]
    if ctx["report_type"] == "remediation" and ctx.get("tasks"):
        story += [PageBreak(), _p("Remediation status", ss["H1x"])]
        story.append(_table([["Finding", "Status", "Due", "Retest"]] + [
            [_p(t["category_name"], ss["Small"]), t["status"], str(t["due_date"] or "")[:10], t.get("retest_result") or "—"]
            for t in ctx["tasks"]], [80 * mm, 35 * mm, 30 * mm, 30 * mm]))
    if ctx["report_type"] == "audit_trail" and ctx.get("audit"):
        story += [PageBreak(), _p("Audit trail", ss["H1x"]),
                  _p(f"Chain verification: {ctx['audit_chain']}", ss["Small"])]
        story.append(_table([["#", "Time (UTC)", "Action", "Actor", "Result"]] + [
            [str(a["seq"]), str(a["occurred_at"])[:19], _p(a["action"], ss["Small"]), _p(a["actor"], ss["Small"]),
             a["result"]] for a in ctx["audit"][:2000]], [12 * mm, 38 * mm, 60 * mm, 45 * mm, 22 * mm]))

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(GOLD)
        canvas.rect(16 * mm, 10 * mm, 178 * mm, 0.6, fill=1, stroke=0)
        canvas.setFillColor(colors.grey)
        canvas.setFont("Helvetica", 7)
        canvas.drawString(16 * mm, 6 * mm, "DarkGuard AI · potential findings, not legal determinations")
        canvas.drawRightString(194 * mm, 6 * mm, f"Page {_doc.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def build_xlsx(ctx: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    pack = ctx["pack"]
    for row in [["DarkGuard AI", ctx["title"]], ["Organization", ctx["org"]["legal_name"]], ["Scope", ctx["scope_text"]],
                ["Period", ctx["period"]], ["Framework", pack["title"]], ["Rule pack", f"{pack['version']} ({pack['status']})"],
                ["Generated (UTC)", datetime.now(UTC).strftime("%Y-%m-%d %H:%M")], ["Disclaimer", DISCLAIMER]]:
        ws.append(row)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 24, 120
    fs = wb.create_sheet("Findings")
    cols = ["id", "asset_name", "url", "category_name", "severity", "risk_score", "confidence", "status", "observation",
            "verified_fact", "legal_assessment", "recommended_remediation", "created_at", "due_date"]
    fs.append(["Finding ID", "Asset", "URL", "Category", "Severity", "Risk score", "Confidence", "Status",
               "Automated observation", "Verified technical fact", "Legal assessment", "Recommended remediation",
               "Discovered", "Due"])
    for c in fs[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="000000")
    for f in ctx["findings"]:
        fs.append([str(f.get(k) or "") if k in ("id", "created_at", "due_date") else f.get(k) for k in cols])
    if ctx.get("tasks"):
        ts = wb.create_sheet("Remediation")
        ts.append(["Task", "Finding", "Status", "Due", "Retest"])
        for t in ctx["tasks"]:
            ts.append([str(t["id"]), t["category_name"], t["status"], str(t["due_date"] or ""), t.get("retest_result")])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
