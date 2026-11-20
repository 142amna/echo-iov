"""Batch 3: prompt guidance <-> verifier alignment, and guidance presence in prompts.

ALIGNMENT tests transcribe the citation guidance written in prompts/*.md into a small,
independent builder (GUIDED_CITATIONS below). The builder reads only evidence VALUES
that the owning agent receives and the frozen thresholds; it never reads rule-catalog
proofs. The real verifier then judges each guided claim. A disagreement between the
prompt guidance and the verifier therefore fails here.
REAL = validation records; SYNTHETIC = test_stage4.fixture cases (degraded variants).
"""
import collections
import re

import pytest

from fixtures.b_realdata import DATA, THRESHOLDS, BUDGETS, real_cases, hidden_values, write_result
from test_stage4 import fixture
from echo_iov.agents.prompts import phase_a_messages
from echo_iov.agents.roles import ROLES
from echo_iov.agents.workflow import prepare_case
from echo_iov.claim_verification import CAUSES, ClaimVerifier, OBS
from echo_iov.evidence.tools import ToolBackend
from echo_iov.evidence.views import view_for
from echo_iov.rules.catalog import Invocation, RULES
from echo_iov.rules.config import Thresholds
from echo_iov.rules.context import DecisionContext

real = pytest.mark.skipif(not DATA.exists(), reason="validation dataset not linked")
ACCEPTED = ("accepted", "accepted_downgraded")
DIAGNOSTIC_STRENGTH = {"R-B1": "moderate", "R-B3": "moderate", "R-B4": "weak", "R-B5": None,
                       "R-M1": None, "R-M2": None, "R-M3": "weak"}


# ------------------------------------------------------------------ helpers
def delivered(case, agent):
    """What the owning agent can hold: default view, plus MFAA's LINK and QUEUE summaries."""
    ids = {r.evidence_id: r for r in view_for(agent, case["evidence"])}
    if agent == "MFAA":
        backend = ToolBackend(case, budget_per_agent=BUDGETS.max_tool_calls_per_agent)
        for group in ("LINK", "QUEUE"):
            ids.update({r.evidence_id: r for r in backend.call("MFAA", "get_evidence_group",
                                                                 dict(group=group, detail="summary"))["evidence"]})
    return ids


class Values:
    """Operand values exactly as delivered to one agent (None when missing)."""

    def __init__(self, case, records):
        self.cid, self.records = case["case_id"], records

    def id(self, suffix):
        return f"{self.cid}:{suffix}"

    def __call__(self, suffix):
        r = self.records.get(self.id(suffix))
        return r.value if r is not None and r.availability == "present" else None


# ------------------------------------------------- guidance transcription
# Each function returns (truth, citations) following the prompt text:
#   "cite exactly the values your rule description compares (the DERIVED figures, not
#    the raw counts or samples behind them)"; AND false -> only failing parts; OR holds
#    -> only parts that hold; a rule that needs other rules also cites the inputs that
#    decide those rules; R-B1 uses rssi_up_mean and rssi_down_mean only.
def f2(v, t):
    if v("DERIVED.counters_consistent") is False:
        return "counters_inconsistent", {"DERIVED.counters_consistent"}
    return "consistent", {"DERIVED.wd_loss_ratio", "DERIVED.e2e_loss_ratio", "DERIVED.recon_gap",
                          "DERIVED.counters_consistent"}


def b1(v, t):
    sides = ("DERIVED.rssi_up_mean", "DERIVED.rssi_down_mean")
    weak = {s for s in sides if v(s) is not None and v(s) <= t.rssi_weak}
    if weak:
        return True, weak
    if any(v(s) is None for s in sides):
        return None, set()              # unknown check: cite nothing, list the missing figure
    return False, set(sides)


