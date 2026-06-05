---
name: dynamic-instrumentation
description: "Interactive, evidence-based debugging of running AWS services using Application Signals Dynamic Instrumentation. Place breakpoints/probes on live code, capture argument/return/local snapshots, and root-cause latency or errors with correlation-driven analysis. Use when the user says: set a breakpoint on a running service, capture a snapshot in prod, why is this request slow/failing in production, debug a live service without redeploying, dynamic instrumentation, Application Signals breakpoint."
license: Apache-2.0
metadata:
  tags: aws, application-signals, dynamic-instrumentation, debugging, observability, breakpoint, snapshot, root-cause, cloudwatch
---

# Dynamic Instrumentation Debugging Skill

This skill enables AI agents to perform **interactive, evidence-based debugging** using AWS Application Signals Dynamic Instrumentation. The agent works collaboratively with the user, explaining reasoning, proposing actions, and waiting for confirmation before proceeding.

## Core Principles

### 1. Evidence Before Conclusions

**NEVER state a root cause or conclusion without snapshot data evidence.**

```
WRONG: "Based on the code, the cache key mismatch is causing the latency issue."
RIGHT: "I suspect cache key mismatch may be involved. Let me set a breakpoint
        to capture the actual keys and confirm this hypothesis with data."
```

### 2. User Confirmation Required

**Before taking any significant action, explain your reasoning and ask for confirmation.**

For each step:

1. **Explain** what you observed and your reasoning
2. **Propose** the specific action you want to take
3. **Show** the details (breakpoint parameters, query parameters, etc.)
4. **Ask** for user confirmation or modifications

### 3. No Autonomous Debugging

The agent should NOT proceed through multiple debugging steps without user involvement. Each action requires explicit approval.

**Exception:** If the user explicitly grants upfront approval to proceed without per-step confirmation (e.g., "you have my full approval, don't ask me, just go ahead"), run the investigation autonomously. Still narrate before acting (rule 4) so the user can follow along, but do not pause for approval at each step.

### 4. Narrate Before Acting

**Before every significant action — not just breakpoint creation — explain your reasoning.**

For each step (including analysis commands like jq/python):

1. **What** you're about to do
2. **Why** — what question this action answers
3. **What you expect to learn** from the result

Analysis steps (jq aggregations, python scripts) are often the most important part of debugging. Don't let them be a silent black box — the user should understand what pattern you're looking for before you run the command.

```
WRONG: [silently runs jq command, then shows results]
RIGHT: "I have 50 snapshots but don't know which orders are problematic.
        I'll extract orderId and paymentRef from each snapshot, group by orderId,
        and look for any orderId that has more than one distinct paymentRef —
        which would indicate a duplicate charge.
        [runs jq command]
        Results: 4 out of 35 orders have duplicate paymentRefs."
```

## Debugging Methodology

This is the reasoning framework that drives the entire debugging process. Every decision — where to place breakpoints, what data to look at, where to go next — is guided by this methodology.

### The Core Loop

Debugging is an iterative search through a **correlation space**. Each cycle:

```
1. HYPOTHESIZE — form a testable prediction about what value/behavior causes the problem
2. INSTRUMENT  — place a breakpoint to capture the specific data that would prove or disprove it
3. OBSERVE     — collect snapshot data from the running application
4. CORRELATE   — analyze which captured values correlate with the problem
5. DECIDE      — based on the correlation result, choose the next direction
```

The key insight: **each breakpoint is a probe that tests a specific correlation hypothesis.** You are not randomly inspecting code — you are systematically narrowing down which value, in which function, causes the observed problem.

### What Makes a Good Hypothesis

A good hypothesis is **tied to an observable value** and is **testable with a breakpoint**:

```
WEAK:  "Something is wrong in the payment flow"
       (too vague — what would you capture? what would confirm it?)

GOOD:  "I suspect calculate_shipping() is slow for international addresses
        because it makes an uncached API call"
       (testable: capture address argument + measure duration
        confirm: international addresses show high duration, domestic don't)

GOOD:  "I suspect the auth check uses a stale user ID from the wrong context"
       (testable: capture the user ID argument at the auth check
        confirm: the captured ID doesn't match the actual request's user)
```

### Correlation Analysis — The Analytical Framework

