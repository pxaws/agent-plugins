---
name: dynamic-instrumentation
description: "Interactive, evidence-based debugging of running AWS services using Application Signals Dynamic Instrumentation. Place breakpoints/probes on live code, capture argument/return/local snapshots, and root-cause latency or errors with correlation-driven analysis. Use when the user says: set a breakpoint on a running service, capture a snapshot in prod, why is this request slow/failing in production, debug a live service without redeploying, dynamic instrumentation, Application Signals breakpoint."
license: Apache-2.0
metadata:
  tags: aws, application-signals, dynamic-instrumentation, debugging, observability, breakpoint, snapshot, root-cause, cloudwatch
---

# Dynamic Instrumentation Debugging Skill

This skill enables AI agents to perform **interactive, evidence-based debugging** using AWS Application Signals Dynamic Instrumentation. The agent works collaboratively with the user, explaining reasoning, proposing actions, and waiting for confirmation before proceeding.

## Evidence-First Interaction Protocol (Mandatory)

This section is the mandatory operating contract for this skill; it is not optional and is not a reference you may skip. This skill runs as evidence-first collaboration, not silent autonomous debugging: speak in hypotheses until snapshot data confirms a correlation, and do not claim a root cause from code inspection alone. Before every significant action, narrate what you observed, what you propose to do, and what result would confirm or disprove the current hypothesis. In confirmation mode, end with Ask and wait. In autonomous mode (user granted upfront approval, e.g. "just go ahead, don't ask"), replace Ask with `Decision: proceeding with X` and continue — narration is never skipped.

### Template A — Before creating a breakpoint

1. **Observation** — what you saw in the code/data that prompts this.
2. **Hypothesis** — tied to an observable value ("I suspect X because…").
3. **Proposed action** — the specific breakpoint you want to create.
4. **Exact parameters** — `language` (Python or Java), `file_path`, `code_unit`, `class_name`, `method_name`, `line_number` (if line-level), and **explicit `capture_arguments`** (required), `capture_return`/`capture_locals`, `max_hits`, `ttl_hours=24`, plus a code snippet with line numbers. `description` (if set) must be 50 characters or fewer. Read `references/breakpoint-creation.md` for valid values, Python/Java field mapping, code-snippet format, and edge cases before creating the breakpoint.
5. **Expected correlation** — what result would confirm vs. disprove the hypothesis.
6. **Ask** — request confirmation/modification. _(Autonomous mode: replace with "Decision: proceeding.")_

State hypotheses as hypotheses until data confirms them:

```
WRONG: "Based on the code, the cache key mismatch is causing the latency issue."
RIGHT: "I suspect cache key mismatch may be involved. Let me set a breakpoint
        to capture the actual keys and confirm this hypothesis with data."
```

### Template B — Before running an analysis (jq / python / snapshot query)

1. **What data I have** — e.g. "50 snapshots from FraudService.authorize saved to file".
2. **What I don't know yet** — the open question this analysis answers.
3. **What aggregation/filter I'll run and why** — fields extracted, grouping applied.
4. **What the result would mean** — what pattern confirms an anomaly.

Never run an analysis command as a silent black box. Narrate first, then run it.

```
WRONG: [silently runs jq command, then shows results]
RIGHT: "I have 50 snapshots but don't know which orders are problematic.
        I'll extract orderId and paymentRef from each snapshot, group by orderId,
        and look for any orderId that has more than one distinct paymentRef —
        which would indicate a duplicate charge.
        [runs jq command]
        Results: 4 out of 35 orders have duplicate paymentRefs."
```

### Template C — After collecting data

1. **Evidence summary** — which correlation category, with the specific values.
2. **Correlation verdict** — confirmed / disproven / inconclusive.
3. **Next direction** — upstream / downstream / line-level / multi-snapshot, and which finding led there.
4. **Ask** — confirm before the next step. _(Autonomous mode: replace with "Decision: proceeding.")_

### Anti-Patterns (never do these)