# Operands each rule description reads (as named in roles.py / prompts).
OPERANDS = {
    "R-F1": ["DERIVED.wd_loss_ratio"],
    "R-F2": ["DERIVED.wd_loss_ratio", "DERIVED.e2e_loss_ratio", "DERIVED.recon_gap", "DERIVED.counters_consistent"],
    "R-F3": ["DERIVED.indep_diff"],
    "R-B1": ["DERIVED.rssi_up_mean", "DERIVED.rssi_down_mean"],
    "R-B2": ["DERIVED.queue_occ_mean", "QUEUE.queue_drop_percent"],
    "R-B4": ["MOBILITY.observed_route_change_count", "DERIVED.speed_range", "DERIVED.heading_change_max"],
    "R-B5": ["DERIVED.wd_loss_ratio"],
    "R-M3": ["HISTORY.historical_reputation_score", "HISTORY.historical_por_summary"],
}
OPERANDS["R-B3"] = OPERANDS["R-B2"] + ["DERIVED.wd_loss_ratio"]
OPERANDS["R-M1"] = sorted(set(OPERANDS["R-F1"] + OPERANDS["R-B1"] + OPERANDS["R-B3"] + OPERANDS["R-F2"]))
OPERANDS["R-M2"] = sorted(set(OPERANDS["R-F1"] + OPERANDS["R-F2"] + OPERANDS["R-B1"] + OPERANDS["R-B3"] + OPERANDS["R-B4"]))
NAMED_FIGURES = {"DERIVED.rssi_up_mean", "DERIVED.rssi_down_mean"}   # R-B1: name the figure itself


def named_missing(rid, records, cid):
    """phase_a.md guidance for missing_inputs: list every missing record the rule depends
    on; name the missing SOURCE record rather than a figure derived from it; name the figure
    itself when its sources are present (e.g. zero denominator), and always for R-B1's
    rssi_up_mean / rssi_down_mean."""
    def deepest(eid):
        r = records.get(eid)
        if r is None or r.availability != "missing":
            return set()
        if eid.split(":", 1)[1] in NAMED_FIGURES:
            return {eid}
        parents = set().union(*(deepest(p) for p in r.derived_from)) if r.derived_from else set()
        return parents or {eid}
    return sorted(set().union(*(deepest(f"{cid}:{s}") for s in OPERANDS[rid])))


def b2(v, t):
    parts = {"DERIVED.queue_occ_mean": v("DERIVED.queue_occ_mean") >= t.qo,
             "QUEUE.queue_drop_percent": v("QUEUE.queue_drop_percent") >= t.qd}
    if all(parts.values()):
        return True, set(parts)
    return False, {k for k, ok in parts.items() if not ok}


def b3(v, t):
    held, b2_ids = b2(v, t)
    loss, drop = v("DERIVED.wd_loss_ratio"), v("QUEUE.queue_drop_percent")
    parts = [(held, b2_ids), (loss > 0, {"DERIVED.wd_loss_ratio"}),
             (drop / 100 >= t.expl * loss, {"DERIVED.wd_loss_ratio", "QUEUE.queue_drop_percent"})]
    if all(ok for ok, _ in parts):
        return True, set().union(*(ids for _, ids in parts))
    return False, set().union(*(ids for ok, ids in parts if not ok))


def b4(v, t):
    parts = {"MOBILITY.observed_route_change_count": v("MOBILITY.observed_route_change_count") >= t.rc,
             "DERIVED.speed_range": v("DERIVED.speed_range") >= t.spd,
             "DERIVED.heading_change_max": v("DERIVED.heading_change_max") >= t.head}
    true = {k for k, ok in parts.items() if ok}
    return (True, true) if true else (False, set(parts))


def b5(v, t):
    corroborated = v("DERIVED.counters_consistent") is True and v("DERIVED.e2e_loss_ratio") <= t.loss_low
    ids = {"DERIVED.wd_loss_ratio"} | ({"DERIVED.e2e_loss_ratio", "DERIVED.counters_consistent"} if corroborated else set())
    return ("corroborated" if corroborated else "local_only"), ids


def m3(v, t):
    parts = {"HISTORY.historical_reputation_score": v("HISTORY.historical_reputation_score") is not None
             and v("HISTORY.historical_reputation_score") <= t.rep,
             "HISTORY.historical_por_summary": v("HISTORY.historical_por_summary") in ("previous_warning", "previous_dispute")}
    return True, {k for k, ok in parts.items() if ok}


def m1(v, t):   # full variant: F1 high, B1/B2/B3 false, F2 consistent
    return "full", ({"DERIVED.wd_loss_ratio"} | b1(v, t)[1] | b2(v, t)[1] | b3(v, t)[1] | f2(v, t)[1])


