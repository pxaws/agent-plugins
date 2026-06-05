# MCP Tools Quick Reference

## Dynamic Instrumentation Tools (applicationsignals MCP)

### create_instrumentation

Create a breakpoint or probe at a code location.

```python
create_instrumentation(
    # Required
    instrumentation_type="BREAKPOINT",  # or "PROBE"
    service="order-service",
    environment="beta",
    language="Python",  # or "Java"
    file_path="/app/service.py",

    # Location (optional - refine target)
    code_unit="mymodule",           # module (Python) or package (Java)
    class_name="MyClass",           # class name (mainly Java)
    method_name="my_function",      # function/method name
    line_number=42,                 # specific line (line-level breakpoint)

    # Capture config
    capture_arguments=["arg1", "arg2"],  # REQUIRED - explicit argument names
    capture_return=True,                 # default: True
    capture_stack_trace=True,            # default: True
    capture_locals=["var1", "var2"],     # local vars (line-level only)
    max_hits=100,
    ttl_hours=24  # recommended for debugging sessions
)
```

**Important**:

- `capture_arguments` is required. The MCP does not infer argument names. Read the target source file directly to discover argument names before creating.
- `capture_arguments=["*"]` is not supported; wildcards are stripped.
- `description` must be **50 characters or fewer**. Keep it short (e.g., "debug auth 403", "check cache key"). The API rejects longer descriptions.

**Returns**:

- `LocationHash` (16-char hex) - save this for later operations!
- `CreatedAt` (ISO 8601 timestamp) - useful reference when choosing the status query time window

---

### list_instrumentations

List all active instrumentations for a service/environment.

```python
list_instrumentations(
    service="order-service",
    environment="beta",
    instrumentation_type="BREAKPOINT"  # or "PROBE"
)
```

---

### get_instrumentation

Get static configuration details. Supports lookup by hash or by code location.

```python
# By location hash (preferred)
get_instrumentation(
    service="order-service",
    environment="beta",
    instrumentation_type="BREAKPOINT",
    location_hash="abc123def4567890"
)

# By code location
get_instrumentation(
    service="order-service",
    environment="beta",
    instrumentation_type="BREAKPOINT",
    language="Python",
    file_path="/app/service.py",
    method_name="my_function"
)
```

---

### delete_instrumentation

Remove a single instrumentation. Supports lookup by hash or by code location.

```python
delete_instrumentation(
    service="order-service",
    environment="beta",
    instrumentation_type="BREAKPOINT",
    location_hash="abc123def4567890"
)
```

---

### batch_delete_instrumentations_by_scope

Delete all instrumentations matching a service/environment/type.

```python
batch_delete_instrumentations_by_scope(
    service="order-service",
    environment="beta",
    instrumentation_type="BREAKPOINT"
)
```

Use this for cleanup at the end of a debugging session when multiple breakpoints exist.

---

### check_instrumentation_status (preferred)

Consolidated status check in one call.
The `created_at` timestamp is automatically fetched from the instrumentation configuration.
`start_time` and `end_time` are required.

```python
check_instrumentation_status(
    service="order-service",
    environment="beta",
    instrumentation_type="BREAKPOINT",
    location_hash="abc123def4567890",  # from create response

    # Required time range
    start_time="2026-02-12T22:00:00Z", # explicit status query start
    end_time="2026-02-12T23:00:00Z"    # explicit status query end
)
```

**Returns**: Consolidated status report with:

- ACTIVE status (confirmed/not confirmed)
- READY status (confirmed/not confirmed)
- ERROR status (confirmed/not confirmed)
- OVERALL STATUS: ACTIVE | READY | ERROR | PENDING
- SNAPSHOT QUERY TIP with timestamp for `search_snapshots_for_status_event`

**Use this instead of multiple `get_instrumentation_configuration_status` calls!**

---

### get_instrumentation_configuration_status

Get status history for a specific status. **Use `check_instrumentation_status` instead for normal workflow.**

Use this tool for:

- Checking DISABLED status (hit-limit scenarios)
- Custom time range queries
- Paginating large event sets

```python
get_instrumentation_configuration_status(
    service="order-service",
    environment="beta",
    instrumentation_type="BREAKPOINT",
    location_hash="abc123def4567890",

    # Required - explicit status
    status="DISABLED",                  # or READY/ACTIVE/ERROR

    # Optional filters
    start_time="2025-01-15T00:00:00Z",  # time range
    end_time="2025-01-15T23:59:59Z"
)
```

**Returns**: Status + list of events with timestamps
**Important**:

