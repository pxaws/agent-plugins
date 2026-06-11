---
name: dynamic-instrumentation
description: "Interactive, evidence-based debugging of running AWS services using Application Signals Dynamic Instrumentation. Place breakpoints/probes on live code, capture argument/return/local snapshots, and root-cause latency or errors with correlation-driven analysis. Use when the user says: set a breakpoint on a running service, capture a snapshot in prod, why is this request slow/failing in production, debug a live service without redeploying, dynamic instrumentation, Application Signals breakpoint."
license: Apache-2.0
metadata:
  tags: aws, application-signals, dynamic-instrumentation, debugging, observability, breakpoint, snapshot, root-cause, cloudwatch
---

# Dynamic Instrumentation Debugging Skill

Evidence-first, collaborative debugging of **running** AWS services using AWS Application
Signals Dynamic Instrumentation. Place breakpoints on live code, capture argument/return/local
snapshots, and root-cause latency or errors without redeploying. Speak in hypotheses until
snapshot data confirms a correlation — never claim a root cause from code inspection alone.

## Operating Contract

This is the operating contract for the whole skill. Before every significant action, narrate
what was observed, what is proposed, and what result would confirm or disprove the current
hypothesis — then act. Two interaction modes govern how each step ends:

- **Confirmation mode** (default): end each proposal with an **Ask** and wait for the user.
- **Autonomous mode** (user granted upfront approval, e.g. "just go ahead, don't ask"):
  replace every Ask with `Decision: proceeding with X` and continue.

Narration is **never** skipped in either mode. This mode rule applies to every step below, so
per-step caveats are omitted. **One exception:** deleting breakpoints is destructive and
**always** requires an explicit user ask, even in autonomous mode.

### How to narrate

Before any significant action, state briefly:

1. **Observation** — what was seen in the code/data that prompts this.
2. **Hypothesis** — tied to an observable value ("I suspect X because…").
3. **Proposed action** — the specific breakpoint or analysis.
4. **Expected correlation** — what result would confirm vs. disprove the hypothesis.

Then Ask (confirmation mode) or state `Decision: proceeding` (autonomous mode).

### Anti-Patterns (never do these)

- Running unfiltered snapshot queries outside a stated discovery-analysis purpose.
- Hand-transcribing snapshot values or `Read`/`cat`-ing large result sets instead of parsing
  saved output with `jq`/`python`.
- Silently expanding queries or rechecking status aggressively without telling the user.
- Running an analysis command as a silent black box (see Step 3 for the narrate-then-run rule).

## Required Inputs Before Debugging

Collect these first; if any is missing, ask for it before proceeding:

- Problem description.
- Service name.
- Environment.
- Source path(s).
- Suspected entry point (if known).
- For latency issues: explicit threshold and expected baseline.

## The Debugging Loop

Debugging is an iterative search through a **correlation space**. Each cycle is one testable
hypothesis:

```
1. HYPOTHESIZE — form a testable prediction about what value/behavior causes the problem
2. INSTRUMENT  — place a breakpoint to capture the data that would prove or disprove it
3. OBSERVE     — collect snapshot data from the running application
4. CORRELATE   — analyze which captured values correlate with the problem
5. DECIDE      — based on the correlation result, choose the next direction
```

The key insight: **each breakpoint is a probe that tests a specific correlation hypothesis.**
The goal is not to inspect code randomly but to systematically narrow down which value, in
which function, causes the observed problem.

A good hypothesis is **tied to an observable value** and **testable with a breakpoint**:

```
WEAK:  "Something is wrong in the payment flow"
       (too vague — what would you capture? what would confirm it?)

GOOD:  "I suspect calculate_shipping() is slow for international addresses
        because it makes an uncached API call"
       (testable: capture address argument + measure duration;
        confirm: international addresses show high duration, domestic don't)
```

### Step 0: Intake and Planning