def m2(v, t):   # full variant: F1 elevated, F2 consistent, B1/B3/B4 false
    return "full", ({"DERIVED.wd_loss_ratio"} | f2(v, t)[1] | b1(v, t)[1] | b3(v, t)[1] | b4(v, t)[1])


GUIDED_CITATIONS = {
    "R-F1": lambda v, t: (None, {"DERIVED.wd_loss_ratio"}),
    "R-F2": f2,
    "R-F3": lambda v, t: (None, {"DERIVED.indep_diff"}),
    "R-B1": b1, "R-B2": b2, "R-B3": b3, "R-B4": b4, "R-B5": b5,
    "R-M1": m1, "R-M2": m2, "R-M3": m3,
}


def owner(rid):
    return "FAA" if rid.startswith("R-F") else "BNCA" if rid.startswith("R-B") else "MFAA"


def guided_claim(case, rid, rule, values, t, n=1):
    """The claim an agent following the prompt text would write for a rule that it can evaluate."""
    agent = owner(rid)
    _, cites = GUIDED_CITATIONS[rid](values, t)
    obs = rid in OBS
    variant = None
    if rid in ("R-B5", "R-M1", "R-M2"):
        variant = GUIDED_CITATIONS[rid](values, t)[0]
    strength = None if obs else (DIAGNOSTIC_STRENGTH[rid] or ("strong" if variant in ("full", "corroborated") else "moderate"))
    return dict(claim_id=f"{case['case_id']}:{agent}:{n}", case_id=case["case_id"], agent=agent, rule_id=rid,
                claim_type="observation" if obs else "benign_explanation" if agent == "BNCA" else "malicious_pattern",
                hypothesis="none" if obs else "benign" if agent == "BNCA" else "malicious_consistent",
                cause="none" if obs else CAUSES[rid], basis="observed" if obs else "inferred",
                strength=strength, rule_outcome=rule["outcome"] if obs else None, rule_variant=variant,
                evidence_ids=sorted(values.id(s) for s in cites), statement="Guided claim.", unevaluable_rules=[])


def verify_one(case, claim, visible, t):
    return ClaimVerifier(t).verify_claims([claim], visible_ids={a: frozenset(visible[a]) for a in visible},
                                          case_evidence=case, submitting_agents=[claim["agent"]], thresholds=t)[0]


@pytest.fixture(scope="module")
def cases():
    return [(safe, prepare_case(safe), scoring) for safe, scoring in real_cases()] if DATA.exists() else []


# ===================================================== alignment on real data
@real
def test_guided_citations_are_accepted_for_every_claimable_rule(cases):
    """Every rule that an agent may claim on a real case (observations, and diagnostic
    rules that hold in their standard/full/corroborated/local_only form) is accepted when
    cited exactly as the prompt guidance says."""
    tried, rejected = collections.Counter(), []
    for _, case, _ in cases:
        inv = Invocation(DecisionContext(case, {}, THRESHOLDS))
        visible = {a: delivered(case, a) for a in ROLES}
        for rid in RULES:
            r = inv.rule(rid)
            claimable = (r["status"] != "not_evaluable" and (rid in OBS or r["status"] == "holds"))
            if not claimable or r["variant"] in ("no_external", "benign_checks_missing", "disabled"):
                continue
            agent = owner(rid)
            claim = guided_claim(case, rid, r, Values(case, visible[agent]), THRESHOLDS)
            assert set(claim["evidence_ids"]) <= set(visible[agent]), (case["case_id"], rid)
            v = verify_one(case, claim, visible, THRESHOLDS)
            tried[rid] += 1
            if v["status"] not in ACCEPTED:
                rejected.append((case["case_id"], rid, r["outcome"] or r["variant"], v["reasons"]))
    write_result("b3_guidance_alignment.json", dict(tried=dict(tried), rejected=rejected[:50], n_rejected=len(rejected)))
    assert {"R-F1", "R-F2", "R-F3", "R-B1", "R-B2", "R-B3", "R-B5", "R-M1", "R-M2", "R-M3"} <= set(tried), dict(tried)
    assert not rejected, rejected[:10]


