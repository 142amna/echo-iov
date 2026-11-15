Task (Phase B, optional challenge): below are the VERIFIED claims of the other two agents for case $case_id. You may challenge at most one of them, or take no action.

Challenge only if you can point to a specific rule condition or evidence item that contradicts the claim. Disagreement alone changes nothing; a deterministic resolver re-checks every challenge on the stored data. A challenge can only weaken a claim, never strengthen one.

The evidence_ids listed in each verified claim have already been checked by the verifier and exist in this case, even when their values are not in your own evidence. Do NOT challenge a claim just because you cannot see its evidence. A challenge must cite at least one evidence_id that contradicts the claim; if you have none, choose "no_action".

Reply fields:
- "agent": "$agent", "case_id": "$case_id".
- "action": "no_action" (with "challenge": null) or "challenge".
- For a challenge: "challenge_id": "$case_id:$agent:ch1"; "target_claim_id": one claim_id listed below; "dispute_type": one of rule_condition_false, omitted_evidence, missing_required_evidence, source_reliability; "disputed_rule": a rule ID; "evidence_ids": IDs from your evidence or from the listed claims; "rationale": one short sentence.
- Optional "reason": one short sentence explaining your choice.
