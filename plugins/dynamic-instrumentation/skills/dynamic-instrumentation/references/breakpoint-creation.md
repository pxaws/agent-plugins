# Breakpoint Creation and Troubleshooting Reference

How to specify a breakpoint correctly, and what to do when it misfires.

## Two Instrumentation Levels

A breakpoint targets one of two levels, decided by whether you set `line_number`:

- **Method-level** (set `method_name`, omit `line_number`): captures at function entry and
  exit — `capture_arguments`, `capture_return` (return value + throwable), and execution
  duration. Use for "what went in / what came out / how long." `capture_locals` does not
  apply at this level.
- **Line-level** (set `line_number`, 1-based): captures the local variables in scope **at
  that line** via `capture_locals`. Use to inspect intermediate state mid-function (after an
  assignment, at a branch). No return value or duration is captured.

Rule of thumb: start method-level to bracket a function; drop to line-level when you need a
specific intermediate value — and for void/`None` methods that mutate a field (see
"Void / None-Return Mutated Fields" below).

## BREAKPOINT vs PROBE

`instrumentation_type` is `BREAKPOINT` (the default choice) or `PROBE`:

- **BREAKPOINT** — capture-limited by `max_hits` (default `100`); transitions to DISABLED once
  reached. Expires automatically at `ttl_hours` (set `ttl_hours = 24`). Use for a bounded
  investigation.
- **PROBE** — **method/function-level only** (`line_number` is ignored), and **not supported for
  JavaScript**. Has **no `max_hits`** (fires on every hit), which suits long-running observation.
  The trade-off: **a PROBE never expires on its own — `ttl_hours` is ignored — so you MUST delete
  it explicitly when done.** Don't rely on the 24h TTL to clean it up.

## Scoping to specific instances — `attribute_filters`

To apply a breakpoint only to certain service instances (e.g. one version or deployment), pass
`attribute_filters`: a list of groups, each a dict of OpenTelemetry resource-attribute names to
**exact-match** values (no wildcards/patterns), e.g.
`[{"service.version": "1.2.0", "deployment.environment": "prod"}]`. Conditions are AND-ed within a
group and groups are OR-ed together; up to 10 groups, keys 1–50 chars and values 1–100 chars. Omit
to apply to all instances.

## Capture-limit fields

When snapshot values come back truncated, raise the matching limit (all optional):
`max_string_length` (string truncation), `max_collection_width` (collection width),
`max_collection_depth` (nested collection depth), `max_object_depth` (object traversal depth),
`max_fields_per_object` (object field count), `max_stack_frames` / `max_stack_trace_size` (stack
capture). `capture_stack_trace` toggles stack capture (on by default). For truncated Java
`Map`/`HashMap` contents, raise `max_object_depth` / `max_collection_width`.

## Location Fields

- `file_path`: source file path in the running application.
- `code_unit`: Python module or Java package.
- `class_name`: class name when targeting a class method.
- `method_name`: function/method name.
- `line_number`: required for line-level breakpoints; omit for function/method-level.

## Python Mapping

- `code_unit` = module path (e.g., `services.billing`). Use `"__main__"` only for the script entrypoint.
- `method_name` = function name; `class_name` = class name if the method is in a class.
- Line numbers start at 1.

```
create_instrumentation(
    language="Python",
    file_path="/app/services/billing.py",
    code_unit="services.billing",
    method_name="generate_invoice",
    capture_arguments=["invoice_id", "customer_id", "amount"],
    ttl_hours=24,
    ...
)
```

### Direct import aliasing (important)

If a target function is imported by value (`from mod import func`), the SDK only wraps the
function inside the **defining** module and does not update imported aliases — so a breakpoint
on the defining module may never fire. Instead, target the **importing** module:

- `file_path` = the importing file (e.g. `__main__` → the app entrypoint).
- `method_name` = the alias as used at the call site. For `from mod import func`, use `func`.
  For `from mod import func as f`, use `f`.

