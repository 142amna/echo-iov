"""Builds the updated Member B report PDF (ReportLab, vector diagram).

Updated version of D:/Projects/echo-iov-reports/build_summary.py (15 Nov 2026): the
layout helpers, colours, fonts and page geometry are kept; content reflects the final
integration (branch benchmark/model-selection, base 6fbd31d, see docs/INTEGRATION_RUNBOOK.md).
Run with a Python that has reportlab:  py -3.12 docs/report_src/build_member_b_final_report.py
"""

from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

OUT = Path(__file__).resolve().parents[1] / "Member_B_AI_Agent_Layer_Final_Implementation.pdf"
TITLE = "Member B — AI Agent Layer: Final Implementation & Next Steps"
BRANCH = "feature/member-b-final-integration"
BASE = "6fbd31d"
IMPL_COMMIT = "43d8dae"     # implementation commit (exists on feature/member-b-final-integration)
PAGES = 3
COMMITTED = IMPL_COMMIT is not None
REF = f"implementation commit {IMPL_COMMIT}" if COMMITTED else f"base commit {BASE}"
FONTS = Path(r"C:\Windows\Fonts")
pdfmetrics.registerFont(TTFont("UI", str(FONTS / "segoeui.ttf")))
pdfmetrics.registerFont(TTFont("UI-B", str(FONTS / "segoeuib.ttf")))
pdfmetrics.registerFont(TTFont("Mono", str(FONTS / "consola.ttf")))
pdfmetrics.registerFontFamily("UI", normal="UI", bold="UI-B", italic="UI", boldItalic="UI-B")

W, H = A4
M = 36                      # page margin
CW = W - 2 * M              # content width

NAVY = HexColor("#16324F")
BLUE = HexColor("#2463C7")
BLUE_L = HexColor("#EAF1FC")
BLUE_M = HexColor("#C9DAF5")
TEAL = HexColor("#0F7B6C")
TEAL_L = HexColor("#E6F4F1")
GREY = HexColor("#5B6573")
GREY_L = HexColor("#F1F3F6")
GREY_M = HexColor("#C5CBD3")
INK = HexColor("#1D2430")
AMBER = HexColor("#9A6200")
AMBER_L = HexColor("#FFF5E1")
AGENT_COL = {"FAA": HexColor("#2463C7"), "BNCA": HexColor("#0F7B6C"), "MFAA": HexColor("#8A3FB0")}


def style(size=8.2, font="UI", color=INK, leading=None, align=TA_LEFT):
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


def arrow(c, pts, color=GREY, lw=1.0, head=5, both=False, dash=None):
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

    def tip(a, b):
        import math
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        l, s = head, head * 0.55
        t = c.beginPath()
        t.moveTo(*b)
        t.lineTo(b[0] - l * math.cos(ang) + s * math.sin(ang), b[1] - l * math.sin(ang) - s * math.cos(ang))
        t.lineTo(b[0] - l * math.cos(ang) - s * math.sin(ang), b[1] - l * math.sin(ang) + s * math.cos(ang))
        t.close()
        c.drawPath(t, stroke=0, fill=1)
    tip(pts[-2], pts[-1])
    if both:
        tip(pts[1], pts[0])
    c.restoreState()


def check(c, cx, cy, r=4.6):
    c.saveState()
    c.setFillColor(TEAL)
    c.circle(cx, cy, r, stroke=0, fill=1)
    c.setStrokeColor(white)
    c.setLineWidth(1.2)
    p = c.beginPath()
    p.moveTo(cx - 2.3, cy - 0.1)
    p.lineTo(cx - 0.5, cy - 2.0)
    p.lineTo(cx + 2.5, cy + 2.1)
    c.drawPath(p, stroke=1, fill=0)
    c.restoreState()


