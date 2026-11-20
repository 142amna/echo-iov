"""One-page A4-landscape summary of the Member B AI Agent Layer (ReportLab, vector).

Same visual identity as build_member_b_final_report.py (palette, fonts, helpers).
Every figure is taken from executed evidence (see docs/INTEGRATION_RUNBOOK.md):
  751 passed / 5 failed / 0 skipped  full offline suite (re-run before this build)
  1,000 records                      tests/test_b2_realdata_views.py (all validation records)
  27 distinct real cases             selection logic of the scripted end-to-end tests
  2 / 2 final live FULL runs         scratch/runs/b5-live-full-* (D4 = B2; 7 and 9 requests)
Update GIT_STATUS after an approved commit, then rebuild:
  py -3.12 docs/report_src/build_member_b_handoff_summary.py
"""

from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

OUT = Path(__file__).resolve().parents[1] / "Member_B_AI_Agent_Layer_Handoff_Summary.pdf"
TITLE = "Member B — AI Agent Layer"
SUBTITLE = "Implementation & Validation Summary"
BRANCH = "integration/b-c"
BASE = "6fbd31d"
IMPL_COMMIT = "43d8dae"     # implementation commit
MERGE_COMMIT = "2c8a120"    # merge of pull request #6 into integration/b-c (verified on GitHub)
PR_NUMBER = 6
COMPLETED = "Member B AI Agent Layer implementation and integration handoff completed."
if MERGE_COMMIT:
    GIT_STATUS = (f"merged via PR #{PR_NUMBER} · merge commit {MERGE_COMMIT} · implementation commit "
                  f"{IMPL_COMMIT}")
elif IMPL_COMMIT:
    GIT_STATUS = f"implementation commit {IMPL_COMMIT} (base {BASE})"
else:
    GIT_STATUS = "integration changes not yet committed"
FONTS = Path(r"C:\Windows\Fonts")
pdfmetrics.registerFont(TTFont("UI", str(FONTS / "segoeui.ttf")))
pdfmetrics.registerFont(TTFont("UI-B", str(FONTS / "segoeuib.ttf")))
pdfmetrics.registerFont(TTFont("Mono", str(FONTS / "consola.ttf")))
pdfmetrics.registerFontFamily("UI", normal="UI", bold="UI-B", italic="UI", boldItalic="UI-B")

W, H = landscape(A4)
M = 28

NAVY = HexColor("#16324F")
BLUE = HexColor("#2463C7")
BLUE_L = HexColor("#EAF1FC")
BLUE_M = HexColor("#C9DAF5")
TEAL = HexColor("#0F7B6C")
TEAL_L = HexColor("#E6F4F1")
PURPLE = HexColor("#8A3FB0")
PURPLE_L = HexColor("#F3EAF8")
GREY = HexColor("#5B6573")
GREY_L = HexColor("#F1F3F6")
GREY_M = HexColor("#C5CBD3")
INK = HexColor("#1D2430")
AMBER = HexColor("#9A6200")
AMBER_L = HexColor("#FFF5E1")
AGENT_COL = {"FAA": BLUE, "BNCA": TEAL, "MFAA": PURPLE}


def style(size=8.0, font="UI", color=INK, leading=None, align=TA_LEFT):
    return ParagraphStyle("s", fontName=font, fontSize=size, textColor=color,
                          leading=leading or size * 1.28, alignment=align)


def para(c, text, x, y_top, w, st):
    p = Paragraph(text, st)
    _, h = p.wrap(w, 1000)
    p.drawOn(c, x, y_top - h)
    return h


def box(c, x, y_top, w, h, fill=None, stroke=GREY_M, lw=0.8, r=5, dash=None):
    c.saveState()
    c.setLineWidth(lw)
    c.setStrokeColor(stroke)
    if dash:
        c.setDash(*dash)
    if fill is not None:
        c.setFillColor(fill)
    c.roundRect(x, y_top - h, w, h, r, stroke=1, fill=1 if fill is not None else 0)
    c.restoreState()