@real
def test_citing_beyond_the_guidance_is_rejected(cases):
    """The guidance is needed: the verifier rejects the live failure patterns (raw counts
    behind derived figures; a non-deciding AND operand; rssi_wd_mean for R-B1)."""
    checked = collections.Counter()
    for _, case, _ in cases[:300]:
        inv = Invocation(DecisionContext(case, {}, THRESHOLDS))
        visible = {a: delivered(case, a) for a in ROLES}
        cid = case["case_id"]
        extras = {"R-F2": f"{cid}:EXT_COUNTERS.upstream_sent_counter", "R-F1": f"{cid}:WD_DIRECT.packets_overheard_received",
                  "R-B1": f"{cid}:DERIVED.rssi_wd_mean"}
        for rid, extra in extras.items():
            r = inv.rule(rid)
            if r["status"] != "holds":
                continue
            claim = guided_claim(case, rid, r, Values(case, visible[owner(rid)]), THRESHOLDS)
            claim["evidence_ids"] = sorted(set(claim["evidence_ids"]) | {extra})
            assert "irrelevant_citation" in verify_one(case, claim, visible, THRESHOLDS)["reasons"], (cid, rid)
            checked[rid] += 1
        r = inv.rule("R-B2")
        if r["status"] == "does_not_hold":
            v = Values(case, visible["BNCA"])
            claim = guided_claim(case, "R-B2", r, v, THRESHOLDS)
            both = {v.id("DERIVED.queue_occ_mean"), v.id("QUEUE.queue_drop_percent")}
            if set(claim["evidence_ids"]) != both:
                claim["evidence_ids"] = sorted(both)
                assert "irrelevant_citation" in verify_one(case, claim, visible, THRESHOLDS)["reasons"], cid
                checked["R-B2_non_deciding_operand"] += 1
    assert {"R-F1", "R-F2", "R-B1", "R-B2_non_deciding_operand"} <= set(checked), dict(checked)


@real
def test_guided_gap_claims_are_accepted_when_blockers_are_delivered(cases):
    """Gap guidance: only when an input is missing/unusable; list every missing record,
    using the source record when a derived figure is missing because its source is
    (MFAA receives those as null records). FAA R-F3 is excluded: known defect D-1."""
    tried, rejected, wrong_use = collections.Counter(), [], 0
    for _, case, _ in cases:
        inv = Invocation(DecisionContext(case, {}, THRESHOLDS))
        visible = {a: delivered(case, a) for a in ROLES}
        for rid in RULES:
            r = inv.rule(rid)
            agent = owner(rid)
            if rid == "R-F3":
                continue
            if r["status"] != "not_evaluable" or not r["blockers"]:
                # A gap for an evaluable rule must be rejected (guidance: gap only if inputs are missing).
                if r["status"] in ("holds", "does_not_hold") and tried["evaluable_probe"] < 200:
                    claim = gap_claim(case, agent, rid, [])
                    out = verify_one(case, claim, visible, THRESHOLDS)
                    wrong_use += "rule_has_no_evidence_gap" in out["reasons"]
                    tried["evaluable_probe"] += 1
                continue
            names = named_missing(rid, visible[agent], case["case_id"])   # guidance only, no catalog input
            claim = gap_claim(case, agent, rid, names)
            out = verify_one(case, claim, visible, THRESHOLDS)
            tried[rid] += 1
            if out["status"] != "accepted":
                rejected.append((case["case_id"], rid, sorted(r["blockers"]), names, out["reasons"]))
    write_result("b3_guidance_gaps.json", dict(tried=dict(tried), rejected=rejected[:50], wrong_use_rejected=wrong_use))
    assert wrong_use == tried["evaluable_probe"] > 0
    assert not rejected, rejected[:10]


def gap_claim(case, agent, rid, names):
    return dict(claim_id=f"{case['case_id']}:{agent}:1", case_id=case["case_id"], agent=agent, rule_id=rid,
                claim_type="evidence_gap", hypothesis="none", cause="none", basis="observed", strength=None,
                rule_outcome=None, rule_variant=None, evidence_ids=[], statement="Input missing.",
                unevaluable_rules=[dict(rule_id=rid, missing_inputs=list(names))])