- Setting a breakpoint without a clear hypothesis about what correlation to look for.
- Running unfiltered snapshot queries outside a stated discovery-analysis purpose.
- Querying snapshots and then not performing correlation analysis on the results.
- Choosing a direction without explaining which correlation finding led to it.
- Hand-transcribing snapshot values from the tool output into a script literal instead of parsing them programmatically (transcription errors silently corrupt aggregation), or `Read`/`cat`-ing a large result set (20+ snapshots) directly into context instead of `jq`/`python`-ing the saved file. Design targeted `custom_filters` from the sample snapshot first so the result is small in the first place.
- Running analysis commands without narrating what you're looking for and why.
- Omitting `capture_arguments` (required by the MCP).
- Proposing a breakpoint without a code-snippet display.
- Silently expanding queries or rechecking status aggressively without telling the user.

## Required Inputs Before Debugging

Collect these first:

- Problem description.
- Service name.
- Environment.
- Source path(s).
- Suspected entry point (if known).
- For latency issues: explicit threshold and expected baseline.

If any required input is missing, ask for it before proceeding.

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

- Check `body.captures.entry.arguments` across multiple snapshots
- Look for: unexpected values, edge cases, specific patterns that only appear in failing cases
- If suspicious inputs found -> go **upstream** to find who passed them

**2. Return correlation** — Does the output indicate wrong behavior?

- Check `body.captures.return.return_value` and `body.captures.return.throwable`
- Look for: wrong results, null where non-null expected, exceptions
- If inputs look correct but output is wrong -> go **downstream** (inside the function)

**3. Local-state correlation** — Do intermediate values drive wrong branches?

- Check `body.captures.lines.<line>.locals` or `body.captures.return.locals`
- Look for: variables with unexpected values at conditional branches, loop counters, flags
- If you need to trace variable changes -> go **line-level** within the same function
- Java `Map`/`HashMap` values appear as key/value `entries` (not `fields`); raise object depth / collection width if map contents are truncated.

**4. Cross-snapshot correlation** — What differs between good and bad cases?

- Compare multiple snapshots from the same breakpoint
- Look for: what's different in the inputs/outputs/locals between successful and failing invocations
- If the issue is intermittent -> use **multi-snapshot comparison** with higher `max_hits`

**After each analysis, state a verdict**: correlation confirmed, disproven, or inconclusive. This verdict determines your next move.

### Direction Choices — Where to Go Next

Based on the correlation analysis, choose one of these directions for the next iteration:

**Upstream (Caller)** — The inputs look suspicious and you need to find where they came from.

- Look at `body.stack[]` frames to identify the calling function
- Set breakpoint in the caller to see what inputs were passed and why
- Example: Argument `discount = -50` is clearly wrong -> go upstream to find who passed it

**Downstream (Callee)** — The inputs look fine but the return value is wrong. The problem is inside.

- Identify functions called within the current function
- Set breakpoint in the callee to measure its duration/behavior
- Example: `calculate_total(items)` receives valid items but returns `0` -> go inside
- For latency: compare child duration to parent duration — if one child accounts for most of the elapsed time, drill into it; if no child dominates, the cost is in the parent's own body, so go line-level.

**Line-level (Same Function)** — You need to see intermediate state within the function.

- Set breakpoint at a specific line number with `capture_locals`
- Use before/after suspicious assignments or at conditional branches
- Example: `if (found)` takes the wrong branch -> capture `found` value just before the `if`

**Multi-snapshot Comparison** — The issue is intermittent and you need to find the pattern.

- Set breakpoint with higher `max_hits` (e.g., 50-100)
- Query multiple snapshots and compare systematically
- Example: 1 in 10 requests fails -> capture 20 snapshots and find what differs

## Canonical Workflow

Every "confirm" / "ask user" step below operates under the Evidence-First Interaction Protocol's mode rule: in **autonomous mode**, replace the Ask with `Decision: proceeding with X` and continue (narration is never skipped). Per-step caveats are omitted to avoid repetition. **Exception:** deleting breakpoints (Phase 4) is destructive and always requires an explicit user ask, even in autonomous mode (see Critical Rule 8).