def arrow(c, pts, color=GREY, lw=1.0, head=4.5, dash=None):
    import math
    c.saveState()
    c.setStrokeColor(color)
    c.setFillColor(color)
    c.setLineWidth(lw)
    if dash:
        c.setDash(*dash)
    p = c.beginPath()
    p.moveTo(*pts[0])
    for q in pts[1:]:
        p.lineTo(*q)
    c.drawPath(p, stroke=1, fill=0)
    c.setDash()
    a, b = pts[-2], pts[-1]
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    l, s = head, head * 0.55
    t = c.beginPath()
    t.moveTo(*b)
    t.lineTo(b[0] - l * math.cos(ang) + s * math.sin(ang), b[1] - l * math.sin(ang) - s * math.cos(ang))
    t.lineTo(b[0] - l * math.cos(ang) - s * math.sin(ang), b[1] - l * math.sin(ang) + s * math.cos(ang))
    t.close()
    c.drawPath(t, stroke=0, fill=1)
    c.restoreState()


def heading(c, num, text, x, y, w, badge=None):
    c.setFillColor(badge or BLUE)
    c.roundRect(x, y - 12, 15, 13.5, 3, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("UI-B", 8.4)
    c.drawCentredString(x + 7.5, y - 8.4, str(num))
    c.setFillColor(NAVY)
    c.setFont("UI-B", 10.6)
    c.drawString(x + 21, y - 9.2, text)
    c.setStrokeColor(BLUE_M)
    c.setLineWidth(0.6)
    c.line(x + 21 + c.stringWidth(text, "UI-B", 10.6) + 7, y - 5.5, x + w, y - 5.5)
    return y - 20


def pill(c, x, y, text, fg, bg, size=5.6):
    c.setFont("UI-B", size)
    w = c.stringWidth(text, "UI-B", size) + 7
    c.setFillColor(bg)
    c.roundRect(x, y - 2.6, w, 9, 2.5, stroke=0, fill=1)
    c.setFillColor(fg)
    c.drawString(x + 3.5, y, text)
    return w


def fits(cond, msg):
    assert cond, msg


# --------------------------------------------------------------- header/footer
def header(c):
    c.setFillColor(NAVY)
    c.rect(0, H - 56, W, 56, stroke=0, fill=1)
    c.setFillColor(BLUE)
    c.rect(0, H - 58.5, W, 2.5, stroke=0, fill=1)
    c.setFillColor(HexColor("#9FC0EE"))
    c.setFont("UI-B", 7.2)
    c.drawString(M, H - 17, "ECHO-IoV  ·  EVIDENCE-GROUNDED COLLABORATIVE DIAGNOSIS OF VEHICULAR FORWARDING")
    c.setFillColor(white)
    c.setFont("UI-B", 16)
    c.drawString(M, H - 39, "ECHO-IoV  |  " + TITLE)
    x = M + c.stringWidth("ECHO-IoV  |  " + TITLE, "UI-B", 16) + 10
    c.setFont("UI", 12)
    c.setFillColor(HexColor("#D6E2F3"))
    c.drawString(x, H - 39, SUBTITLE)
    c.setFont("UI", 7.4)
    c.setFillColor(HexColor("#C9D7EA"))
    status = (f"Merged into {BRANCH} (PR #{PR_NUMBER})  ·  merge commit {MERGE_COMMIT}  ·  implementation "
              f"commit {IMPL_COMMIT}") if MERGE_COMMIT else (
              f"Branch {BRANCH}  ·  {GIT_STATUS}" if IMPL_COMMIT else
              f"Branch {BRANCH}  ·  base commit {BASE}  ·  {GIT_STATUS}")
    left_end = M + c.stringWidth("ECHO-IoV  ·  EVIDENCE-GROUNDED COLLABORATIVE DIAGNOSIS OF VEHICULAR FORWARDING",
                                 "UI-B", 7.2)
    c.setFont("UI", 7.4)
    fits(W - M - c.stringWidth(status, "UI", 7.4) > left_end + 12, "header status collides with the tagline")
    c.drawRightString(W - M, H - 17, status)
    c.drawRightString(W - M, H - 39, "November 2026")


def footer(c):
    c.setStrokeColor(GREY_M)
    c.setLineWidth(0.5)
    c.line(M, 24, W - M, 24)
    c.setFont("UI", 6.6)
    c.setFillColor(GREY)
    if MERGE_COMMIT:
        where = f"{GIT_STATUS}; this PDF update is committed after the merge"
    elif IMPL_COMMIT:
        where = f"{GIT_STATUS}; this PDF is added in the follow-up documentation commit"
    else:
        where = f"base commit {BASE} · {GIT_STATUS}"
    left = (f"ECHO-IoV · {TITLE}: {SUBTITLE} · branch {BRANCH} · {where}" if IMPL_COMMIT
            else f"ECHO-IoV · {TITLE}: {SUBTITLE} · branch {BRANCH} · {where} · figures from executed tests and runs")
    fits(c.stringWidth(left, "UI", 6.6) < W - 2 * M - 50, "footer text too wide")
    c.drawString(M, 14, left)
    c.drawRightString(W - M, 14, "Page 1 of 1")


# --------------------------------------------------------------- column A
def column_a(c, x, y, w):
    y = heading(c, 1, "Implemented AI Agent Layer", x, y, w)
    y -= para(c, ("Three role-specialised LLM agents analyse one monitoring case. They share <b>one LLM client</b>, "
                  "see only <b>their role's evidence</b>, receive rule descriptions and frozen thresholds "
                  "(never rule outcomes or labels), and return <b>schema-validated claims that cite evidence "
                  "IDs</b>. <i>Agents propose; deterministic Python verifies and decides.</i>"),
              x, y, w, style(8.1, leading=10.8)) + 6
    agents = [
        ("FAA", "Forwarding Analysis Agent",
         "Examines forwarding evidence and whether observers and counters agree.",
         "Loss figures, watchdog counts, end-to-end counters, independent-watchdog summary",
         "R-F1 – R-F3", "observation · evidence_gap"),
        ("BNCA", "Benign Network Conditions Agent",
         "Assesses whether link, queue, mobility or low loss offer a benign explanation.",
         "Loss figures; queue, link and mobility summaries and series",
         "R-B1 – R-B5", "benign_explanation · observation (R-B2) · evidence_gap"),
        ("MFAA", "Malicious Forwarding Analysis Agent",
         "Looks for malicious forwarding patterns after benign conditions are considered.",
         "Loss figures, history, mobility summaries, counters; may request LINK / QUEUE / "
         "EXT_WATCHDOGS summaries (max 2)",
         "R-M1 – R-M3", "malicious_pattern · evidence_gap"),
    ]
    lab = style(6.5, color=GREY, leading=8.3)
    for ab, name, q, ev, rules, claims in agents:
        col = AGENT_COL[ab]
        body = (f"<i>{q}</i><br/><font color='#5B6573'>Evidence:</font> {ev}<br/>"
                f"<font color='#5B6573'>Rules:</font> {rules}  ·  <font color='#5B6573'>Claims:</font> "
                f"<font name='Mono' size='6.1'>{claims}</font>")
        bh = Paragraph(body, style(7.3, leading=9.4)).wrap(w - 16, 500)[1]
        h = 17 + bh + 9
        box(c, x, y, w, h, fill=white, stroke=GREY_M)
        c.setFillColor(col)
        c.roundRect(x, y - 15, w, 15, 4, stroke=0, fill=1)
        c.rect(x, y - 15, w, 5, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("UI-B", 8.6)
        c.drawString(x + 8, y - 11, ab)
        c.setFont("UI", 6.8)
        c.drawString(x + 8 + c.stringWidth(ab, "UI-B", 8.6) + 6, y - 10.8, name)
        para(c, body, x + 8, y - 20, w - 16, style(7.3, leading=9.4))
        y -= h + 5.5
    # How the layer operates
    y -= 1
    c.setFillColor(NAVY)
    c.setFont("UI-B", 7.6)
    c.drawString(x, y - 7, "HOW THE AGENT LAYER OPERATES")
    y -= 11
    items = [
        "<b>Phase A</b> runs FAA → BNCA → MFAA. MFAA's requests go through the evidence tool backend "
        "(allow-list, logged); a denied request delivers nothing.",
        "Each reply is parsed against <b>Pydantic contracts</b> and a <b>role and citation guard</b>; one retry "
        "with structured feedback naming the failed claim; at most <b>9 requests per case</b> including retries.",
        "Rejected attempts leave <b>bounded, redacted diagnostics</b>; a persistent agent failure ends the case "
        "as D0 (execution_failed) instead of a guessed diagnosis.",
        "<b>Phase B</b> (FULL only): an agent that can see another agent's accepted diagnostic claim may "
        "challenge it once; challenges can only weaken claims.",
    ]
    st = style(7.5, leading=9.7)
    for it in items:
        c.setFillColor(BLUE)
        c.circle(x + 3, y - 4.0, 1.5, stroke=0, fill=1)
        y -= para(c, it, x + 9, y, w - 9, st) + 2.6
    if MERGE_COMMIT:
        y -= 2.5
        y = status_box(c, x, y, w, COMPLETED)
    return y


def status_box(c, x, y, w, text):
    """Teal confirmation box (same style as the validation conclusion)."""
    cst = style(7.4, color=TEAL, leading=9.4)
    bh = Paragraph(f"<b>{text}</b>", cst).wrap(w - 30, 200)[1] + 10
    box(c, x, y, w, bh, fill=TEAL_L, stroke=TEAL, lw=0.9, r=4)
    c.setFillColor(TEAL)
    c.circle(x + 11, y - bh / 2, 4.6, stroke=0, fill=1)
    c.setStrokeColor(white)
    c.setLineWidth(1.2)
    p = c.beginPath()
    p.moveTo(x + 8.7, y - bh / 2 - 0.1)
    p.lineTo(x + 10.5, y - bh / 2 - 2.0)
    p.lineTo(x + 13.5, y - bh / 2 + 2.1)
    c.drawPath(p, stroke=1, fill=0)
    para(c, f"<b>{text}</b>", x + 22, y - 5, w - 30, cst)
    return y - bh


# --------------------------------------------------------------- column B
def column_b(c, x, y, w):
    y = heading(c, 2, "Validated Integration Architecture", x, y, w)
    y -= 4
    lane = 15                 # left lane: what each part of the flow does
    nx = x + lane
    nw = w - lane - 44        # right margin keeps room for the A1 bypass
    cx = nx + nw / 2
    gap = 12.5
    NODE_H = 30

    def node(y_top, title, sub, kind, h=NODE_H):
        if kind == "agent":
            box(c, nx, y_top, nw, h, fill=BLUE_L, stroke=BLUE, lw=1.1, r=4)
            tc = BLUE
        elif kind == "final":
            box(c, nx, y_top, nw, h, fill=NAVY, stroke=NAVY, r=4)
            tc = white
        else:
            box(c, nx, y_top, nw, h, fill=GREY_L, stroke=GREY, lw=0.8, r=4)
            tc = NAVY
        c.setFillColor(tc)
        c.setFont("UI-B", 8.3)
        c.drawCentredString(cx, y_top - 12.2, title)
        c.setFont("UI", 6.7)
        c.setFillColor(HexColor("#C9D7EA") if kind == "final" else GREY)
        c.drawCentredString(cx, y_top - 23.0, sub)
        fits(c.stringWidth(sub, "UI", 6.7) < nw - 8, f"node subtitle too wide: {sub}")
        fits(c.stringWidth(title, "UI-B", 8.3) < nw - 8, f"node title too wide: {title}")
        return y_top - h

    def down(y_from, label=None):
        arrow(c, [(cx, y_from), (cx, y_from - gap + 0.5)], GREY, lw=1)
        if label:
            c.setFillColor(BLUE)
            c.setFont("UI-B", 5.9)
            c.drawString(cx + 4, y_from - gap / 2 - 2, label)
        return y_from - gap

    def bracket(y_top, y_bottom, text, color):
        bx = x + 6
        c.saveState()
        c.setStrokeColor(color)
        c.setLineWidth(1.0)
        c.line(bx + 4, y_top - 1, bx, y_top - 1)
        c.line(bx, y_top - 1, bx, y_bottom + 1)
        c.line(bx, y_bottom + 1, bx + 4, y_bottom + 1)
        c.translate(bx - 3, (y_top + y_bottom) / 2)
        c.rotate(90)
        c.setFillColor(color)
        c.setFont("UI-B", 5.8)
        fits(c.stringWidth(text, "UI-B", 5.8) < y_top - y_bottom - 2, f"bracket label too long: {text}")
        c.drawCentredString(0, 0, text)
        c.restoreState()

    b = node(y, "Real dataset", "JSONL validation records", "other")
    y = down(b)
    b = node(y, "Data loader & evidence store", "labels split off · 29 evidence records per case", "other")
    y = down(b)

    # Agent layer container
    agents_top = y
    ah = 90
    box(c, nx, y, nw, ah, fill=BLUE_L, stroke=BLUE, lw=1.2, r=6)
    c.setFillColor(BLUE)
    c.setFont("UI-B", 7.2)
    c.drawString(nx + 7, y - 10.5, "AI AGENT LAYER  ·  PHASE A")
    llm_top = y - 16
    box(c, nx + 7, llm_top, nw - 14, 16, fill=NAVY, stroke=NAVY, r=3)
    c.setFillColor(white)
    c.setFont("UI-B", 6.8)
    llm_text = "Shared LLM  ·  openai/gpt-oss-120b  ·  temp 0.2"
    fits(c.stringWidth(llm_text, "UI-B", 6.8) < nw - 22, "LLM bar text too wide")
    c.drawCentredString(cx, llm_top - 10.8, llm_text)
    pw, pg = (nw - 14 - 2 * 11) / 3, 11
    p_top = llm_top - 25
    for i, ab in enumerate(("FAA", "BNCA", "MFAA")):
        px = nx + 7 + i * (pw + pg)
        col = AGENT_COL[ab]
        arrow(c, [(px + pw / 2, p_top), (px + pw / 2, llm_top - 16)], col, lw=0.9, head=3.5)
        box(c, px, p_top, pw, 19, fill=col, stroke=col, r=3)
        c.setFillColor(white)
        c.setFont("UI-B", 8.0)
        c.drawCentredString(px + pw / 2, p_top - 12.8, ab)
        if i < 2:
            arrow(c, [(px + pw + 1.5, p_top - 9.5), (px + pw + pg - 1.5, p_top - 9.5)], BLUE, lw=0.9, head=3.5)
    c.setFillColor(BLUE)
    c.setFont("UI", 6.5)
    cap = "runs FAA → BNCA → MFAA  ·  role-restricted evidence"
    fits(c.stringWidth(cap, "UI", 6.5) < nw - 14, "agent-layer caption too wide")
    c.drawCentredString(cx, y - ah + 9, cap)
    b = y - ah
    y = down(b)
    b = node(y, "Structured evidence-cited claims", "contract- and guard-checked · delivered evidence only", "agent")
    bracket(agents_top, b, "AGENTS PROPOSE", BLUE)
    y = down(b)
    ver_top = y
    b = node(y, "Claim verifier", "re-evaluates every claim with the rule catalog", "other")
    bracket(ver_top, b, "VERIFIES", GREY)
    ver_mid = ver_top - NODE_H / 2
    y = down(b, "FULL")
    ph_top = y
    b = node(y, "Phase B: challenge (FULL only)", "an agent may challenge another's accepted claim", "agent")
    bracket(ph_top, b, "PHASE B", BLUE)
    y = down(b, "FULL")
    det_top = y
    b = node(y, "Challenge resolver", "a challenge can only weaken a claim", "other")
    y = down(b)
    coord_top = y
    b = node(y, "Coordinator", "deterministic decision table D0 – D6", "other")
    coord_mid = coord_top - NODE_H / 2
    y = down(b)
    b = node(y, "Final diagnosis", "benign · malicious_consistent · inconclusive · or D0", "final")
    bracket(det_top, b, "DETERMINISTIC DECISION", GREY)

    # A1 bypass: verifier -> coordinator
    rx = nx + nw + 14
    arrow(c, [(nx + nw, ver_mid), (rx, ver_mid), (rx, coord_mid), (nx + nw + 1, coord_mid)], AMBER,
          lw=1.1, dash=(3, 2))
    c.saveState()
    c.translate(rx + 9, (ver_mid + coord_mid) / 2)
    c.rotate(90)
    c.setFillColor(AMBER)
    c.setFont("UI-B", 6.7)
    c.drawCentredString(0, 0, "A1: skips Phase B and the resolver")
    c.restoreState()

    # Legend
    y = b - 13
    lx = x
    for fill, stroke, text in ((BLUE_L, BLUE, "AI Agent Layer (implemented)"),
                               (GREY_L, GREY, "Integrated deterministic components")):
        box(c, lx, y, 14, 8, fill=fill, stroke=stroke, lw=0.9, r=2)
        c.setFont("UI", 6.8)
        c.setFillColor(INK)
        c.drawString(lx + 18, y - 6.6, text)
        lx += 18 + c.stringWidth(text, "UI", 6.8) + 12
    fits(lx - 12 < x + w, "diagram legend too wide")
    return y - 10


# --------------------------------------------------------------- column C
def column_c(c, x, y, w):
    y = heading(c, 3, "Confirmed Testing Results", x, y, w)
    tiles = [
        ("751 / 756", "offline tests passing", "full suite · 5 known failures · 0 skipped", BLUE, BLUE_L),
        ("1,000", "real validation records", "ingestion, evidence, views, 3,000 prompts", TEAL, TEAL_L),
        ("27", "real cases, scripted agents", "end to end, verifier to coordinator", TEAL, TEAL_L),
        ("2 / 2", "final live FULL runs", "completed · diagnosis matched B2", PURPLE, PURPLE_L),
    ]
    g = 7
    tw, th = (w - g) / 2, 48
    for i, (big, lab, sub, col, fill) in enumerate(tiles):
        tx, ty = x + (i % 2) * (tw + g), y - (i // 2) * (th + g)
        box(c, tx, ty, tw, th, fill=fill, stroke=fill, r=4)
        c.setFillColor(col)
        c.setFont("UI-B", 15)
        c.drawString(tx + 7, ty - 17.5, big)
        c.setFont("UI-B", 7.1)
        c.drawString(tx + 7, ty - 28.5, lab)
        c.setFont("UI", 6.2)
        c.setFillColor(GREY)
        c.drawString(tx + 7, ty - 39.5, sub)
        fits(c.stringWidth(sub, "UI", 6.2) < tw - 10, f"tile text too wide: {sub}")
    y -= 2 * th + g + 9

    rows = [
        ("Real-data ingestion; role-restricted evidence delivery", True, True),
        ("Delivered evidence = the verifier's visibility set", True, False),
        ("Claims parsed, guarded and independently re-verified", True, True),
        ("Citation checks; no labels or keys in prompts or outputs", True, True),
        ("Coordinator diagnosis = B2 and the decision table", True, True),
        ("Retries, request budget and traced D0 failures", True, True),
        ("Phase A and Phase B run with the live model", False, True),
    ]
    c_off, c_live = x + w - 46, x + w - 16
    rh = 14.0
    c.setFillColor(NAVY)
    c.roundRect(x, y - rh, w, rh, 3, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("UI-B", 7.0)
    c.drawString(x + 6, y - 9.6, "What testing confirmed")
    c.drawCentredString(c_off, y - 9.6, "Offline")
    c.drawCentredString(c_live, y - 9.6, "Live")
    y -= rh
    for i, (txt, off, live) in enumerate(rows):
        if i % 2 == 0:
            c.setFillColor(GREY_L)
            c.rect(x, y - rh, w, rh, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont("UI", 6.9)
        c.drawString(x + 6, y - 9.7, txt)
        fits(c.stringWidth(txt, "UI", 6.9) < c_off - x - 18, f"row text too wide: {txt}")
        for flag, cxp in ((off, c_off), (live, c_live)):
            if flag:
                c.setFillColor(TEAL)
                c.circle(cxp, y - 7.0, 3.8, stroke=0, fill=1)
                c.setStrokeColor(white)
                c.setLineWidth(1.0)
                p = c.beginPath()
                p.moveTo(cxp - 1.9, y - 7.1)
                p.lineTo(cxp - 0.4, y - 8.7)
                p.lineTo(cxp + 2.1, y - 5.3)
                c.drawPath(p, stroke=1, fill=0)
            else:
                c.setFillColor(GREY)
                c.setFont("UI", 6.9)
                c.drawCentredString(cxp, y - 9.7, "—")
        y -= rh
    y -= 5
    y -= para(c, ("<b>Offline</b>: scripted LLM responses from a model that reads only the prompts it is sent, with "
                  "real records and the real verifier, resolver and coordinator. <b>Live</b>: the actual OpenRouter "
                  "model (openai/gpt-oss-120b) on 2 real validation cases (7 and 9 requests; 2 retries recovered). "
                  "The live LLM was not run on all 1,000 records. These results show integration correctness, "
                  "not model reliability."),
              x, y, w, style(6.8, color=GREY, leading=8.6)) + 6

    # Validation conclusion
    concl = ("<b>Agent integration validated on real data with documented limitations; broader LLM reliability "
             "is not established.</b>")
    cst = style(7.3, color=TEAL, leading=9.4)
    ch_ = Paragraph(concl, cst).wrap(w - 30, 200)[1] + 10
    box(c, x, y, w, ch_, fill=TEAL_L, stroke=TEAL, lw=0.9, r=4)
    c.setFillColor(TEAL)
    c.circle(x + 11, y - ch_ / 2, 4.6, stroke=0, fill=1)
    c.setStrokeColor(white)
    c.setLineWidth(1.2)
    p = c.beginPath()
    p.moveTo(x + 8.7, y - ch_ / 2 - 0.1)
    p.lineTo(x + 10.5, y - ch_ / 2 - 2.0)
    p.lineTo(x + 13.5, y - ch_ / 2 + 2.1)
    c.drawPath(p, stroke=1, fill=0)
    para(c, concl, x + 22, y - 5, w - 30, cst)
    y -= ch_ + 10

    y = heading(c, 4, "Known Technical Limitations", x, y, w, badge=AMBER)
    items = [
        "<b>Missing-evidence citations (D-1/D-2).</b> FAA, and latently BNCA, cannot name the missing source "
        "record the verifier requires for an evidence-gap claim (R-F3: 104 of 1,000 validation records). The "
        "claim is rejected; the case still completes and its diagnosis is unchanged.",
        "<b>5 offline tests fail.</b> Four document D-1/D-2; one documents a difference between the specified "
        "one-level challenge downgrade and the implemented strength cap.",
        "<b>Small live sample.</b> Final runs 2 / 2; earlier prompt revisions A1 3 / 3, FULL 5 / 9. Retries are "
        "common; one case used all 9 requests; output can reach the 2,000-token cap.",
        "<b>No live challenge.</b> Challenge resolution is validated offline (1,436 probes); no challenge was "
        "raised in the live runs.",
    ]
    st = style(7.2, leading=9.2)
    for it in items:
        c.setFillColor(AMBER)
        c.circle(x + 3, y - 3.8, 1.5, stroke=0, fill=1)
        y -= para(c, it, x + 9, y, w - 9, st) + 3.6
    return y


def main():
    c = canvas.Canvas(str(OUT), pagesize=(W, H))
    c.setTitle(f"ECHO-IoV | {TITLE}: {SUBTITLE}")
    c.setAuthor("ECHO-IoV")
    c.setSubject("Member B AI agent layer: implementation and validation summary")
    header(c)
    top = H - 74
    floor = 32
    wa, wb = 244, 256
    gap = 16
    wc = W - 2 * M - wa - wb - 2 * gap
    xa, xb = M, M + wa + gap
    xc = xb + wb + gap
    ends = [column_a(c, xa, top, wa), column_b(c, xb, top, wb), column_c(c, xc, top, wc)]
    for name, end in zip("ABC", ends):
        fits(end > floor, f"column {name} runs into the footer ({end:.1f} <= {floor})")
    print("column bottoms:", [round(e, 1) for e in ends])
    footer(c)
    c.showPage()
    c.save()
    print(OUT)


if __name__ == "__main__":
    main()