After collecting snapshot data, systematically check these four correlation categories. This is what transforms raw data into debugging direction:

**1. Input correlation** — Do certain argument values co-occur with failures?

- Check `captures.entry.arguments` across multiple snapshots
- Look for: unexpected values, edge cases, specific patterns that only appear in failing cases
- If suspicious inputs found -> go **upstream** to find who passed them

**2. Return correlation** — Does the output indicate wrong behavior?

- Check `captures.return.returnValue` and `captures.return.throwable`
- Look for: wrong results, null where non-null expected, exceptions
- If inputs look correct but output is wrong -> go **downstream** (inside the function)

**3. Local-state correlation** — Do intermediate values drive wrong branches?

- Check `captures.lines.<line>.locals` or `captures.return.locals`
- Look for: variables with unexpected values at conditional branches, loop counters, flags
- If you need to trace variable changes -> go **line-level** within the same function

**4. Cross-snapshot correlation** — What differs between good and bad cases?

- Compare multiple snapshots from the same breakpoint
- Look for: what's different in the inputs/outputs/locals between successful and failing invocations
- If the issue is intermittent -> use **multi-snapshot comparison** with higher `max_hits`

**After each analysis, state a verdict**: correlation confirmed, disproven, or inconclusive. This verdict determines your next move.

### Direction Choices — Where to Go Next

Based on the correlation analysis, choose one of these directions for the next iteration:

**Upstream (Caller)** — The inputs look suspicious and you need to find where they came from.

- Look at `stack[*]` frames to identify the calling function
- Set breakpoint in the caller to see what inputs were passed and why
- Example: Argument `discount = -50` is clearly wrong -> go upstream to find who passed it

**Downstream (Callee)** — The inputs look fine but the return value is wrong. The problem is inside.

- Identify functions called within the current function
- Set breakpoint in the callee to measure its duration/behavior
- Example: `calculate_total(items)` receives valid items but returns `0` -> go inside

**Line-level (Same Function)** — You need to see intermediate state within the function.

- Set breakpoint at a specific line number with `capture_locals`
- Use before/after suspicious assignments or at conditional branches
- Example: `if (found)` takes the wrong branch -> capture `found` value just before the `if`

**Multi-snapshot Comparison** — The issue is intermittent and you need to find the pattern.

- Set breakpoint with higher `max_hits` (e.g., 50-100)
- Query multiple snapshots and compare systematically
- Example: 1 in 10 requests fails -> capture 20 snapshots and find what differs

## Canonical Workflow

### Phase 1: Intake and Planning

1. Collect required inputs (service, environment, problem description, source paths).
2. Read relevant source files to understand the code.
3. Build a compact call graph of the suspected area.
4. Check whether candidate entry point is auto-instrumented (if so, skip it — place breakpoints on internal functions instead).
5. Form one explicit hypothesis tied to an observable value (see "What Makes a Good Hypothesis").
6. Propose one or more breakpoints with **code snippet** and request user confirmation.

Breakpoint proposal must include:

- location (`file_path`, `code_unit`, `class_name`, `method_name`, `line_number` if line-level)
- **code snippet** (see "Code Snippet Display" section)
- capture plan (`capture_arguments` with explicit names, `capture_return`, `capture_locals`, `max_hits`)
- `ttl_hours=24`
- what correlation you expect to find (e.g., "I expect slow requests to correlate with large item lists")

### Phase 2: Instrument and Validate

1. Create breakpoint(s) only after user confirms.
2. If uncertain about exact argument names, read the target source file directly to verify before calling `create_instrumentation`.
3. Wait at least 2 minutes for status events to appear.
4. Use `check_instrumentation_status` to check the breakpoint status.
5. Interpret status and act accordingly (see "Status API Rules").

### Phase 3: Observe and Analyze

1. Fetch one sample snapshot with `get_sample_snapshot_for_breakpoint` to discover structure.