## Java Mapping

**Use the simple class name, NOT the fully qualified name.**

- `code_unit` = package name (e.g., `com.amazon.sampleapp`).
- `class_name` = **simple class name only** (e.g., `OrderService`, not `com.example.OrderService`).
- `method_name` = method name. Note: Java may have **overloaded methods** (same name, different
  params) — an ambiguous target surfaces as `OVERLOADED_METHODS`; disambiguate by signature.

```
# Given: package com.amazon.sampleapp; public class OrderContext { ... }

create_instrumentation(
    language="Java",
    file_path="/path/to/OrderContext.java",
    code_unit="com.amazon.sampleapp",   # package name
    class_name="OrderContext",          # simple class name — NOT com.amazon.sampleapp.OrderContext
    method_name="getCustomer",
    capture_arguments=["customerId"],
    ttl_hours=24,
    ...
)
```

## Pre-flight Checklist

Before creating a breakpoint, read the relevant source files and verify:

1. `file_path` matches the deployed runtime source path.
2. `code_unit` matches the module/package exactly.
3. `class_name` is the simple name for Java (not FQCN).
4. `method_name` matches the executed symbol name.
5. `line_number` is executable code if line-level.
6. `capture_arguments` lists the correct parameter names.

## Code Snippet Display (when proposing breakpoints)

When proposing breakpoints, **read the local source file** and display a code snippet so the
user can verify the location.

**Method-level:**

```
File: /app/product_service.py
Class: CacheKeyNormalizer  (omit if no class)
Method: def normalize_for_lookup(self, product_id)
Capture arguments: ["product_id"]
```

**Line-level (target line + 2 lines context):**

```
File: /app/product_service.py
   40|     key = product_id
   41|     if settings["strip_whitespace"]:
>> 42|         key = key.strip()
   43|     if settings["lowercase"]:
   44|         key = key.lower()
Capture locals: ["key"]
```

## Argument Names

The MCP requires explicit `capture_arguments` — it does not infer them.

**Python:** read the source file directly, match the function/method signature, and list the
parameter names explicitly in `capture_arguments`.

**Java — positional names in snapshots:** Java bytecode does not always preserve parameter
names, so arguments **may** appear as **positional** names (`arg0`, `arg1`, ...) in snapshots
rather than by the names you pass to `capture_arguments`. When they do, map them by position to
the signature:

```
# Method signature:
#   calculateTotal(String productId, int quantity, String couponCode, String state)
#
# Snapshot arguments:
#   arg0 = productId
#   arg1 = quantity
#   arg2 = couponCode
#   arg3 = state
```

When building snapshot search filters, use the positional names:

```
@message like /"arg0"/ and @message like /"laptop"/     # filter by productId
@message like /"arg1"/ and @message like /"10"/          # filter by quantity
```

## max_hits and DISABLED

Breakpoints stop capturing after `max_hits` is reached, and their status transitions to
**DISABLED**. Use `max_hits=100` as the default. If a breakpoint is DISABLED due to max_hits
exhaustion and you need more snapshots, delete it and recreate it with the same parameters (or
a higher `max_hits`). When doing multi-phase debugging, check whether earlier breakpoints are
still ACTIVE before relying on them for new data. To recover ACTIVE timestamps from a
disabled breakpoint, query `get_instrumentation_configuration_status` with an earlier time
range, then use those timestamps to fetch snapshots.

## Void / None-Return Mutated Fields

**HARD RULE: If the target method returns `void` (Java) or `None` (Python), you MUST place a
line-level breakpoint on the line immediately after the assignment. Do NOT use a method-level
breakpoint to observe a mutated field.**

**Do not rely on `capture_return` for void methods.** This is a common false assumption:
"Java passes objects by reference, so `capture_return=true` will show the mutated field at
method exit." **This is wrong.** For void/None methods the SDK omits the `return` key from the
snapshot entirely — there is no `body.captures.return`. The `capture_arguments` snapshot
reflects **entry state only**, so a field assigned inside the method still shows its pre-call
value (`0`, `null`, or default). Setting `capture_return=true` on a void method does not
re-capture argument fields at exit.

