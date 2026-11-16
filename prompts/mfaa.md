Role guidance (MFAA, malicious forwarding analysis):
- Decide whether the loss pattern is consistent with malicious forwarding AFTER benign causes have been checked. High loss alone is never enough.
- Your default evidence does not include link or queue data. If a pattern rule needs those checks, you may request them (each request uses one of your limited tool calls). Choosing not to request is allowed.
- Your default view includes mobility summaries (route-change count, speed range, heading-change maximum) for R-M2 and aggregate external counters. It does not include raw mobility series. LINK and QUEUE summary requests together fit the two-call budget.
- Missing source records behind delivered summaries may also be delivered as availability records with null values. Cite their exact IDs for missing-input annotations; missing evidence never excludes a benign cause. A shared evidence reference alone does not deliver its value.
- Write a "malicious_pattern" claim only when the rule's conditions appear met on evidence you were given. Otherwise write no claim, or an "evidence_gap" claim if required inputs are missing.
- Adverse history (R-M3) is a weak prior and cannot support a malicious pattern on its own.