- Do not omit `status` to query "all statuses" (API defaults to ACTIVE when omitted)
- A status is confirmed only when status events are present (not from CURRENT STATUS alone)
- Prefer `check_instrumentation_status` for the standard consolidated status check flow

---

### get_sample_snapshot_for_breakpoint

Fetch one snapshot to discover structure before building filters.

```python
get_sample_snapshot_for_breakpoint(
    service_name="order-service",
    environment="beta",
    location_hash="abc123def4567890",
    status_timestamp="2025-01-15T10:42:00Z"  # from status event
)
```

**Parameters**:

- `include_raw` (bool, default False) — When False, snapshots larger than 10 KB are replaced with a compact parsed summary. Set True to force the full raw snapshot.

**Returns**: JSON with one sample snapshot. For small snapshots (≤10 KB), the full raw snapshot is returned. For large snapshots (>10 KB), a parsed summary is returned with:

- `sample_snapshot.entry_arguments` — argument names and previewed values at entry
- `sample_snapshot.return_value` — return value (primitives shown directly, objects show `fields_preview` with one level of values expanded)
- `sample_snapshot.entry_locals` / `return_locals` — local variables
- `sample_snapshot.throwable` — exception info if thrown
- `sample_snapshot.line_local_previews` — local variables at instrumented lines
- `sample_snapshot.duration_ms` — execution time in milliseconds (method-level only)
- `sample_snapshot.location` — breakpoint location metadata
- `sample_snapshot.trace` — trace context (traceId, spanId)
- `sample_snapshot.stack_preview` — top 5 stack frames
- `note` — present when raw snapshot was replaced; suggests using `include_raw=True`
- `field_documentation` — explains each field's meaning and filter patterns

---

### search_snapshots_for_status_event

Query CloudWatch Logs for captured snapshot data. **Use the timestamp from status events!**

```python
search_snapshots_for_status_event(
    service_name="order-service",
    environment="beta",
    location_hash="abc123def4567890",
    status_timestamp="2025-01-15T10:42:00Z",  # from status event
    custom_filters=[
        '@message like /"arguments"/ and @message like /"order_id"/'
    ]
)
```

**Returns**: JSON with snapshot data including:

- `snapshot_summaries` — compact list with timestamp, snapshot_id, traceId, spanId, location_hash
- `results` — raw CloudWatch query results (each with `@timestamp` and `@message` containing full snapshot JSON)
- `query_string` — the actual Logs Insights query used
- Parse `results[*].@message` as JSON to access `captures` data for correlation analysis

---

### Inspecting source code

The applicationsignals MCP does not provide a source-inspection tool. To discover
argument names and code structure before creating a breakpoint, read the target
source file directly with your local file-reading tools.

**Do this when**:

- You need to verify exact argument names before `create_instrumentation`
- You're unsure about the code structure around a target line
- The function signature is complex or has many parameters

---

## Status State Reference

| Status     | Meaning                                        | Next Action                       |
| ---------- | ---------------------------------------------- | --------------------------------- |
| `READY`    | Waiting for traffic                            | Notify customer, wait             |
| `ACTIVE`   | Confirmed only when ACTIVE status events exist | Wait 2-3 min, query snapshots     |
| `ERROR`    | Instrumentation failed                         | Check ErrorCause, notify customer |
| `DISABLED` | Hit limit exceeded                             | Query with earlier time range     |

## Error Causes

| ErrorCause            | Meaning                             |
| --------------------- | ----------------------------------- |
| `FILE_NOT_FOUND`      | File path doesn't match running app |
| `METHOD_NOT_FOUND`    | Function not found or not loaded    |
| `LINE_NOT_EXECUTABLE` | Line is comment/blank/declaration   |
| `OVERLOADED_METHODS`  | Ambiguous method (Java)             |
| `LANGUAGE_MISMATCH`   | Wrong language specified            |
| `RUNTIME_ERROR`       | Other runtime error                 |

---

## Status API Rules

**Preferred**: Use `check_instrumentation_status` for a single consolidated status call.

**Fallback**: Use `get_instrumentation_configuration_status` with explicit `status` for DISABLED checks, custom time ranges, or pagination.

**After breakpoint creation:**

1. Wait at least 2 minutes before the first status check.
2. Perform ONE status check.
3. If PENDING/READY: ask user before rechecking. Maximum 3 automatic rechecks.

**Status actions:**

- ACTIVE -> proceed to snapshot query
- READY -> ask user to generate traffic
- ERROR -> investigate error cause
- PENDING -> ask user if they want to wait and recheck
- DISABLED -> breakpoint exhausted `max_hits`. Delete and recreate with the same or higher `max_hits` if more data is needed.