What a method-level breakpoint on a void method actually gives you:

- No `body.captures.return` key at all
- The mutated field stuck at its pre-call value in `body.captures.entry.arguments`

The ONLY way to observe the post-mutation value is a **line-level breakpoint on the line
immediately after the assignment**, capturing the mutated object as a local:

```java
// Java example
void applyCouponDiscount(PricingContext ctx) {
    ctx.couponSavings = round(ctx.subtotal * couponRate);  // line 57
    ctx.orderAmount = ctx.orderAmount - ctx.couponSavings; // line 58  ← breakpoint here
}
// At line 58, ctx.couponSavings is already set — it appears in body.captures.lines.58.locals.ctx
```

**Proof (real snapshot from a method-level breakpoint on a `void` Java method with
`capture_return=true`).** Note: there is NO `return` key, and `couponSavings` is `0.0` even
though the method sets it — because the snapshot is entry-state only:

```json
{
  "body": {
    "captures": {
      "entry": {
        "arguments": {
          "ctx": {
            "type": "com.amazon.sampleapp.PricingService$PricingContext",
            "fields": {
              "subtotal": { "type": "java.lang.Double", "value": "299.99" },
              "orderAmount": { "type": "java.lang.Double", "value": "299.99" },
              "couponSavings": { "type": "java.lang.Double", "value": "0.0" }
            }
          }
        }
      }
    }
  }
}
```

There is no `body.captures.return`. `capture_return=true` was set and still produced nothing
at exit. This is why you must use a line-level breakpoint.

**When to apply this pattern:**

- Method signature is `void` / returns `None` (this alone is enough — apply the rule)
- The value you need is assigned inside the method, not passed in as an argument
- Method-level breakpoint snapshot shows the field as `0`, `null`, or its default value, and
  has no `body.captures.return` key

## Troubleshooting Playbooks

### Breakpoint in ERROR state

Check the `ErrorCause` field and act on it:

- `FILE_NOT_FOUND` — the file path may not match the running application.
- `METHOD_NOT_FOUND` — the function name may be incorrect or not loaded.
- `LINE_NOT_EXECUTABLE` — the line may be a comment, blank, or declaration.
- `OVERLOADED_METHODS` — ambiguous Java method; disambiguate by signature.
- `LANGUAGE_MISMATCH` — the wrong `language` was specified.
- `RUNTIME_ERROR` — other runtime failure.

Record the error and notify the user with the specific cause.

### Breakpoint stays in READY (no traffic)

The breakpoint installed but received no traffic. Tell the user, and ask whether this code
path is actually being executed and whether to wait longer or try a different location. If
traffic is known to hit the function but it stays READY, re-check Python direct-import aliasing
(instrument the importing module — see "Direct import aliasing" above).

### Breakpoint in DISABLED state

`max_hits` was exceeded. See "max_hits and DISABLED" above — recover ACTIVE timestamps via
`get_instrumentation_configuration_status` with an earlier time range, then delete and recreate
with a higher `max_hits` if more data is needed.

### No snapshot data found

1. Check your timestamp — try the 2nd or 3rd most recent ACTIVE event, not just the latest
   (older events have had more time to ingest).
2. CloudWatch Logs has ingestion delay (typically 1–3 minutes); wait and retry.
3. If still no data after waiting, notify the user.

## Parallel Breakpoints

Usually a single, well-chosen breakpoint is enough. Set **multiple breakpoints at once** only
when you genuinely don't know which of several functions is implicated — e.g. a latency chain
with several branches (compare durations), or an intermittent value/cache bug where you need
data from the **same request** across functions before the next problematic request arrives. If
you already have a strong hypothesis about one function, start there and expand only if needed.