def heading(c, num, text, y, badge=None):
    c.setFillColor(badge or BLUE)
    c.roundRect(M, y - 13, 17, 15, 3, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("UI-B", 9)
    c.drawCentredString(M + 8.5, y - 9, str(num))
    c.setFillColor(NAVY)
    c.setFont("UI-B", 12)
    c.drawString(M + 24, y - 10, text)
    c.setStrokeColor(BLUE_M)
    c.setLineWidth(0.6)
    c.line(M + 24 + c.stringWidth(text, "UI-B", 12) + 8, y - 6, M + CW, y - 6)
    return y - 22


def tag(c, x_right, y, text, fg=TEAL, bg=TEAL_L):
    """Small status pill, right-aligned at x_right (baseline area y)."""
    c.setFont("UI-B", 5.9)
    w = c.stringWidth(text, "UI-B", 5.9) + 8
    c.setFillColor(bg)
    c.roundRect(x_right - w, y - 3, w, 10, 3, stroke=0, fill=1)
    c.setFillColor(fg)
    c.drawString(x_right - w + 4, y, text)
    return w


def footer(c, page):
    c.setStrokeColor(GREY_M)
    c.setLineWidth(0.5)
    c.line(M, 28, W - M, 28)
    c.setFont("UI", 7)
    c.setFillColor(GREY)
    c.drawString(M, 18, f"ECHO-IoV · AI Agent Layer: Final Implementation & Next Steps · branch "
                 f"{BRANCH} · {REF}")
    c.drawRightString(W - M, 18, f"Page {page} of {PAGES}")


def page_band(c):
    c.setFillColor(NAVY)
    c.rect(0, H - 26, W, 26, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("UI-B", 8.5)
    c.drawString(M, H - 17, "ECHO-IoV  |  " + TITLE)


# ===================================================================== page 1
def page1(c):
    # Title band
    c.setFillColor(NAVY)
    c.rect(0, H - 92, W, 92, stroke=0, fill=1)
    c.setFillColor(BLUE)
    c.rect(0, H - 95, W, 3, stroke=0, fill=1)
    c.setFillColor(HexColor("#9FC0EE"))
    c.setFont("UI-B", 8.5)
    c.drawString(M, H - 30, "ECHO-IoV  ·  EVIDENCE-GROUNDED COLLABORATIVE DIAGNOSIS OF VEHICULAR FORWARDING")
    c.setFillColor(white)
    size = 19
    while c.stringWidth(TITLE, "UI-B", size) > CW and size > 14:
        size -= 0.5
    c.setFont("UI-B", size)
    c.drawString(M, H - 55, TITLE)
    c.setFont("UI", 8.8)
    c.setFillColor(HexColor("#D6E2F3"))
    c.drawString(M, H - 75, (f"Branch {BRANCH}  ·  implementation commit {IMPL_COMMIT} (base {BASE} = "
                             "integration/b-c)  ·  November 2026") if COMMITTED else
                 (f"Branch {BRANCH}  ·  base commit {BASE} (= integration/b-c) + uncommitted "
                  "integration changes  ·  November 2026"))

    y = H - 118
    y = heading(c, 1, "Member B's Contribution", y)
    h = para(c, (
        "Responsibility: implementing and integrating the <b>LLM agent layer</b> of ECHO-IoV. Three "
        "specialised agents read <b>role-restricted evidence</b> for one monitoring case and <b>propose "
        "structured, evidence-cited claims</b>. Agents never evaluate rules or decide a diagnosis: "
        "every claim is re-checked by the deterministic Python verifier, and the final decision is made "
        "by the coordinator (<i>agents propose, Python decides</i>). The layer now runs on real "
        "dataset cases through the complete pipeline."), M, y, CW, style(8.8, leading=12))
    y -= h + 9

    cards = [
        ("FAA", "Forwarding Analysis Agent",
         "What did the forwarding evidence show, and do observers and counters agree?",
         "Loss figures, local watchdog counts, end-to-end counters, independent-watchdog summary",
         "None (default view only)",
         "R-F1 loss band · R-F2 local vs end-to-end · R-F3 observer agreement",
         "observation · evidence_gap"),
        ("BNCA", "Benign Network Conditions Agent",
         "Can ordinary network conditions explain the observed loss?",
         "Loss figures, queue, link RSSI and mobility (summaries and series)",
         "None (default view only)",
         "R-B1 weak link · R-B2/R-B3 congestion · R-B4 mobility · R-B5 normal operation",
         "benign_explanation · observation (R-B2) · evidence_gap"),
        ("MFAA", "Malicious Forwarding Analysis Agent",
         "Is the loss consistent with a malicious pattern after benign causes are checked?",
         "Loss figures, history (reputation, PoR), mobility summaries, end-to-end counters; "
         "null missing-source records",
         "Up to 2 of: EXT_WATCHDOGS, QUEUE, LINK summaries (MOBILITY denied)",
         "R-M1 blackhole pattern · R-M2 unexplained partial loss · R-M3 adverse history (weak)",
         "malicious_pattern · evidence_gap"),
    ]
    gap = 10
    cw = (CW - 2 * gap) / 3
    ch = 214
    lab = style(6.6, "UI-B", GREY)
    val = style(7.6, leading=9.6)
    for i, (ab, name, q, sees, req, rules, claims) in enumerate(cards):
        x = M + i * (cw + gap)
        col = AGENT_COL[ab]
        box(c, x, y, cw, ch, fill=white, stroke=GREY_M)
        c.setFillColor(col)
        c.roundRect(x, y - 34, cw, 34, 5, stroke=0, fill=1)
        c.rect(x, y - 34, cw, 8, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("UI-B", 13)
        c.drawString(x + 9, y - 17, ab)
        c.setFont("UI", 7.6)
        c.drawString(x + 9, y - 28, name)
        yy = y - 42
        for label, text in (("QUESTION", f"<i>{q}</i>"), ("SEES BY DEFAULT", sees),
                            ("MAY REQUEST (ToolBackend)", req), ("RULES DESCRIBED", rules),
                            ("CLAIM TYPES", f"<font name='Mono' size='7'>{claims}</font>")):
            yy -= para(c, label, x + 9, yy, cw - 18, lab) + 1
            yy -= para(c, text, x + 9, yy, cw - 18, val) + 5
        assert yy > y - ch + 2, f"{ab} card content overflows its box"
    y -= ch + 22

    y = heading(c, 2, "Completed Implementation", y)
    tw = (CW - gap) / 2
    # key for the status pills, right-aligned on the heading rule (white backing)
    key = [("NEW", TEAL, TEAL_L, "added in the final integration"),
           ("UPDATED", BLUE, BLUE_L, "extended since the first report")]
    c.setFont("UI-B", 5.9)
    pills = [c.stringWidth(p, "UI-B", 5.9) + 8 for p, *_ in key]
    texts = [c.stringWidth(t, "UI", 6.8) for *_, t in key]
    total = sum(pills) + sum(texts) + 4 * len(key) + 10 * (len(key) - 1)
    kx, ky = M + CW - total, y + 13.5
    c.setFillColor(white)
    c.rect(kx - 6, ky - 4, total + 6, 12, stroke=0, fill=1)
    for (p, fg, bg, t), pw, tw_ in zip(key, pills, texts):
        tag(c, kx + pw, ky, p, fg=fg, bg=bg)
        c.setFont("UI", 6.8)
        c.setFillColor(GREY)
        c.drawString(kx + pw + 4, ky, t)
        kx += pw + 4 + tw_ + 10
    tiles = [
        ("Three specialised agents", "UPDATED",
         "One <b>Agent</b> class with three role configurations; same code path, different question, "
         "evidence view, rules and claim types. The guard also enforces the claim type each rule allows.",
         "roles.py · agent.py"),
        ("One shared GPT-OSS 120B model", "UPDATED",
         "One OpenRouter client (<font name='Mono'>openai/gpt-oss-120b</font>, JSON-schema output). "
         "<font name='Mono'>complete()</font> never raises: provider or malformed replies become "
         "<font name='Mono'>model_unavailable</font> / <font name='Mono'>invalid_json</font> (fix D-3).",
         "llm_client.py · config/*.yaml"),
        ("Role prompts, rule policy and guidance", "UPDATED",
         "Rule descriptions plus the frozen thresholds (rule_policy), never rule outcomes. Citation, "
         "evidence-gap, observation and R-M3 guidance verified against the verifier on 1,000 real cases.",
         "prompts/*.md · prompts.py · policy.py"),
        ("Controlled evidence retrieval", None,
         "Requests run through the existing <b>ToolBackend</b>: allow-list, per-agent groups, budget of 2 "
         "calls, every call logged; denials never expand access. Delivered IDs become verifier visibility.",
         "agent.py → evidence/tools.py"),
        ("Structured, evidence-grounded claims", "UPDATED",
         "Pydantic contracts (bc-claims-1: rule_outcome, rule_variant, null strength for observations); "
         "Python guard on roles and citations; 1 retry; max 9 requests per case including retries.",
         "contracts.py · agent.py"),
        ("Rejection diagnostics & retry feedback", "NEW",
         "Rejected attempts record allowlisted, bounded, redacted fields (claim index, rule, type, outcome, "
         "undelivered IDs); the retry names the failed claim and its allowed outcomes. No raw replies logged.",
         "agent.py"),
        ("Phase A and optional Phase B", "UPDATED",
         "Phase A: FAA → BNCA → MFAA, then the real verifier. Phase B (FULL only): agents that see other "
         "agents' accepted diagnostic claims may challenge once; the resolver can only weaken claims.",
         "workflow.py"),
        ("End-to-end runner & real data", "NEW",
         "Real dataset → loader → agents → verifier → resolver → coordinator → saved outputs. Runner "
         "extended with <font name='Mono'>--case-id</font>, ECHO_DATASET, summary.txt; loader null fix (D-4).",
         "runner.py · loader.py · run_diagnosis.py"),
    ]
    th = 74
    for i, (t, status, d, f) in enumerate(tiles):
        x = M + (i % 2) * (tw + gap)
        yt = y - (i // 2) * (th + 11)
        box(c, x, yt, tw, th, fill=GREY_L, stroke=GREY_L)
        c.setFillColor(BLUE)
        c.rect(x, yt - th, 3, th, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.circle(x + 15, yt - 11.5, 5.2, stroke=0, fill=1)
        c.setStrokeColor(white)
        c.setLineWidth(1.3)
        pth = c.beginPath()
        pth.moveTo(x + 12.4, yt - 11.6)
        pth.lineTo(x + 14.5, yt - 13.8)
        pth.lineTo(x + 17.8, yt - 9.2)
        c.drawPath(pth, stroke=1, fill=0)
        c.setFillColor(NAVY)
        c.setFont("UI-B", 9)
        c.drawString(x + 25, yt - 14.5, t)
        title_end = x + 25 + c.stringWidth(t, "UI-B", 9)
        assert title_end < x + tw - 52, f"title collides with its status pill: {t}"
        if status == "NEW":
            tag(c, x + tw - 8, yt - 14.5, "NEW")
        elif status == "UPDATED":
            tag(c, x + tw - 8, yt - 14.5, "UPDATED", fg=BLUE, bg=BLUE_L)
        para(c, d, x + 11, yt - 21, tw - 18, style(7.5, leading=9.6))
        c.setFont("Mono", 6.4)
        c.setFillColor(GREY)
        c.drawRightString(x + tw - 8, yt - th + 6, f)
    footer(c, 1)


# ===================================================================== page 2
def diagram(c, top):
    X0, X1 = M, M + CW
    lab = style(7.2, leading=9)
    small = style(6.6, color=GREY, leading=8.2)

    # Shared LLM bar
    llm_x, llm_w = X0 + 134, CW - 134
    box(c, llm_x, top, llm_w, 34, fill=NAVY, stroke=NAVY)
    c.setFillColor(white)
    c.setFont("UI-B", 9.5)
    c.drawString(llm_x + 10, top - 14, "Shared LLM  ·  OpenRouter  ·  openai/gpt-oss-120b")
    c.setFont("UI", 7)
    c.setFillColor(HexColor("#C9D7EA"))
    c.drawString(llm_x + 10, top - 26,
                 "one client for all agents  ·  JSON-schema output  ·  temperature 0.2  ·  seed 1  ·  "
                 "max 9 requests per case incl. retries")

    # Left column: input + reused components
    lx, lw = X0, 120
    y_in = top - 52
    box(c, lx, y_in, lw, 50, fill=BLUE_L, stroke=BLUE, lw=1)
    para(c, "<b>prepare_case()</b>", lx + 7, y_in - 6, lw - 12, style(7.6, color=BLUE))
    para(c, "loader output (A) → leakage guard → evidence registry, 29 records", lx + 7, y_in - 18,
         lw - 12, lab)
    y_rv = y_in - 64
    box(c, lx, y_rv, lw, 46, fill=GREY_L, stroke=GREY, lw=0.9)
    para(c, "<b>Role views</b> <font size='6.5' color='#5B6573'>(existing, A)</font>",
         lx + 7, y_rv - 6, lw - 12, style(7.6))
    para(c, "default view per agent; deny by default", lx + 7, y_rv - 18, lw - 12, lab)
    y_tb = y_rv - 60
    box(c, lx, y_tb, lw, 52, fill=GREY_L, stroke=GREY, lw=0.9)
    para(c, "<b>ToolBackend</b> <font size='6.5' color='#5B6573'>(existing, A)</font>",
         lx + 7, y_tb - 6, lw - 12, style(7.6))
    para(c, "allow-list · per-agent groups · budget 2 · call log", lx + 7, y_tb - 18, lw - 12, lab)
    arrow(c, [(lx + lw / 2, y_in - 50), (lx + lw / 2, y_rv)], GREY)

    # Agent layer container
    ax, aw = llm_x, llm_w
    a_top, a_h = top - 52, 210
    box(c, ax, a_top, aw, a_h, fill=BLUE_L, stroke=BLUE, lw=1.2, r=7)
    c.setFillColor(BLUE)
    c.setFont("UI-B", 8)
    c.drawRightString(ax + aw - 9, a_top - a_h + 7, "AGENT LAYER  ·  AgentLayer  (Member B)")
    gap = 9
    bw = (aw - 16 - 2 * gap) / 3
    b_top, b_h = a_top - 10, 92
    agents = [
        ("FAA", "Loss figures · watchdog counts · counters · independent summary", "R-F1 · R-F2 · R-F3",
         "observation"),
        ("BNCA", "Queue · link · mobility (summaries + series)", "R-B1 … R-B5",
         "benign_explanation · observation"),
        ("MFAA", "Loss figures · history · mobility · counters (+ requested)", "R-M1 · R-M2 · R-M3",
         "malicious_pattern"),
    ]
    centers = {}
    for i, (ab, view, rules, ct) in enumerate(agents):
        bx = ax + 8 + i * (bw + gap)
        centers[ab] = bx + bw / 2
        col = AGENT_COL[ab]
        box(c, bx, b_top, bw, b_h, fill=white, stroke=col, lw=1.1)
        c.setFillColor(col)
        c.roundRect(bx, b_top - 17, bw, 17, 5, stroke=0, fill=1)
        c.rect(bx, b_top - 17, bw, 6, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("UI-B", 9)
        c.drawCentredString(bx + bw / 2, b_top - 12.5, ab)
        yy = b_top - 22
        for k, v in (("view", view), ("rules", rules), ("claims", f"{ct} · evidence_gap")):
            yy -= para(c, f"<font color='#5B6573'>{k}:</font> {v}", bx + 6, yy, bw - 10,
                       style(6.9, leading=8.6)) + 2.5
        # LLM link
        arrow(c, [(bx + bw / 2, b_top), (bx + bw / 2, top - 34)], col, lw=1.1, head=4.5, both=True)

    # Default-view feed (role views -> container)
    arrow(c, [(lx + lw, y_rv - 23), (ax, y_rv - 23)], GREY, lw=1.1)

    # Tool lane to MFAA only
    lane_y = b_top - b_h - 16
    mfaa_c = centers["MFAA"]
    arrow(c, [(lx + lw, y_tb - 26), (ax + 4, y_tb - 26), (ax + 4, lane_y), (mfaa_c, lane_y),
              (mfaa_c, b_top - b_h)], AGENT_COL["MFAA"], lw=1.1)
    para(c, "MFAA requests only: EXT_WATCHDOGS / QUEUE / LINK summary (max 2) "
            "· FAA and BNCA have no requestable groups", ax + 10, lane_y - 3, aw - 20,
         style(6.6, color=AGENT_COL["MFAA"], leading=8))

    # Per-agent pipeline strip
    s_top = lane_y - 18
    steps = ["Role prompt\n(view · rules · rule_policy)", "Shared LLM call\n(JSON schema)",
             "Python guard\ncontract · role · citations", "Structured claims\n+ visible evidence IDs"]
    sw = (aw - 16 - 3 * 14) / 4
    for i, s in enumerate(steps):
        sx = ax + 8 + i * (sw + 14)
        box(c, sx, s_top, sw, 34, fill=white, stroke=BLUE_M)
        l1, l2 = s.split("\n")
        c.setFillColor(NAVY)
        c.setFont("UI-B", 7.2)
        c.drawCentredString(sx + sw / 2, s_top - 13, l1)
        c.setFont("UI", 6.5)
        c.setFillColor(GREY)
        c.drawCentredString(sx + sw / 2, s_top - 24, l2)
        if i < 3:
            arrow(c, [(sx + sw + 1, s_top - 17), (sx + sw + 13, s_top - 17)], BLUE, head=4)
    c.setFont("UI", 6.4)
    c.setFillColor(BLUE)
    caption = ("Same processing for every agent  ·  invalid reply → 1 retry with structured feedback "
               "→ otherwise D0 (diagnostics redacted)")
    assert c.stringWidth(caption, "UI", 6.4) < aw - 16, "strip caption overflows the agent layer"
    c.drawString(ax + 8, s_top - 43, caption)

    # Phase A output bar
    pa_top = a_top - a_h - 18
    arrow(c, [(ax + aw / 2, a_top - a_h), (ax + aw / 2, pa_top)], BLUE, lw=1.2)
    box(c, X0, pa_top, CW, 30, fill=BLUE, stroke=BLUE)
    c.setFillColor(white)
    c.setFont("UI-B", 8.6)
    c.drawString(X0 + 10, pa_top - 13, "PHASE A OUTPUT  →  deterministic verification")
    c.setFont("UI", 7.2)
    c.drawString(X0 + 10, pa_top - 24, "per agent: structured claims  ·  frozen visible evidence IDs  ·  "
                 "errors and rejection diagnostics  ·  tokens, requests and trace events")

    # Component chain (now connected to the real components)
    ch_top = pa_top - 56
    bw4, g4 = 112, (CW - 4 * 112) / 3
    chain = [
        ("Verifier", "verify_claims()", "reused", "Member C · connected"),
        ("Phase B (FULL)", "challenge / no_action", "impl", "Member B · shared LLM"),
        ("Challenge resolver", "resolve()", "reused", "Member C · connected"),
        ("Coordinator", "D0–D6 → diagnosis", "reused", "Member C · connected"),
    ]
    xs = []
    for i, (t, sub, kind, note) in enumerate(chain):
        bx = X0 + i * (bw4 + g4)
        xs.append(bx)
        if kind == "impl":
            box(c, bx, ch_top, bw4, 50, fill=BLUE_L, stroke=BLUE, lw=1.2)
            tc = BLUE
        else:
            box(c, bx, ch_top, bw4, 50, fill=GREY_L, stroke=GREY, lw=0.9)
            tc = NAVY
        c.setFillColor(tc)
        c.setFont("UI-B", 8.4)
        c.drawCentredString(bx + bw4 / 2, ch_top - 15, t)
        c.setFont("Mono", 6.6)
        c.drawCentredString(bx + bw4 / 2, ch_top - 27, sub)
        c.setFont("UI", 6.3)
        c.setFillColor(BLUE if kind == "impl" else GREY)
        c.drawCentredString(bx + bw4 / 2, ch_top - 40, note)
    arrow(c, [(xs[0] + bw4 / 2, pa_top - 30), (xs[0] + bw4 / 2, ch_top)], GREY, lw=1.1)
    para(c, "claims + visible IDs", xs[0] + bw4 / 2 + 4, pa_top - 34, 90, small)
    for i in range(3):
        x_a, x_b = xs[i] + bw4, xs[i + 1]
        arrow(c, [(x_a + 1, ch_top - 25), (x_b - 1, ch_top - 25)],
              BLUE if i == 0 else GREY, lw=1.1)
    para(c, ("<b>Flow:</b> Phase A claims → verified claims → Phase B challenges (FULL only) → resolved "
             "claim results → coordinator diagnosis. A1 skips Phase B and the resolver; B2 is the rules-only "
             "comparator. One frozen Thresholds instance is shared by agents, verifier, resolver and "
             "coordinator. The C runner (extended by B) writes traces, predictions, failures and summary.txt. "
             "Any agent or component failure gives status execution_failed (D0); the agent layer never "
             "produces a diagnosis."), X0, ch_top - 56, CW, style(6.8, color=GREY, leading=8.8))

    # Legend
    ly = ch_top - 94
    items = [("impl", "Implemented by Member B (agent layer)"),
             ("reused", "Existing component by Member A or C, connected and reused")]
    x = X0
    for kind, text in items:
        if kind == "impl":
            box(c, x, ly, 18, 10, fill=BLUE_L, stroke=BLUE, lw=1, r=2)
        else:
            box(c, x, ly, 18, 10, fill=GREY_L, stroke=GREY, lw=0.9, r=2)
        c.setFont("UI", 7)
        c.setFillColor(INK)
        c.drawString(x + 23, ly - 8, text)
        x += 23 + c.stringWidth(text, "UI", 7) + 18
    return ly - 14


def page2(c):
    page_band(c)
    y = H - 44
    y = heading(c, 3, "Agent Architecture", y)
    y = diagram(c, y - 2)
    y -= 8
    y = heading(c, 4, "Implementation Validation", y)

    tiles = [
        ("751 / 756", "offline tests passing", "Full suite, 0 skipped · 5 known failures track open team "
         "decisions (D-1/D-2, challenge-strength wording)", BLUE, BLUE_L),
        ("1,000", "real validation cases", "Loader → evidence → views → 3,000 prompts checked; "
         "scripted agents end-to-end on 27 real cases", TEAL, TEAL_L),
        ("2 / 2", "final live FULL runs = B2", "openai/gpt-oss-120b · real cases · both D4 · 7 and 9 "
         "requests · measured ≈ US$0.004", TEAL, TEAL_L),
        (BRANCH, "integration branch",
         (f"implementation commit {IMPL_COMMIT} · base {BASE} · no keys or data committed" if COMMITTED else
          f"base {BASE} = integration/b-c · changes not yet committed · no keys or data in outputs"),
         NAVY, GREY_L),
    ]
    gap = 8
    tw = (CW - 3 * gap) / 4
    th = 62
    for i, (big, lab, sub, col, fill) in enumerate(tiles):
        x = M + i * (tw + gap)
        box(c, x, y, tw, th, fill=fill, stroke=fill)
        c.setFillColor(col)
        size = 15 if len(big) < 10 else 10.5
        while c.stringWidth(big, "UI-B", size) > tw - 14:
            size -= 0.25
        c.setFont("UI-B", size)
        c.drawString(x + 8, y - 19, big)
        c.setFont("UI-B", 7.4)
        c.drawString(x + 8, y - 30, lab)
        sh_ = para(c, sub, x + 8, y - 34, tw - 14, style(6.6, color=GREY, leading=8.2))
        assert 34 + sh_ < th - 2, f"tile text overflows: {big}"
    y -= th + 10

    rows = [
        ("Contract schema, enums and role restrictions (rules, claim types, causes)", "yes", "yes"),
        ("Real dataset → loader → evidence → agent views; no label leakage in prompts or outputs", "yes", "yes"),
        ("Citations limited to delivered evidence; fabricated IDs refused by the guard", "yes", "yes"),
        ("MFAA evidence requests via ToolBackend (granted, budget 2 / 2)", "yes", "yes"),
        ("Claims checked by the real verifier; diagnosis = B2 and the documented decision table", "yes", "yes"),
        ("Phase B with the real challenge resolver; challenges never strengthen claims", "yes", "yes*"),
        ("Retries with structured feedback; 9-request budget; persistent failure gives D0", "yes", "yes"),
        ("Provider/client errors, fenced JSON, null fields, batch isolation, redaction", "yes", "—"),
    ]
    col_w = [CW - 150, 75, 75]
    rh = 15
    c.setFillColor(NAVY)
    c.roundRect(M, y - rh, CW, rh, 3, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("UI-B", 7.4)
    c.drawString(M + 8, y - 9.5, "What was validated")
    c.drawCentredString(M + col_w[0] + col_w[1] / 2, y - 9.5, "Offline (scripted)")
    c.drawCentredString(M + col_w[0] + col_w[1] + col_w[2] / 2, y - 9.5, "Live model")
    y -= rh
    for i, (what, mock, live) in enumerate(rows):
        if i % 2 == 0:
            c.setFillColor(GREY_L)
            c.rect(M, y - rh, CW, rh, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont("UI", 7.4)
        c.drawString(M + 8, y - 10.3, what)
        for j, v in enumerate((mock, live)):
            cx = M + col_w[0] + sum(col_w[1:1 + j]) + col_w[1 + j] / 2
            if v.startswith("yes"):
                check(c, cx - (3 if v.endswith("*") else 0), y - 7.5)
                if v.endswith("*"):
                    c.setFillColor(TEAL)
                    c.setFont("UI-B", 8)
                    c.drawString(cx + 4, y - 10.8, "*")
            else:
                c.setFillColor(GREY)
                c.setFont("UI", 7.4)
                c.drawCentredString(cx, y - 10.3, "not tested live")
        y -= rh
    y -= 5
    para(c, ("<b>Offline (scripted)</b> = real data and the real verifier, resolver and coordinator, with a "
             "deterministic scripted model that reads only the prompts it is sent. <b>Live</b> = the real model "
             "on real validation cases: final revision FULL 2 / 2 completed and matched B2 (c_fb3352bb5e: 7 "
             "requests, 6 / 6 expected claims accepted; c_228f18bf06: 9 requests, 2 recovered retries). Across "
             "all prompt revisions: A1 3 / 3 and FULL 7 / 11 completed; every failure ended as a recorded D0. "
             "* Phase B ran live for all three agents but no challenge was raised. Live samples are small and "
             "do not establish model reliability."),
         M, y, CW, style(6.8, color=GREY, leading=8.8))
    footer(c, 2)


# ===================================================================== page 3
def step_block(c, x, y, w, h, num, title_lines, bullets, builds_on, note=None, label="PLANNED"):
    box(c, x, y, w, h, fill=white, stroke=AMBER, lw=1.1, r=6, dash=(4, 2.5))
    head_h = 26 + 11 * len(title_lines)
    c.setFillColor(AMBER_L)
    c.roundRect(x + 1, y - head_h, w - 2, head_h - 1, 5, stroke=0, fill=1)
    c.setFillColor(AMBER)
    c.circle(x + 18, y - 19, 10, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("UI-B", 11)
    c.drawCentredString(x + 18, y - 23, str(num))
    c.setFillColor(AMBER)
    c.setFont("UI-B", 6.6)
    c.drawString(x + 35, y - 13, f"STEP {num}  ·  {label}")
    c.setFillColor(NAVY)
    c.setFont("UI-B", 9.6)
    for k, line in enumerate(title_lines):
        c.drawString(x + 35, y - 26 - 11 * k, line)
    yy = y - head_h - 9
    body = style(8.1, leading=10.8)
    for b in bullets:
        c.setFillColor(AMBER)
        c.circle(x + 13, yy - 4.7, 1.8, stroke=0, fill=1)
        yy -= para(c, b, x + 20, yy, w - 30, body) + 4.5
    if note:
        nst = style(7.4, color=AMBER, leading=9.6)
        nh = Paragraph(note, nst).wrap(w - 32, 200)[1] + 9
        yy -= 1
        box(c, x + 10, yy, w - 20, nh, fill=AMBER_L, stroke=AMBER_L, r=3)
        para(c, note, x + 16, yy - 4.5, w - 32, nst)
        yy -= nh
    # "builds on" footer: what already exists, in the completed-work colour
    bst = style(7.1, color=TEAL, leading=9.2)
    bh = Paragraph(builds_on, bst).wrap(w - 24, 200)[1]
    assert yy > y - h + bh + 16, f"step {num} content overflows its box"
    c.setStrokeColor(GREY_M)
    c.setLineWidth(0.5)
    c.line(x + 10, y - h + bh + 14, x + w - 10, y - h + bh + 14)
    para(c, builds_on, x + 12, y - h + bh + 8, w - 24, bst)


def page3(c):
    page_band(c)
    y = H - 44
    y = heading(c, 5, "Remaining Issues & Next Steps", y, badge=AMBER)
    handoff = ("Only review of the committed handoff branch (Step 2) remains before handoff"
               if COMMITTED else "Only committing and reviewing the changes (Step 2) is required before handoff")
    h = para(c, ("Member B's integration work is <b>complete</b>: the pipeline runs end to end on real data "
                 f"through one entry point. {handoff}; the other items are <b>non-blocking</b>. Steps 1 and 2 "
                 "can run <b>in parallel</b>, and Step 3 is owned by the next team member."),
             M, y, CW, style(8.6, leading=11.5))
    y -= h + 24

    # ---- roadmap geometry
    top = y
    col_a, col_b, col_c = 104, 226, 147
    g = (CW - col_a - col_b - col_c) / 2
    xa, xb, xc = M, M + col_a + g, M + col_a + g + col_b + g
    sh, sh2, sgap = 214, 158, 18
    total_h = sh + sgap + sh2
    mid = top - total_h / 2

    # Completed node
    nh_ = 132
    ntop = mid + nh_ / 2
    box(c, xa, ntop, col_a, nh_, fill=TEAL_L, stroke=TEAL, lw=1.1)
    check(c, xa + col_a / 2, ntop - 20, r=7.5)
    c.setFillColor(TEAL)
    c.setFont("UI-B", 8.6)
    c.drawCentredString(xa + col_a / 2, ntop - 42, "COMPLETED")
    node_ref = f"commit {IMPL_COMMIT}" if COMMITTED else f"base {BASE}"
    para(c, f"<b>AI agent layer + integration</b><br/>sections 1–4<br/>feature/member-b-<br/>final-integration"
            f"<br/>{node_ref}",
         xa + 8, ntop - 50, col_a - 16, style(7.3, leading=9.8, align=1))

    # "In parallel" bracket over steps 1 and 2
    label = "STEPS 1 AND 2 CAN RUN IN PARALLEL"
    c.setFillColor(AMBER)
    c.setFont("UI-B", 6.8)
    c.drawCentredString(xb + col_b / 2, top + 7, label)
    lw_ = c.stringWidth(label, "UI-B", 6.8)
    c.setStrokeColor(AMBER)
    c.setLineWidth(0.8)
    c.line(xb, top + 9.5, xb + col_b / 2 - lw_ / 2 - 6, top + 9.5)
    c.line(xb + col_b / 2 + lw_ / 2 + 6, top + 9.5, xb + col_b, top + 9.5)
    c.line(xb, top + 9.5, xb, top + 4)
    c.line(xb + col_b, top + 9.5, xb + col_b, top + 4)

    step_block(c, xb, top, col_b, sh, 1, ["Evidence-Policy Decisions"],
               ["<b>D-1 / D-2:</b> FAA (R-F3, 10.4% of validation cases) and, latently, BNCA cannot name "
                "the missing source record the verifier requires for an evidence-gap claim.",
                "Only MFAA receives missing source records (approved MFAA access policy); extending "
                "this to FAA/BNCA needs <b>Members A and C</b>.",
                "Rule-design notes for <b>Member C</b>: challenge downgrade wording, missing-input "
                "naming (R-B1), qo threshold tie-break."],
               "Effect today: the gap claim is rejected, the case still completes and the diagnosis is "
               "unchanged. Four failing tests track D-1/D-2.",
               label="TEAM DECISION")
    step_block(c, xb, top - sh - sgap, col_b, sh2, 2, ["Handoff Actions (Member B)"],
               [(f"Integration changes are <b>committed</b> (implementation commit {IMPL_COMMIT}) on "
                 "the handoff branch, ready for <b>pull-request review</b>.") if COMMITTED else
                ("<b>Commit and review</b> the integration changes (8 modified files, new tests and "
                 "docs), then share the branch."),
                "Hand over <font name='Mono'>docs/INTEGRATION_RUNBOOK.md</font>: commands, outputs, "
                "tests and known limitations."],
               "Builds on: one entry point (scripts/run_diagnosis.py), 751 / 756 offline tests, "
               "2 / 2 final live FULL runs.",
               label="BEFORE HANDOFF")
    s3h = 214
    step_block(c, xc, mid + s3h / 2, col_c, s3h, 3, ["Final Evaluation", "& Reporting"],
               ["Measure <b>model reliability</b> on a larger sample (retries, 9-request budget, "
                "2,000-token cap).",
                "Benchmarking and <b>FULL / A1 / B2</b> comparison with scoring and metrics.",
                "Final project report."],
               "Builds on: runner outputs (predictions, traces, summary.txt) and the validated "
               "agent layer.",
               label="NEXT MEMBER")

    # Fork (completed -> 1 and 2) and merge (1 and 2 -> 3)
    y1, y2 = top - sh / 2, top - sh - sgap - sh2 / 2
    fx = xa + col_a + g / 2
    c.setStrokeColor(AMBER)
    c.setLineWidth(1.4)
    c.line(xa + col_a, mid, fx, mid)
    c.line(fx, y1, fx, y2)
    arrow(c, [(fx, y1), (xb - 1, y1)], AMBER, lw=1.4)
    arrow(c, [(fx, y2), (xb - 1, y2)], AMBER, lw=1.4)
    mx = xb + col_b + g / 2
    c.setStrokeColor(AMBER)
    c.setLineWidth(1.4)
    c.line(xb + col_b, y1, mx, y1)
    c.line(xb + col_b, y2, mx, y2)
    c.line(mx, y1, mx, y2)
    arrow(c, [(mx, mid), (xc - 1, mid)], AMBER, lw=1.4)
    for (px, py) in ((fx, mid), (mx, mid)):
        c.setFillColor(white)
        c.setStrokeColor(AMBER)
        c.setLineWidth(1.2)
        c.circle(px, py, 2.8, stroke=1, fill=1)
    y = top - total_h - 30

    # Issue table
    rows = [("D-1 / D-2 evidence-gap naming", "Evidence-policy dependency",
             "No: claim rejected, case completes (Members A, C)"),
            ("Challenge strength; missing-input naming; qo", "Rule design / documentation",
             "No: semantics preserved, documented (Member C)"),
            ("Retries, output cap, no per-request cost", "Model reliability",
             "No: to be measured in final evaluation (next member)"),
            (("Review of the handoff branch", "Handoff action", "Pending: pull-request review (Member B)")
             if COMMITTED else
             ("Uncommitted integration changes", "Handoff action",
              "Yes: commit and review before handoff (Member B)"))]
    cws = [178, 122, CW - 300]
    rh = 20
    c.setFillColor(NAVY)
    c.roundRect(M, y - rh, CW, rh, 3, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("UI-B", 7.6)
    for txt, x0 in zip(("Open item", "Type", "Blocking? (owner)"),
                       (M, M + cws[0], M + cws[0] + cws[1])):
        c.drawString(x0 + 8, y - 12, txt)
    y -= rh
    dst = style(7.6, leading=9.8)
    for i, (a, b_, d) in enumerate(rows):
        dh = max(rh, Paragraph(d, dst).wrap(cws[2] - 16, 100)[1] + 9)
        if i % 2 == 0:
            c.setFillColor(AMBER_L)
            c.rect(M, y - dh, CW, dh, stroke=0, fill=1)
        c.setFillColor(NAVY)
        c.setFont("UI-B", 7.5)
        c.drawString(M + 8, y - 12, a)
        c.setFillColor(INK)
        c.setFont("UI", 7.4)
        c.drawString(M + cws[0] + 8, y - 12, b_)
        para(c, d, M + cws[0] + cws[1] + 8, y - 5, cws[2] - 16, dst)
        y -= dh
    y -= 24

    # Legend + scope note
    x = M
    for kind, text in (("done", "Completed work (sections 1–4)"),
                       ("plan", "Open item — owner shown")):
        if kind == "done":
            box(c, x, y, 18, 10, fill=TEAL_L, stroke=TEAL, lw=1, r=2)
        else:
            box(c, x, y, 18, 10, fill=AMBER_L, stroke=AMBER, lw=1, r=2, dash=(3, 2))
        c.setFont("UI", 7.2)
        c.setFillColor(INK)
        c.drawString(x + 23, y - 8, text)
        x += 23 + c.stringWidth(text, "UI", 7.2) + 22
    y -= 26
    para(c, ("<b>Scope note.</b> This is Member B's implementation and integration report, not the "
             "project evaluation. Figures come from docs/INTEGRATION_RUNBOOK.md and the executed tests "
             "and runs. The verifier, challenge resolver and coordinator (Member C) and the loader, "
             "evidence store and views (Member A) are reused without changing their rules, thresholds "
             "or decision policy. No accuracy, benchmark or reliability rate is claimed."
             + (f" Implementation commit {IMPL_COMMIT}; this PDF is added in the follow-up documentation "
                "commit on the same branch." if COMMITTED else "")),
         M, y, CW, style(7.6, color=GREY, leading=10))
    footer(c, 3)


def main():
    c = canvas.Canvas(str(OUT), pagesize=A4)
    c.setTitle("ECHO-IoV | " + TITLE)
    c.setAuthor("ECHO-IoV")
    c.setSubject("FAA, BNCA and MFAA agent layer: final implementation, integration and next steps")
    page1(c)
    c.showPage()
    page2(c)
    c.showPage()
    page3(c)
    c.showPage()
    c.save()
    print(OUT)


if __name__ == "__main__":
    main()
