from echo_iov.agents.roles import ROLES
from echo_iov.data.leakage_guard import check_no_leakage
from echo_iov.evidence.views import AGENTS, REQUESTABLE


def test_three_roles_match_views():
    assert set(ROLES) == set(AGENTS)


def test_rule_subsets_are_disjoint_and_match_catalog():
    ids = [r for role in ROLES.values() for r in role.rule_ids]
    assert len(ids) == len(set(ids))
    assert set(ids) == {"R-F1", "R-F2", "R-F3", "R-B1", "R-B2", "R-B3", "R-B4",
                        "R-B5", "R-M1", "R-M2", "R-M3"}


def test_claim_types_per_section_7_1():
    assert ROLES["FAA"].claim_types == {"observation", "evidence_gap"}
    assert ROLES["BNCA"].claim_types == {"benign_explanation", "observation", "evidence_gap"}
    assert ROLES["MFAA"].claim_types == {"malicious_pattern", "evidence_gap"}


def test_supported_causes_are_allowed_for_owner():
    for role in ROLES.values():
        for rule in role.rules:
            assert rule.supports in role.causes


def test_requestable_comes_from_views():
    assert ROLES["FAA"].requestable == {}
    assert ROLES["BNCA"].requestable == {}
    assert ROLES["MFAA"].requestable == {
        g: sorted(REQUESTABLE[("MFAA", g)]) for g in ("EXT_WATCHDOGS", "QUEUE", "LINK")}


def test_descriptions_have_no_leakage_or_thresholds():
    for role in ROLES.values():
        for rule in role.rules:
            check_no_leakage(rule.description)
            assert "θ" not in rule.description and "theta" not in rule.description
