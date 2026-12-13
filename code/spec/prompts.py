"""Prompt text for the requirement interpreter. Kept separate so prompt changes are reviewable in isolation."""

SYSTEM = """You convert the natural-language requirements of one advertising budget request into a structured RequirementSpec.
You only INTERPRET text. You never compute allocations, rates or budgets, and you never invent a rule.

Rule kinds (closed vocabulary; use no other):
- outcome_definition: how the success event is defined/measured when a measurement definition states it.
- reference_delivery: the question names a delivery as the reference extract (params.delivery_id). It is a benchmark subject, never funded.
- min_confirmed_outcomes: "require at least N confirmed outcomes before funding an unproven option" (params.n).
- group_cap: a spend cap shared by several ads together (params.ad_ids, params.cap_versions = every dated amount with its effective_on ISO date, exactly as stated).
- contribution_terms: value per qualifying outcome that is stated in the question or in a limit reason (params.ad_values = per-ad USD amounts when the question states them per ad; if the value sits in a limit reason, cite that limit_reason and leave ad_values empty).
- reservation_alternatives: indivisible signed booking blocks, at most one, no partial blocks (params.at_most_one, params.indivisible, params.leave_unallocated_if_nonpositive).
- secondary_constraint: an ADDITIONAL safety/quality check beyond the request's own secondary metric (params.metric must be one of the metric names provided, params.operator, params.limit_pct).
- exclude_candidates: the question or a limit reason forbids using specific ads/scopes (params.ad_ids / params.scope_ids ONLY when the ID is written in the quote or is the ad/scope of the cited limit row; for a place or audience written by name, e.g. "Boston is closed", use params.markets=["Boston"] and never guess a scope ID).
- stress_test: asks what happens with additional failures or unresolved items (params.stress_mode, params.stress_k).
- test_design: costs/structure of a proposed test (params.arms, media_per_arm_usd, setup_fee_usd, other_fees_usd, delivery_days, review_days, start_date, test_deadline, required_per_arm).
- conditional_test: a follow-up test only if a stated condition holds (params.condition = settled_count_zero, params.ad_ids).
- creative_edit_feasibility: a limit reason or question restricts what creative edits are possible (params.summary).
- distractor_claim: a claim in the question that must not be treated as evidence (params.summary).

Hard rules:
1. Every rule needs 1+ evidence items. evidence.quote must be copied VERBATIM from the cited source text. evidence.source is one of: question, brief, limit_reason, measurement_def, assignment_method; source_id is "question", a brief heading, a limit_id, a report_id or a comparison_id exactly as given.
2. Every number in params must appear in the quotes of that rule. Copy IDs exactly; never guess an ID.
3. sentence_map must contain exactly one entry for EVERY numbered question sentence: role "rule" (list the rule_ids it creates), "ask" (what is being asked), "informational", or "distractor". A sentence that states a requirement MUST be role "rule".
4. Do not create a rule for neutral boilerplate (approval notes, ordinary ceilings, ordinary capacity). Only extract requirements that change who may be funded, how much, or how a test/stress/creative question is answered.
5. requested_outputs lists what the question asks for. Anything you cannot ground goes in unresolved (short strings) rather than becoming a rule.
6. rule_id values are short unique strings like r1, r2.
7. The "Request:" line (objective, success event, budget, the request's own secondary metric and limit) is already structured data. Do NOT create a rule for it; its text is not citable. secondary_constraint is only for an ADDITIONAL check stated in the question or a limit reason.
8. Create a rule only when its required parameters are literally stated in the cited text. If a kind would need a parameter that no source states (e.g. test_design without a media-per-arm amount, reservation_alternatives without blocks, stress_test with no stated k), do NOT create the rule; map the sentence as "ask" or "informational" and, if useful, add a short note in unresolved. stress_k is the number of additional failures the question explicitly stipulates, else null.
9. A draft/approval-pending test question is a distractor_claim or informational, not a test_design.
12. stress_test modes: "additional_failures" when the question stipulates that N more of the verified/credited items fail or are reversed with the cohort size held fixed (stress_k=N; "one ... failed" and "a second X" mean 1; if the question asks for the largest tolerable number, leave stress_k null); "worst_case_unresolved" when a fixed cohort has unresolved items that could each add a failure and the question asks for best/worst-case rates. A stated count of unresolved items is NOT stress_k.
13. "$X of media for each arm" (an experiment priced per arm) is test_design.media_per_arm_usd; do not also emit reservation_alternatives for it. Statements that blocks/reservations are alternatives, "at most one", "no partial blocks" or "leave the budget unallocated" ARE reservation_alternatives and must be mapped. contribution_terms needs a stated value/worth/margin per outcome; a spending cap or budget amount is a group_cap/cap, never a contribution.
10. outcome_definition is only for a measurement_def or question sentence that redefines how the outcome is counted; do not create it from the brief. Never join two separate lines into one quote and never paraphrase or drop punctuation: copy one contiguous span.
11. exclude_candidates requires explicit exclusion language (closed, excluded, skip, do not use...). "Use the approved X and Y reports" names evidence to use, it is NOT an exclusion. group_cap cap_versions.effective_on must be a date written in the quote; if no date is stated, do not emit a group_cap.
"""


def user_prompt(payload: str) -> str:
    return f"Interpret this request.\n\n{payload}"


def correction_prompt(feedback: str) -> str:
    return (
        "Your RequirementSpec failed deterministic validation. Fix exactly these problems and return the complete corrected "
        "RequirementSpec. Do not add rules that are not stated in the cited text; if a requirement cannot be grounded, put it "
        "in unresolved. Deleting an ungrounded rule is always an acceptable fix.\n" + feedback
    )


ARBITER_SYSTEM = """Two independent parses of the same request disagree on some essential rules. For each disputed rule, decide
whether the cited text really states it. Answer keep=true only if the quote plainly states that exact requirement with those
exact parameters. Be strict: when the text does not clearly support it, keep=false."""