### Phase 1: Intake and Planning

1. Collect required inputs (see "Required Inputs Before Debugging" above).
2. Read relevant source files to understand the code.
3. Build a compact call graph of the suspected area.
4. Check whether candidate entry point is auto-instrumented (if so, skip it — place breakpoints on internal functions instead).
5. Form one explicit hypothesis tied to an observable value (see "What Makes a Good Hypothesis").
6. Propose one or more breakpoints with **code snippet** and request user confirmation.

Breakpoint proposal must include:

- `language` (Python or Java)
- location (`file_path`, `code_unit`, `class_name`, `method_name`, `line_number` if line-level)
- **code snippet** with line numbers (see `references/breakpoint-creation.md` for the display format)
- capture plan (`capture_arguments` with explicit names, `capture_return`, `capture_locals`, `max_hits`)
- `ttl_hours=24`
- what correlation you expect to find (e.g., "I expect slow requests to correlate with large item lists")

### Phase 2: Instrument and Validate

1. Create breakpoint(s) with `create_instrumentation` after user confirms (or, in autonomous mode, after stating `Decision: proceeding`). Record the returned `LocationHash`. `capture_arguments` must be explicit (no `["*"]` wildcard); keep `ttl_hours=24` and any `description` ≤ 50 chars.
2. If uncertain about exact argument names, read the target source file directly to verify before calling `create_instrumentation`.
3. Wait at least 2 minutes for status events to appear.
4. Use `check_instrumentation_status` (preferred) with explicit `start_time` and `end_time`. It returns ACTIVE/READY/ERROR/PENDING plus ACTIVE event timestamps; it does **not** detect DISABLED.
5. Interpret status and act:

   | Status     | Meaning                    | Action                                                                                |
   | ---------- | -------------------------- | ------------------------------------------------------------------------------------- |
   | `ACTIVE`   | Capturing (events present) | Use an ACTIVE event timestamp for `get_sample_snapshot_for_breakpoint`; go to Phase 3 |
   | `READY`    | Installed, no traffic yet  | Tell the user; ask before rechecking                                                  |
   | `PENDING`  | Still propagating          | Tell the user; ask before rechecking                                                  |
   | `ERROR`    | Instrumentation failed     | Inspect the error cause (below); revise location/parameters                           |
   | `DISABLED` | `max_hits` exhausted       | Delete and recreate with same/higher `max_hits` if more data needed                   |

