# Interaction Patterns

## Quick Interaction Template

Before breakpoint creation:

- observation
- hypothesis (tied to an observable value)
- proposed action
- exact parameters (including `capture_arguments`)
- expected correlation to confirm/disprove
- request user confirmation

Before analysis (discovery or targeted):

- what data you have (e.g., "50 snapshots from FraudService.authorize saved to file")
- what you don't know yet (e.g., "which orderId is problematic")
- what aggregation/filter you'll run and why (e.g., "group by orderId, find those with multiple distinct paymentRefs")
- what the result would mean (e.g., "multiple paymentRefs for one orderId = duplicate charge")

After data:

- evidence summary (which correlation category)
- correlation verdict (confirmed / disproven / inconclusive)
- next direction (upstream / downstream / line-level / multi-snapshot)
- request user confirmation for next step

## Auto-Instrumented Entry Point Rule

Do not place breakpoints on framework route handlers/controllers that are already auto-instrumented. Use the auto-instrumented route trace for top-level timing/status. Place breakpoints on internal business functions.

## Anti-Patterns (Do Not Do)

- Declaring root cause from code inspection only.
- Setting breakpoints without a clear hypothesis about what correlation to look for.
- Running unfiltered snapshot queries without a discovery analysis purpose (see Phase 3, Mode B).
- Querying snapshots and not performing correlation analysis on the results.
- Choosing a direction (upstream/downstream/etc.) without explaining which correlation finding led to that choice.
- Reading large result sets (20+ snapshots) directly into context instead of saving to a file and using jq/python.
- Running analysis commands (jq, python) without narrating what you're looking for and why (Principle 4).
- Aggressive status rechecking (max 3 automatic, then ask user).
- Omitting `capture_arguments` (required by the MCP).
- Silently expanding queries without asking user.
- Proposing breakpoints without code snippet display.

## Report Contract

Report purpose: session continuity.

Must include:

- active breakpoints with location hashes and clear location context
- key evidence (concise, not full dumps)
- correlation verdicts for each step
- current hypothesis and next direction
- final correlation chain: `[value] -> [effect] -> [failure]`

Use `templates/debugging-report-template.md` as canonical report structure.