@pytest.mark.parametrize("kwargs", [{"rx": None}, {"rx": 0, "fw": 0}, {"up": None}, {"q": None, "p": 50},
                                    {"speed": None, "rc": None, "head": None}, {"fw": 0, "sent": None},
                                    {"rep": None, "por": None}],
                         ids=["source_missing", "zero_denominator", "rssi_figure", "queue_samples", "mobility",
                              "external_counter", "history"])
def test_gap_naming_guidance_matches_verifier_synthetic(kwargs):
    """SYNTHETIC coverage of every naming situation in the guidance. Gaps whose blockers
    are not deliverable to the owner are the known defects D-1/D-2 and are counted apart."""
    t = Thresholds()
    case = fixture(reports=[], **kwargs)
    inv = Invocation(DecisionContext(case, {}, t))
    visible = {a: delivered(case, a) for a in ROLES}
    tried = known = 0
    for rid in RULES:
        r = inv.rule(rid)
        if r["status"] != "not_evaluable" or not r["blockers"]:
            continue
        agent = owner(rid)
        if not set(r["blockers"]) <= set(visible[agent]):
            known += 1                                     # D-1 / D-2, tested in test_b2_*
            continue
        names = named_missing(rid, visible[agent], case["case_id"])
        out = verify_one(case, gap_claim(case, agent, rid, names), visible, t)
        assert out["status"] == "accepted", (rid, names, sorted(r["blockers"]), out["reasons"])
        tried += 1
    assert tried >= 1, (kwargs, known)


# ===================================================== degraded variants (SYNTHETIC)
@pytest.mark.parametrize("rid,kwargs,variant", [
    ("R-M1", {"fw": 0, "sent": None}, "no_external"),
    ("R-M2", {"up": None}, "benign_checks_missing"),
    ("R-M2", {"rc": None, "speed": None, "head": None}, "benign_checks_missing"),
])
def test_degraded_variant_guidance_is_accepted(rid, kwargs, variant):
    """mfaa.md: a degraded variant cites the inputs that are present and lists every
    missing record the rule depends on in unevaluable_rules, under the rule's own ID."""
    t = Thresholds()
    case = fixture(reports=[], **kwargs)
    r = Invocation(DecisionContext(case, {}, t)).rule(rid)
    assert r["status"] == "holds" and r["variant"] == variant
    visible = {a: delivered(case, a) for a in ROLES}
    mine = visible["MFAA"]
    present = {i for i, rec in mine.items() if rec.availability == "present"}
    v = Values(case, mine)
    deciding = {"DERIVED.wd_loss_ratio"}
    deps = ("R-B1", "R-B3", "R-B4") if rid == "R-M2" else ("R-B1", "R-B2", "R-B3")
    unknown = []
    for dep in deps:
        try:
            truth, ids = GUIDED_CITATIONS[dep](v, t)
        except TypeError:          # an operand is missing: that check is unknown, cite nothing for it
            truth, ids = None, set()
        if truth is False:
            deciding |= ids
        elif truth is None:
            unknown.append(dep)
    if v("DERIVED.counters_consistent") is not None:
        deciding |= GUIDED_CITATIONS["R-F2"](v, t)[1]
    else:
        unknown.append("R-F2")
    cites = sorted(v.id(s) for s in deciding if v.id(s) in present)
    # guidance: list every missing record behind the unknown checks (no catalog input)
    missing = sorted(set().union(*(named_missing(d, mine, case["case_id"]) for d in unknown)))
    claim = dict(claim_id=f"{case['case_id']}:MFAA:1", case_id=case["case_id"], agent="MFAA", rule_id=rid,
                 claim_type="malicious_pattern", hypothesis="malicious_consistent", cause=CAUSES[rid],
                 basis="inferred", strength="moderate" if variant == "no_external" else "weak",
                 rule_outcome=None, rule_variant=variant, evidence_ids=cites, statement="Degraded.",
                 unevaluable_rules=[dict(rule_id=rid, missing_inputs=missing)])
    out = verify_one(case, claim, visible, t)
    assert out["status"] == "accepted", out["reasons"]


# ===================================================== targeted citation sets (Batch 4)
def obs_or_diag(case, rid, cites, t, visible):
    r = Invocation(DecisionContext(case, {}, t)).rule(rid)
    claim = guided_claim(case, rid, r, Values(case, visible[owner(rid)]), t)
    claim["evidence_ids"] = sorted(f"{case['case_id']}:{s}" for s in cites)
    return verify_one(case, claim, visible, t)