1. Collect required inputs (above).
2. Read relevant source files to understand the code.
3. Build a compact call graph of the suspected area.
4. Check whether the candidate entry point is auto-instrumented — if so, skip it and place
   breakpoints on internal functions instead.
5. Form one explicit hypothesis tied to an observable value.

### Step 1: Hypothesize and Propose the Breakpoint

Propose breakpoint(s) and narrate (How to narrate, above). A proposal must include:

- `language` — `Python` or `Java`.
- **Location fields** — `file_path`, `code_unit`, `class_name`, `method_name`, and
  `line_number` (line-level only).
- A **code snippet with line numbers** so the user can verify the location.
- An explicit **capture plan**. Required every time:
  - `capture_arguments` — explicit argument names; **no `["*"]` wildcard** (the MCP does not
    infer argument names).
  - `ttl_hours = 24`.
  - `description` ≤ 50 chars (if set) — e.g. "debug auth 403", "check cache key".
  - `capture_return` / `capture_locals` / `max_hits` as the breakpoint level needs.
- **Expected correlation** — what result would confirm vs. disprove (e.g. "I expect slow
  requests to correlate with large item lists").

If uncertain about exact argument names, read the target source file directly to verify before
calling `create_instrumentation`. Field-to-language mapping (Python module vs. Java package,
simple class name vs. FQCN, positional argument names, void/None field-mutation rule) lives in
`references/breakpoint-creation.md` — consult it when building the location fields.

### Step 2: Instrument and Validate

1. Create the breakpoint(s) with `create_instrumentation` after confirmation (or
   `Decision: proceeding`). Record the returned `LocationHash`.
2. Wait **at least 2 minutes** for status events to appear.
3. Use `check_instrumentation_status` (preferred) with explicit `start_time` and `end_time`. It
   returns ACTIVE/READY/ERROR/PENDING plus ACTIVE event timestamps; it does **not** detect
   DISABLED.
4. Interpret status and act:

   | Status     | Meaning                    | Action                                                                                 |
   | ---------- | -------------------------- | -------------------------------------------------------------------------------------- |
   | `ACTIVE`   | Capturing (events present) | Use an ACTIVE event timestamp for `get_sample_snapshot_for_breakpoint`; go to Step 3   |
   | `READY`    | Installed, no traffic yet  | Tell the user; ask before rechecking                                                   |
   | `PENDING`  | Still propagating          | Tell the user; ask before rechecking                                                   |
   | `ERROR`    | Instrumentation failed     | See ERROR causes in `references/breakpoint-creation.md`; fix the named cause, recreate |
   | `DISABLED` | `max_hits` exhausted       | Delete and recreate with same/higher `max_hits` if more data needed                    |

5. Do not silently loop: after the first check, perform at most 3 automatic rechecks, narrating
   each. If no events appear, widen the window (from breakpoint creation time to now) before
   concluding there is no activity. If a previously ACTIVE breakpoint stops producing fresh
   events, it is likely DISABLED — confirm with `get_instrumentation_configuration_status` using
   explicit `status="DISABLED"` (also the tool for custom status-history ranges or pagination).

### Step 3: Observe and Analyze

1. Fetch one sample snapshot with `get_sample_snapshot_for_breakpoint` to discover the data
   structure **and read its `field_documentation`** (authoritative field paths + filter
   patterns). Use this to design targeted `custom_filters` up front — narrowing the query is the
   best way to keep result sets small and avoid oversized batches. When several ACTIVE event
   timestamps exist, query the **oldest** first (more time for CloudWatch Logs ingestion), then
   the next-oldest before widening.

2. **Choose analysis mode based on what you know:**

   **Mode A — Targeted analysis** (preferred whenever you can name what you're looking for):
   Call `search_snapshots_for_status_event` with `custom_filters` to narrow to known targets
   (specific traceId, orderId, error type, duration threshold, etc.). Even in discovery, prefer
   the narrowest filter the sample structure supports — a focused query returning a handful of
   relevant snapshots beats a broad batch you then have to wade through.

   **Mode B — Discovery analysis** (you genuinely cannot yet name the anomaly):
   a. **Fetch a broad batch**: `search_snapshots_for_status_event` with `limit=20`, no
   `custom_filters` beyond the default locationHash scope. If multiple ACTIVE event
   timestamps exist, search them in parallel for broader coverage. If the initial batch shows
   no clear anomaly pattern, gradually increase the limit (e.g., 20 → 50 → 100).
   b. **Aggregate programmatically from the saved result — never hand-transcribe**: Always parse
   snapshot values with `jq`/`python` from the saved result, even for small batches. Do
   **not** retype values you see in the tool output into a script literal — a single mistyped
   `paymentRef`/`orderId` silently corrupts the aggregation. Large result sets are
   auto-persisted by the platform to a file (path shown in the tool output) in the wrapper
   format `{"result": "<escaped JSON>"}`; for smaller results not auto-persisted, save the raw
   tool output to a file yourself (Bash redirection or the Write tool) and parse that.
   **`jq`/`python` the file to extract only the fields you need — do not `Read`/`cat` a large
   file into context; it WILL exceed the context limit.** Unwrap with
   `json.loads(json.loads(open(file).read())['result'])` inside your script. After unwrapping,
   the snapshots are under `results[*].@message` (each `@message` is a raw JSON string —
   `json.loads` it again to reach `body.captures.*`); `snapshot_summaries` is a compact index.
   All analysis operates on the parsed file, not on context-window contents.
   c. **Aggregate locally**: Use jq or python against the saved file to extract key fields, group
   by a domain identifier (e.g., orderId, userId), and surface anomalies (duplicates,
   outliers, unexpected values). When combining results from multiple parallel queries,
   deduplicate by snapshot `id` before aggregating. Write the jq/python against the **actual
   field paths from your live sample snapshot** (step 1) — do not rely on canned recipes,
   which can be stale.
   d. **Identify anomalous cases** from the aggregation output, then **switch to Mode A** to
   drill into those specific cases with targeted filters.

   **Narrate before running any aggregation** — state what fields you'll extract, the grouping
   you'll apply, and the anomaly pattern you're looking for, then run it. Never run an analysis
   command as a silent black box:

   ```
   WRONG: [silently runs jq command, then shows results]
   RIGHT: "I have 50 snapshots but don't know which orders are problematic.
           I'll extract orderId and paymentRef from each snapshot, group by orderId,
           and look for any orderId that has more than one distinct paymentRef —
           which would indicate a duplicate charge.
           [runs jq command]
           Results: 4 out of 35 orders have duplicate paymentRefs."
   ```

3. **Run the correlation analysis.** After collecting data, check these four categories — each
   maps to a next direction (Step 4). State the captured values, not full snapshot dumps.

   - **Java `Map`/`HashMap`** values appear as key/value `entries` (not `fields`); raise object
     depth / collection width if map contents are truncated.

4. **State a correlation verdict**: confirmed, disproven, or inconclusive. This verdict drives
   the next move.

### Step 4: Correlate and Decide the Next Direction

Map the correlation finding to the next direction:

| Correlation finding                          | Field to check                                   | Next direction                        |
| -------------------------------------------- | ------------------------------------------------ | ------------------------------------- |
| Suspicious **INPUT** values co-occur w/ fail | `body.captures.entry.arguments`                  | **UPSTREAM** — find who passed them   |
| Inputs OK but **RETURN** is wrong            | `body.captures.return.return_value`/`.throwable` | **DOWNSTREAM** — go inside the fn     |
| A branch turns on an **intermediate** value  | `body.captures.lines.<line>.locals`              | **LINE-LEVEL** — capture locals there |
| Intermittent / differs across runs           | compare N snapshots (raise `max_hits`)           | **MULTI-SNAPSHOT** — good vs. bad     |

- **Upstream:** read `body.stack[]` frames to identify the caller; breakpoint there to see what
  inputs were passed and why. E.g. `discount = -50` is clearly wrong → find who passed it.
- **Downstream:** breakpoint in a callee to measure its duration/behavior. For latency, compare
  child duration to parent: if one child dominates the elapsed time, drill into it; if no child
  dominates, the cost is in the parent's own body → go line-level.
- **Line-level:** breakpoint at a specific line with `capture_locals`, before/after a suspicious
  assignment or at a branch.
- **Multi-snapshot:** higher `max_hits` (e.g. 50–100); query many snapshots and compare what
  differs between successful and failing invocations.

Then:

1. Present findings and the proposed next action; get confirmation (or `Decision: proceeding`).
2. Repeat the loop until evidence is sufficient.
3. If 3–4 loops leave the verdict inconclusive or domain-dependent, stop and ask the user for
   guidance.

### Step 5: Closure

The "report" is **inline chat output**, not a written file. The closure summary (and any interim
status update) must be concise but complete enough for session continuity — a reader could pick
up where it left off. Produce an **inline summary** containing:

- Active breakpoints with location hashes and clear location context.
- Key evidence (specific values, not full snapshot dumps).
- Correlation verdict for each step (confirmed / disproven / inconclusive).
- Current hypothesis and next direction.
- The explicit **correlation chain**: `[input value] -> [intermediate effect] -> [observed problem]`.
- A brief **call-flow tree** of the investigated path, annotating each node (`OK` cleared / `X`
  issue / `?` investigating / `...` pending). See `references/call-tree-and-directions.md` for
  the legend and annotation patterns.
- Recommendations.

Then ask the user whether to delete breakpoints (always ask — destructive, even in autonomous
mode), and delete if requested:

- `delete_instrumentation` for individual breakpoints.
- `batch_delete_instrumentations_by_scope` to delete all breakpoints for the service/environment.

## Critical Rules (quick-reference)

Details live inline at the step that uses each rule; this is the "if you skim everything else"
recap.

1. Never claim root cause without snapshot-data evidence.
2. Use `check_instrumentation_status` (preferred) for consolidated status checks.
3. Always wait at least 2 minutes after creating a breakpoint before status checks.
4. Always use `get_sample_snapshot_for_breakpoint` first to discover the snapshot data structure
   before running `search_snapshots_for_status_event`.
5. `capture_arguments` is required — the MCP does not infer argument names (no `["*"]` wildcard).
6. When proposing breakpoints, display a code snippet with line numbers.
7. Always ask before deleting breakpoints at session end — destructive, even in autonomous mode.
8. Void/None methods: to read a field assigned _inside_ the method, use a **line-level
   breakpoint after the assignment** with `capture_locals` — never `capture_return` (it does not
   capture mutated arguments for void methods). Full explanation in
   `references/breakpoint-creation.md`.

## Reference Map

Read only what is needed:

- `references/breakpoint-creation.md` — instrumentation levels, Python/Java location mapping,
  argument names, `max_hits`/DISABLED recovery, the void/None field-mutation rule, and ERROR-state
  troubleshooting.
- `references/call-tree-and-directions.md` — visual call-tree patterns and annotation legend.

## Example Requests

Natural-language requests that trigger this skill (the agent then collects the Required Inputs
above):

- "Our `checkout` service in prod is slow — p99 is ~3s but the SLA is 500ms, and it only seems to
  happen for some orders. Source is in `./services/checkout`. Can you instrument the running
  service and find the cause?"
- "The FraudService `authorize()` call intermittently double-charges. Capture its arguments in
  the prod environment and find which orderId ends up with a duplicate paymentRef."
- "This request returns 403 about 1 in 10 times. Instrument the auth check in `./auth` and compare
  snapshots between passing and failing calls — don't redeploy."
