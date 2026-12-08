Task (Phase B, optional challenge): below are the VERIFIED claims of the other two agents for case $case_id. You may challenge at most one of them, or take no action.

Challenge only if you can point to a specific rule condition or evidence item that contradicts the claim. Disagreement alone changes nothing; a deterministic resolver re-checks every challenge on the stored data. A challenge can only weaken a claim, never strengthen one.

The other verified claims are shared references, not a delivery of their evidence values. Do NOT challenge a claim just because you cannot see its evidence. A challenge must cite at least one contradictory evidence_id from your own delivered evidence, not merely an ID mentioned in another claim; if you have none, choose "no_action". Seeing a claim allows you to target its claim_id without granting extra evidence permissions.

Reply fields:
- "agent": "$agent", "case_id": "$case_id".
- "action": "no_action" (with "challenge": null) or "challenge".
- For a challenge: "challenge_id": "$case_id:$agent:ch1"; "target_claim_id": one claim_id listed below; "dispute_type": one of rule_condition_false, omitted_evidence, missing_required_evidence, source_reliability; "disputed_rule": a rule ID; "evidence_ids": IDs from your delivered evidence only; "rationale": one short sentence.
- Optional "reason": one short sentence explaining your choice.
