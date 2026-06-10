# Language Notes and Troubleshooting

Language-specific guidance and troubleshooting playbooks.

## Language-Specific Notes

### Python

- `code_unit` = module name (e.g., `__main__`, `myapp.utils`)
- `method_name` = function name
- `class_name` = class name if method is in a class
- Line numbers start at 1

Example:

```
create_instrumentation(
    language="Python",
    file_path="/app/services/billing.py",
    code_unit="services.billing",
    method_name="generate_invoice",
    capture_arguments=["invoice_id", "customer_id", "amount"],
    ttl_hours=24,  # Always use 24 hours for debugging
    ...
)
```

### Python: Direct Import Handling (Important)

If a target function is imported by value (e.g., `from mod import func`), the SDK only wraps the function
inside the defining module and does not update imported aliases. This can cause breakpoints to never fire.

**Rule**:

- If the call site uses a direct import, set the breakpoint location to the importing module.
- Use the alias name as `method_name`.
- Use the importing file as `file_path`.

**Example**:

```
from user_service import fetch_user_profile
...
fetch_user_profile(...)
```

Breakpoint should target:

- `code_unit="__main__"` (if the app is run as a script)
- `method_name="fetch_user_profile"`
- `file_path="/path/to/app.py"`

If aliasing is used (`from mod import func as f`), set `method_name="f"`.

### Python: Discovering Argument Names

The MCP requires explicit `capture_arguments`. To discover argument names:

1. **Read the source file** directly with your local file-reading tools. This
   returns the function source so you can identify parameter names.
2. **Match the signature** to the target function/method and choose
   `capture_arguments` explicitly from the parameter list.

### Java

**IMPORTANT: Use simple class name, NOT fully qualified name!**

- `code_unit` = package name (e.g., `com.example.service`)
- `class_name` = **simple class name only** (e.g., `OrderService`, NOT `com.example.service.OrderService`)
- `method_name` = method name
- Note: Java may have overloaded methods (same name, different params)

**Common Mistake:**

```
WRONG: class_name="com.example.service.OrderService"  # Fully qualified - will fail!
RIGHT: class_name="OrderService"                      # Simple name only
```

**Correct Example:**

```
create_instrumentation(
    language="Java",
    file_path="/src/main/java/com/example/service/OrderService.java",
    code_unit="com.example.service",  # Full package path here
    class_name="OrderService",         # Simple class name only!
    method_name="processOrder",
    capture_arguments=["orderId", "customerId"],
    ttl_hours=24,  # Always use 24 hours for debugging
    ...
)
```

**Real Example from OrderContext.java:**

```
# Given: package com.amazon.sampleapp; public class OrderContext { ... }

create_instrumentation(
    language="Java",
    file_path="/path/to/OrderContext.java",
    code_unit="com.amazon.sampleapp",  # Package name
    class_name="OrderContext",          # Simple class name, not com.amazon.sampleapp.OrderContext
    method_name="getCustomer",
    capture_arguments=["customerId"],
    ttl_hours=24,
    ...
)
```

### Java: Argument Names in Snapshots

Java bytecode does not always preserve parameter names. In snapshots, arguments appear as
positional names (`arg0`, `arg1`, `arg2`, ...) regardless of what you specify in `capture_arguments`.
Map them by position to the method signature:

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

## Error Handling

### Breakpoint in ERROR State

1. Record the error in the report
2. Check the `ErrorCause` field
3. Notify customer with specific issue:
   - FILE_NOT_FOUND: "The file path may not match the running application"
   - METHOD_NOT_FOUND: "The function name may be incorrect or not loaded"
   - LINE_NOT_EXECUTABLE: "This line may be a comment, blank, or declaration"
4. Ask customer for guidance

### Breakpoint Stays in READY State (5 min timeout)

1. Record in report that no traffic hit the breakpoint
2. Notify customer: "The breakpoint at [location] was successfully applied but received no traffic in 5 minutes."
3. Ask customer:
   - Is this code path being executed?
   - Should we wait longer?
   - Should we try a different location?
4. If traffic is known to hit the function but it stays READY, check for direct import aliasing.
   - If the call site uses `from module import func`, instrument the importing module instead.

### Breakpoint in DISABLED State

1. This means MaxHits was exceeded
2. Query `get_instrumentation_configuration_status` with earlier time range to find ACTIVE timestamps
3. Use those timestamps to query snapshots
4. Record in report that breakpoint auto-disabled due to hit limit

### No Snapshot Data Found

1. **First, check your timestamp**: Are you using the latest timestamp? Try the 2nd or 3rd latest instead
2. CloudWatch Logs has ingestion delay (typically 1-3 minutes)
3. If using an older timestamp and still no data, wait another 2-3 minutes and retry
4. If still no data after waiting, notify customer

## Best Practices

### Void / None-Return Methods That Mutate Arguments

**HARD RULE: If the target method returns `void` (Java) or `None` (Python), you MUST
place a line-level breakpoint on the line immediately after the assignment. Do NOT use
a method-level breakpoint to observe a mutated field.**

**Do not rely on `capture_return` for void methods.** This is a common false assumption:
"Java passes objects by reference, so `capture_return=true` will show the mutated field
at method exit." **This is wrong.** For void/None methods the SDK omits the `return`
key from the snapshot entirely — there is no `body.captures.return`. The `capture_arguments`
snapshot reflects **entry state only**, so a field assigned inside the method still
shows its pre-call value (`0`, `null`, or default). Setting `capture_return=true` on a
void method does not re-capture argument fields at exit.

What a method-level breakpoint on a void method actually gives you:

- No `body.captures.return` key at all
- The mutated field stuck at its pre-call value in `body.captures.entry.arguments`

The ONLY way to observe the post-mutation value is a **line-level breakpoint on the
line immediately after the assignment**, capturing the mutated object as a local:

```java
// Java example
void applyCouponDiscount(PricingContext ctx) {
    ctx.couponSavings = round(ctx.subtotal * couponRate);  // line 57
    ctx.orderAmount = ctx.orderAmount - ctx.couponSavings; // line 58  ← breakpoint here
}
// At line 58, ctx.couponSavings is already set — it appears in body.captures.lines.58.locals.ctx
```

**Proof (real snapshot from a method-level breakpoint on a `void` Java method with
`capture_return=true`).** Note: there is NO `return` key, and `couponSavings` is `0.0`
even though the method sets it — because the snapshot is entry-state only:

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
- Method-level breakpoint snapshot shows the field as `0`, `null`, or its default value,
  and has no `body.captures.return` key

### Parallel Breakpoints

Usually a single, well-chosen breakpoint is enough. Set **multiple breakpoints at once** only when you genuinely don't know which of several functions is implicated — e.g. a latency chain with several branches (compare durations), or an intermittent value/cache bug where you need data from the **same request** across functions before the next problematic request arrives. If you already have a strong hypothesis about one function, start there and expand only if needed.