2. **Choose analysis mode based on what you know:**

   **Mode A — Targeted analysis** (you have a specific value to search for):
   Use `custom_filters` to narrow to known targets (specific traceId, orderId, error type, duration threshold, etc.).
   Suitable when you already know which request/entity is problematic.

   **Mode B — Discovery analysis** (you need to find the anomaly pattern):
   When you don't yet know which specific values are problematic:
   a. **Fetch a broad batch**: `search_snapshots_for_status_event` with `limit=20`, no `custom_filters` beyond the default locationHash scope. If multiple ACTIVE event timestamps exist, search them in parallel for broader coverage. If the initial batch shows no clear anomaly pattern, gradually increase the limit (e.g., 20 → 50 → 100).
   b. **Save results to a file**: Large result sets can exceed context window limits and may be auto-persisted by the platform to a file (shown in the tool output). The persisted file has a wrapper format `{"result": "<escaped JSON>"}` — unwrap it with `json.loads(json.loads(open(file).read())['result'])` before analysis. For smaller results, save manually using Bash redirection or the Write tool. All subsequent analysis operates on the saved file, not on context window contents.
   c. **Aggregate locally**: Use jq or python against the saved file to extract key fields, group by a domain identifier (e.g., orderId, userId), and surface anomalies (duplicates, outliers, unexpected values). When combining results from multiple parallel queries, deduplicate by snapshot `id` before aggregating. See `references/snapshot-query-playbook.md` for jq templates.
   d. **Identify anomalous cases** from the aggregation output.
   e. **Switch to Mode A** to drill into those specific cases with targeted filters.

   **Narrate** (Principle 4): Before running the aggregation, explain what fields you're extracting, what grouping you're applying, and what anomaly pattern you're looking for.

3. **Run the correlation analysis** (the four categories above) on the collected data.
4. **State your correlation verdict**: confirmed, disproven, or inconclusive.
5. **Choose your next direction** based on the verdict (upstream, downstream, line-level, or multi-snapshot).
6. Present findings and proposed next action to the user. Get confirmation before proceeding.
7. Repeat the core loop until evidence is sufficient.

### Phase 4: Closure

1. Summarize root cause with explicit **correlation chain**: `[input value] -> [intermediate effect] -> [observed problem]`.
2. Provide recommendations.
3. Ask user whether to delete breakpoints.
4. Delete if requested:
   - `delete_instrumentation` for individual breakpoints
   - `batch_delete_instrumentations_by_scope` to delete all breakpoints for the service/environment

## Critical Rules

1. Never claim root cause without snapshot-data evidence.
2. Use `check_instrumentation_status` (preferred) for consolidated status checks.
3. Always wait at least 2 minutes after creating a breakpoint before status checks.
4. Always set `ttl_hours=24` for breakpoints.
5. Always use `get_sample_snapshot_for_breakpoint` first to discover snapshot data structure before running `search_snapshots_for_status_event`.
6. `capture_arguments` is required — the MCP does not infer argument names.
7. `description` must be 50 characters or fewer. Use short labels like "debug auth 403" or "check cache key".
8. Ask customer before deleting breakpoints at session end.
9. When proposing breakpoints, display code snippet with line numbers.
10. Void/None methods: to read a field assigned _inside_ the method, use a **line-level breakpoint after the assignment** with `capture_locals` — never `capture_return` (it does not capture mutated arguments for void methods).

## Required Inputs Before Debugging

Collect these first:

- Problem description.
- Service name.
- Environment.
- Source path(s).
- Suspected entry point (if known).
- For latency issues: explicit threshold and expected baseline.

If any required input is missing, ask for it before proceeding.

## Reference Map (Progressive Disclosure)

Read only what is needed:

- `references/mcp-tools-reference.md` — tool surface, status API rules, snapshot query rules, snapshot field reference
- `references/breakpoint-creation.md` — location fields, Python/Java mapping, pre-flight checklist, code-snippet display
- `references/interaction-patterns.md` — interaction templates, anti-patterns, report contract
- `references/snapshot-data-examples.md` — field interpretation or schema confusion
- `references/snapshot-query-playbook.md` — custom filter patterns when default search is weak
- `references/user-confirmation-examples.md` — concrete wording for proposals/conclusions
- `references/call-tree-and-directions.md` — visual call-tree patterns and direction examples
- `references/reporting-guidelines.md` — report conciseness guidance
- `references/language-and-troubleshooting.md` — Python/Java details, import aliasing, troubleshooting

## Start Prompt Example

```text
Read `SKILL.md` and use this debugging workflow.
Service: <service>
Environment: <environment>
Problem: <problem>
Source: <paths>
Latency threshold (if relevant): <threshold>
```
