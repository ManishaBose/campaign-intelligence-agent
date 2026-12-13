# Stage 6 agent gate (scored)

- cases: 500; statuses: {'complete': 489, 'degraded': 11}
- hard validation errors: 0
- requested outputs missing: 1
- ungrounded sentences removed: 5 in 3 cases
- mean steps 3.2, tool calls 3.2, tokens 119

- case_59 degraded match=None: ['requirement spec failed validation; request-level limit only'] [] []
- case_197 degraded match=None: ['interpreter status degraded'] [] []
- case_268 degraded match=None: ['interpreter status degraded'] [] []
- case_307 degraded match=None: ['interpreter status degraded', '2 ungrounded sentence(s) removed'] [] []
- case_382 degraded match=None: ['interpreter status degraded'] [] []
- case_429 degraded match=None: ['requirement spec failed validation; request-level limit only'] [] []
- case_440 degraded match=None: ['requirement spec failed validation; request-level limit only'] [] []
- case_449 degraded match=None: ['2 ungrounded sentence(s) removed'] [] []
- case_470 degraded match=None: ['interpreter status degraded'] [] []
- case_472 degraded match=None: ['1 ungrounded sentence(s) removed'] [] []
- case_627 degraded match=None: ['agent stopped: max_steps'] [] ['a creative recommendation was requested: add an entry to `creative_recommendations` (element, proposed_change, reference, reason, source_id)', "a proposed test was requested: add a `comparisons` entry with status 'proposed', arms, varied, held_fixed and decision_rule (not only `test_recommendation`)"]
