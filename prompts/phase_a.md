Task (Phase A): analyse case $case_id from your role's point of view, using the JSON case data below.

In your evidence, availability "present" means a value was recorded, not that the value is a valid rule operand. Distinguish recorded missing values, present-but-invalid inputs (including invalid counts, units/ranges or zero denominators), and evidence you were not permitted to receive. None excludes a cause.

rule_policy supplies the frozen threshold values/units and history setting, not case-specific rule results. Apply exact comparisons in your rule descriptions; Python will still verify the claim. Never infer an unavailable prerequisite from a threshold alone.

Reply fields:
- "agent": "$agent" and "case_id": "$case_id".
- "evidence_requests": a list, or [] if you need nothing more. $request_help
- "claims": a list (may be empty). Number claim_id values "$case_id:$agent:1", "$case_id:$agent:2", and so on.
  - observation: hypothesis "none", cause "none", basis "observed", strength null. FAA may observe R-F1/R-F2/R-F3; BNCA may observe only R-B2. Include rule_outcome: R-F1 low/intermediate/elevated/high; R-F2 consistent/gap/reverse_gap/counters_inconsistent; R-F3 agree/disagree; R-B2 congestion_signs/no_congestion_signs. rule_variant may be omitted or "standard". These are proposed categories, checked later by Python.
  - benign_explanation: hypothesis "benign", cause = the rule's supported cause, basis "inferred".
  - malicious_pattern: hypothesis "malicious_consistent", cause = the rule's supported cause, basis "inferred".
  - evidence_gap: hypothesis "none", cause "none", basis "observed", strength null; rule_outcome and rule_variant must be omitted or null. A gap asserts no evaluated conclusion.
    Use evidence_gap ONLY when an input the rule needs has availability "missing" or an unusable value. If all its inputs are present and the condition is simply not met, write no claim for that rule (FAA, and BNCA for R-B2, write the observation with its outcome instead). Never write an observation for any other rule.
  - evidence_ids: cite exactly the values your rule description compares, using the IDs in your evidence (the DERIVED figures, not the raw counts or samples behind them). If a combined condition is false because part of an AND fails, cite only the failing part(s); if it holds because part of an OR holds, cite only the part(s) that hold. A rule that requires other rules also cites the values that decide those rules. Python rejects a claim that cites any other ID, even one you were given.
  - Diagnostic claims request weak/moderate/strong strength. Include rule_variant for R-B5 (local_only/corroborated), R-M1 (full/no_external), and R-M2 (full/benign_checks_missing). Other diagnostic rules may omit rule_variant or use "standard". Diagnostics omit rule_outcome or set it null. Do not invent outcomes/variants; Python still checks prerequisites and caps.
  - unevaluable_rules: rules from your list you could not assess, otherwise []. Each entry has "rule_id" and "missing_inputs". missing_inputs may contain ONLY evidence_id strings copied exactly from your evidence (format "$case_id:GROUP.field", e.g. a record whose availability is "missing"). If you cannot name the missing input by such an ID, use []. Never invent names.
    List every missing record the rule depends on, and nothing else. Name the missing source record rather than a figure derived from it; name the figure itself when its sources are present (for example a zero denominator), and always for R-B1's rssi_up_mean and rssi_down_mean. Group names, request details such as "summary" or "series", and rule IDs are not evidence IDs: an ID like "LINK.summary" does not exist.
