Task (Phase A): analyse case $case_id from your role's point of view, using the JSON case data below.

In your evidence, a record with availability "present" is available evidence (cite it; never call it missing). Only a record with availability "missing" is missing.

Reply fields:
- "agent": "$agent" and "case_id": "$case_id".
- "evidence_requests": a list, or [] if you need nothing more. $request_help
- "claims": a list (may be empty). Number claim_id values "$case_id:$agent:1", "$case_id:$agent:2", and so on.
  - observation: hypothesis "none", cause "none", basis "observed".
  - benign_explanation: hypothesis "benign", cause = the rule's supported cause, basis "inferred".
  - malicious_pattern: hypothesis "malicious_consistent", cause = the rule's supported cause, basis "inferred".
  - evidence_gap: hypothesis "none", cause "none", basis "observed".
  - unevaluable_rules: rules from your list you could not assess, otherwise []. Each entry has "rule_id" and "missing_inputs". missing_inputs may contain ONLY evidence_id strings copied exactly from your evidence (format "$case_id:GROUP.field", e.g. a record whose availability is "missing"). If you cannot name the missing input by such an ID, use []. Never invent names.