def first_real(cases, predicate):
    for _, case, _ in cases:
        inv = Invocation(DecisionContext(case, {}, THRESHOLDS))
        if predicate(inv, {r.evidence_id.split(":", 1)[1]: r.value for r in case["evidence"]}):
            return case
    pytest.fail("no real validation case matches the scenario")


F2_ALL = ["DERIVED.wd_loss_ratio", "DERIVED.e2e_loss_ratio", "DERIVED.recon_gap", "DERIVED.counters_consistent"]


@real
def test_r_f2_requires_all_four_figures_when_counters_are_consistent(cases):
    case = first_real(cases, lambda inv, v: inv.rule("R-F2")["outcome"] == "consistent")
    visible = {a: delivered(case, a) for a in ROLES}
    assert obs_or_diag(case, "R-F2", F2_ALL, THRESHOLDS, visible)["status"] == "accepted"
    for left_out in F2_ALL:   # the live failure: one figure omitted
        out = obs_or_diag(case, "R-F2", [s for s in F2_ALL if s != left_out], THRESHOLDS, visible)
        assert out["status"] == "unevaluable" and "missing_required_citation" in out["reasons"], left_out
    out = obs_or_diag(case, "R-F2", F2_ALL + ["EXT_COUNTERS.upstream_sent_counter"], THRESHOLDS, visible)
    assert out["status"] == "rejected" and "irrelevant_citation" in out["reasons"]


def test_r_f2_cites_counters_consistent_alone_when_inconsistent():
    t = Thresholds()
    case = fixture(delivered=9)
    visible = {a: delivered(case, a) for a in ROLES}
    assert Invocation(DecisionContext(case, {}, t)).rule("R-F2")["outcome"] == "counters_inconsistent"
    assert obs_or_diag(case, "R-F2", ["DERIVED.counters_consistent"], t, visible)["status"] == "accepted"
    out = obs_or_diag(case, "R-F2", F2_ALL, t, visible)
    assert out["status"] == "rejected" and "irrelevant_citation" in out["reasons"]


@real
def test_r_m3_cites_only_adverse_history_fields(cases):
    case = first_real(cases, lambda inv, v: inv.rule("R-M3")["status"] == "holds"
                      and v["HISTORY.historical_por_summary"] in ("previous_warning", "previous_dispute")
                      and v["HISTORY.historical_reputation_score"] is not None
                      and v["HISTORY.historical_reputation_score"] > THRESHOLDS.rep)
    visible = {a: delivered(case, a) for a in ROLES}
    assert obs_or_diag(case, "R-M3", ["HISTORY.historical_por_summary"], THRESHOLDS, visible)["status"] in ACCEPTED
    out = obs_or_diag(case, "R-M3", ["HISTORY.historical_por_summary", "HISTORY.historical_reputation_score"],
                      THRESHOLDS, visible)
    assert out["status"] == "rejected" and "irrelevant_citation" in out["reasons"]   # the live failure


def test_r_m3_cites_both_fields_when_both_are_adverse():
    t = Thresholds()
    case = fixture(rep=.2, por="previous_warning")
    visible = {a: delivered(case, a) for a in ROLES}
    both = ["HISTORY.historical_por_summary", "HISTORY.historical_reputation_score"]
    assert obs_or_diag(case, "R-M3", both, t, visible)["status"] in ACCEPTED
    for one in both:
        assert obs_or_diag(case, "R-M3", [one], t, visible)["status"] in ACCEPTED


@real
def test_r_b2_absent_cites_only_the_value_below_its_threshold(cases):
    case = first_real(cases, lambda inv, v: inv.rule("R-B2")["outcome"] == "no_congestion_signs"
                      and v["DERIVED.queue_occ_mean"] >= THRESHOLDS.qo
                      and v["QUEUE.queue_drop_percent"] < THRESHOLDS.qd)
    visible = {a: delivered(case, a) for a in ROLES}
    assert obs_or_diag(case, "R-B2", ["QUEUE.queue_drop_percent"], THRESHOLDS, visible)["status"] == "accepted"
    out = obs_or_diag(case, "R-B2", ["DERIVED.queue_occ_mean", "QUEUE.queue_drop_percent"], THRESHOLDS, visible)
    assert out["status"] == "rejected" and "irrelevant_citation" in out["reasons"]   # the live failure