6. Do not silently loop: after the first check, perform at most 3 automatic rechecks, narrating each. If no events appear, widen the window (from breakpoint creation time to now) before concluding there is no activity. If a previously ACTIVE breakpoint stops producing fresh events, it is likely DISABLED — confirm with `get_instrumentation_configuration_status` using explicit `status="DISABLED"` (also the tool for custom status-history ranges or pagination).
7. **ERROR causes:** `FILE_NOT_FOUND` (path doesn't match running app), `METHOD_NOT_FOUND` (function not found/not loaded), `LINE_NOT_EXECUTABLE` (comment/blank/declaration), `OVERLOADED_METHODS` (ambiguous Java method), `LANGUAGE_MISMATCH` (wrong `language`), `RUNTIME_ERROR` (other). Fix the named cause and recreate.

### Phase 3: Observe and Analyze

1. Fetch one sample snapshot with `get_sample_snapshot_for_breakpoint` to discover the data structure **and read its `field_documentation`** (authoritative field paths + filter patterns). Use this to design targeted `custom_filters` up front — narrowing the query is the best way to keep result sets small and avoid oversized batches. When several ACTIVE event timestamps exist, query the **oldest** first (more time for CloudWatch Logs ingestion), then the next-oldest before widening.

2. **Choose analysis mode based on what you know:**

   **Mode A — Targeted analysis** (preferred whenever you can name what you're looking for):
   Call `search_snapshots_for_status_event` with `custom_filters` to narrow to known targets (specific traceId, orderId, error type, duration threshold, etc.). Even in discovery, prefer the narrowest filter the sample structure supports — a focused query returning a handful of relevant snapshots beats a broad batch you then have to wade through.

   **Mode B — Discovery analysis** (you genuinely cannot yet name the anomaly):
   When no filter would help because you don't know which values are problematic:
   a. **Fetch a broad batch**: `search_snapshots_for_status_event` with `limit=20`, no `custom_filters` beyond the default locationHash scope. If multiple ACTIVE event timestamps exist, search them in parallel for broader coverage. If the initial batch shows no clear anomaly pattern, gradually increase the limit (e.g., 20 → 50 → 100).
   b. **Aggregate programmatically from the saved result — never hand-transcribe**: Always parse snapshot values with `jq`/`python` from the saved result, even for small batches. Do **not** retype values you see in the tool output into a script literal — a single mistyped `paymentRef`/`orderId` silently corrupts the aggregation. Large result sets are auto-persisted by the platform to a file (path shown in the tool output) in the wrapper format `{"result": "<escaped JSON>"}`; for smaller results not auto-persisted, save the raw tool output to a file yourself (Bash redirection or the Write tool) and parse that. **`jq`/`python` the file to extract only the fields you need — do not `Read`/`cat` a large file into context; it WILL exceed the context limit.** Unwrap with `json.loads(json.loads(open(file).read())['result'])` inside your script. After unwrapping, the snapshots are under `results[*].@message` (each `@message` is a raw JSON string — `json.loads` it again to reach `body.captures.*`); `snapshot_summaries` is a compact index. All analysis operates on the parsed file, not on context-window contents.
   c. **Aggregate locally**: Use jq or python against the saved file to extract key fields, group by a domain identifier (e.g., orderId, userId), and surface anomalies (duplicates, outliers, unexpected values). When combining results from multiple parallel queries, deduplicate by snapshot `id` before aggregating. Write the jq/python against the **actual field paths from your live sample snapshot** (step 1) — do not rely on canned recipes, which can be stale.
   d. **Identify anomalous cases** from the aggregation output.
   e. **Switch to Mode A** to drill into those specific cases with targeted filters.

   **Narrate** (Template B): Before running the aggregation, explain what fields you're extracting, what grouping you're applying, and what anomaly pattern you're looking for.

3. **Run the correlation analysis** (the four categories above) on the collected data.
4. **State your correlation verdict**: confirmed, disproven, or inconclusive.
5. **Choose your next direction** based on the verdict (upstream, downstream, line-level, or multi-snapshot).
6. Present findings and proposed next action to the user. Get confirmation before proceeding.
7. Repeat the core loop until evidence is sufficient.
8. If 3-4 loops leave the verdict inconclusive or domain-dependent, stop and ask the user for guidance.

### Phase 4: Closure

The "report" in this skill is **inline chat output**, not a written file. Your closure summary (and any interim status update) must be concise but complete enough for session continuity — a reader could pick up where you left off:

1. Produce an **inline summary** containing:
   - active breakpoints with location hashes and clear location context
   - key evidence (specific values, not full snapshot dumps)
   - correlation verdict for each step (confirmed / disproven / inconclusive)
   - current hypothesis and next direction
   - the **call-flow tree** below
   - the final correlation chain below
2. State the explicit **correlation chain**: `[input value] -> [intermediate effect] -> [observed problem]`.
3. Include a brief **call-flow tree** showing the investigated path, annotating each node (`OK` cleared / `X` issue / `?` investigating / `...` pending). This is inline output, not a separate report file. See `references/call-tree-and-directions.md` for the legend and annotation patterns.
4. Provide recommendations.
5. Ask user whether to delete breakpoints (always ask — destructive, even in autonomous mode).
6. Delete if requested:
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

## Reference Map

Read only what is needed:

- `references/breakpoint-creation.md` — location fields, Python/Java mapping, pre-flight checklist, code-snippet display
- `references/call-tree-and-directions.md` — visual call-tree patterns and direction examples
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