**DISABLED detection:** `check_instrumentation_status` does not check DISABLED status. If a breakpoint was previously ACTIVE but has no recent events, use `get_instrumentation_configuration_status` with `status=DISABLED` to check whether it was disabled due to `max_hits` exhaustion. If the most recent ACTIVE event is significantly older than expected given ongoing traffic, the breakpoint is likely DISABLED — check explicitly before assuming it is still capturing.

**Time window selection:** If no events are found in the initial time window, try a larger window (e.g., from breakpoint creation time to now) before concluding the breakpoint has no activity.

## Snapshot Query Rules

**Use filters for targeted search.** For discovery analysis (Phase 3, Mode B), broad fetches without custom_filters are acceptable — but always save results to a file and aggregate locally rather than reading raw data into context.

1. Call `get_sample_snapshot_for_breakpoint` first — inspect the raw snapshot JSON and the `field_documentation` to understand the data structure and available fields.
2. Choose your analysis mode:
   - **Targeted**: Construct `custom_filters` relevant to your hypothesis. Use as many filters as possible to narrow scope. Use default limit (10).
   - **Discovery**: Omit `custom_filters`, use `limit=20` (increase gradually to 50/100 if patterns are not found), save results to a file, and aggregate with jq/python to find anomaly patterns. Then switch to targeted mode to drill in.
3. If insufficient results: ask user before extending time range or relaxing filters.

### Understanding Search Results

The `snapshot_summaries` in search results are a compact overview (timestamp, snapshot_id, traceId, location_hash). Full capture data is in `results[*].@message` — parse as JSON and navigate the `captures` object. For large result sets, use python or jq to extract specific fields from `@message`.

### Search Window Timing

The search window for `search_snapshots_for_status_event` is asymmetric: `status_timestamp - 5 seconds` to `status_timestamp + 1 minute` (~65 seconds total, biased forward). The window for `get_sample_snapshot_for_breakpoint` is wider: `status_timestamp - 30 seconds` to `status_timestamp + 90 seconds` (~2 minutes).

Use timestamps from `check_instrumentation_status` ACTIVE events. **Start with the oldest event timestamp** — older events have had more time for CloudWatch Logs ingestion. If no results are found, try the next-oldest timestamp before expanding the search.

### Filter Patterns by Problem Type

Snapshot logs are JSON. Use JSON field access for top-level/shallow fields (faster, exact match). Use `@message like` only for deep nested captures where field auto-discovery may not reach.

| Problem             | Filter Pattern                                                     |
| ------------------- | ------------------------------------------------------------------ |
| Specific method     | `instrumentation.location.methodName = "<method_name>"`            |
| Specific trace      | `trace.traceId = "<trace_id>"`                                     |
| Duration threshold  | `duration > <ms>`                                                  |
| Specific argument   | `@message like /"arguments"/ and @message like /"<param_name>"/`   |
| Argument with value | `@message like /"<param_name>"/ and @message like /(?i)"<value>"/` |
| Return value        | `@message like /"returnValue"/ and @message like /(?i)"<value>"/`  |
| Local variable      | `@message like /"locals"/ and @message like /"<var_name>"/`        |
| Line-level event    | `@message like /"lines"/ and @message like /"<line_number>"/`      |
| Exclude noise       | `@message not like /(?i)<noise_regex>/`                            |

## Snapshot Field Reference

### Function-level captures

- `captures.entry.arguments.<name>` — input arguments at entry
- `captures.return.returnValue` — function return value
- `captures.return.arguments.<name>` — argument values at return (shows mutations)
- `captures.return.throwable` — exception info (`type`, `message`, stacktrace)
- `captures.entry.locals.<name>` / `captures.return.locals.<name>` — local variables

### Line-level captures

- `captures.lines.<line>.locals.<name>` — local variables at specific instrumented line

### Metadata

- `instrumentation.location.*` — breakpoint location metadata
- `trace.traceId` — request correlation ID
- `duration` — execution duration in milliseconds (method-level only; absent for line-level)
- `stack[*]` — call stack frames (`fileName`, `function`, `lineNumber`)
- `locationHash` — breakpoint identifier
- `thread.id` / `thread.name` — **records the DI agent's snapshot collector thread, NOT the actual application thread that executed the instrumented code.** Do not rely on this field to identify which application thread hit the breakpoint.

### Entry vs Return Distinction

- `captures.entry`: values at function entry (arguments and locals at that point)
- `captures.return`: values at function exit (arguments may have mutated, return value and throwable available)
- Compare entry vs return arguments to detect mutation during execution