def test_r_b2_both_values_when_both_are_below_or_both_hold():
    t = Thresholds()
    both = ["DERIVED.queue_occ_mean", "QUEUE.queue_drop_percent"]
    low = fixture(q=0, p=0)
    visible = {a: delivered(low, a) for a in ROLES}
    assert obs_or_diag(low, "R-B2", both, t, visible)["status"] == "accepted"
    high = fixture(q=90, p=20)
    visible = {a: delivered(high, a) for a in ROLES}
    assert Invocation(DecisionContext(high, {}, t)).rule("R-B2")["outcome"] == "congestion_signs"
    assert obs_or_diag(high, "R-B2", both, t, visible)["status"] == "accepted"
    out = obs_or_diag(high, "R-B2", ["QUEUE.queue_drop_percent"], t, visible)
    assert out["status"] == "unevaluable" and "missing_required_citation" in out["reasons"]


# ===================================================== rendered prompts
GUIDANCE = {
    "all": ["Use evidence_gap ONLY when an input the rule needs",
            "cite exactly the values your rule description compares",
            "are not evidence IDs"],
    "FAA": ["Cite the derived figures each rule compares",
            "R-F2 when counters_consistent is true: cite ALL FOUR",
            "R-F2 when counters_consistent is false (outcome counters_inconsistent): cite counters_consistent alone"],
    "BNCA": ["R-B1 compares rssi_up_mean and rssi_down_mean only",
             "if their condition is not met, write no claim",
             "An R-B2 observation is exactly",
             '"congestion_signs" or "no_congestion_signs" (never null, never another rule\'s outcome)',
             "comparing the number with its threshold in rule_policy",
             "R-B1, R-B3, R-B4 and R-B5 are never observations",
             'Always include the "rule_outcome" key in an R-B2 observation'],
    "MFAA": ["write NO claim for that rule", "still write it as a weak malicious_pattern claim",
             "list every missing record the rule depends on", "R-M3 is an OR",
             "Never cite a history field that is not adverse",
             "Assess R-M1, R-M2 and R-M3 separately"],
}
PLACEHOLDER = re.compile(r"\$\{?[A-Za-z_]")


@real
def test_rendered_phase_a_prompts_carry_the_guidance_and_no_placeholders_or_labels(cases):
    for _, case, scoring in cases[:200]:
        secrets = hidden_values(scoring)
        for agent, role in ROLES.items():
            msgs = phase_a_messages(role, case_id=case["case_id"], window_duration_s=case["window_duration_s"],
                                    manifest=dict(case["manifest"]), evidence=view_for(agent, case["evidence"]),
                                    max_tool_calls=2, thresholds=THRESHOLDS)
            text = "\n".join(m["content"] for m in msgs)
            for phrase in GUIDANCE["all"] + GUIDANCE[agent]:
                assert phrase in text, (agent, phrase)
            assert not PLACEHOLDER.search(text), PLACEHOLDER.search(text).group(0)
            for name, value in secrets.items():
                assert value not in text, (agent, name)


def test_prompt_files_contain_no_concrete_or_fabricated_evidence_ids():
    """Examples must not show a real-looking ID; every GROUP.field written in the prompt
    files must be an evidence field that exists, except the documented placeholders."""
    from echo_iov.agents.config import ROOT
    from echo_iov.agents.synthetic import synthetic_full_evidence
    fields = {r.evidence_id.split(":", 1)[1] for r in synthetic_full_evidence()["evidence"]}
    allowed_counterexamples = {"GROUP.field", "LINK.summary"}
    for name in ("common.md", "phase_a.md", "phase_b.md", "faa.md", "bnca.md", "mfaa.md"):
        text = (ROOT / "prompts" / name).read_text(encoding="utf-8")
        assert not re.search(r"c_[0-9a-f]{10}:", text), name
        for ref in re.findall(r"\b([A-Z][A-Z_]+\.[a-z][a-z0-9_]*)\b", text):
            assert ref in fields or ref in allowed_counterexamples, (name, ref)
