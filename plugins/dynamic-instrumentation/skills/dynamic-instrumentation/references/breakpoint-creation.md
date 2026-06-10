# Breakpoint Creation Reference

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
`language-and-troubleshooting.md`).

## Breakpoint Location Fields

- `file_path`: source file path in the running application.
- `code_unit`: Python module or Java package.
- `class_name`: class name when targeting a class method.
- `method_name`: function/method name.
- `line_number`: required for line-level breakpoints; omit for function/method-level.

### Python mapping rules

- `code_unit` = module path (e.g., `services.billing`). Use `"__main__"` only for script entrypoint.
- For direct import aliasing (`from mod import func`): target the importing module and use alias as `method_name`.

### Java mapping rules

- `code_unit` = package name (e.g., `com.amazon.sampleapp`).
- `class_name` = simple class name only (NOT fully qualified).

### Pre-flight checklist

Before creating a breakpoint, read the relevant source files and verify:

1. `file_path` matches deployed runtime source path.
2. `code_unit` matches module/package exactly.
3. `class_name` is simple name for Java (not FQCN).
4. `method_name` matches executed symbol name.
5. `line_number` is executable code if line-level.
6. `capture_arguments` lists correct parameter names.

### max_hits Exhaustion

Breakpoints stop capturing after `max_hits` is reached, and their status transitions to **DISABLED**. Use `max_hits=100` as the default. Check for DISABLED status to know whether a breakpoint has exhausted its quota. If a breakpoint is DISABLED due to max_hits exhaustion and you need more snapshots, delete it and recreate it with the same parameters (or a higher `max_hits`). When doing multi-phase debugging, check whether earlier breakpoints are still ACTIVE before relying on them for new data.

### Code Snippet Display (when proposing breakpoints)

When proposing breakpoints, **read the local source file** and display a code snippet so users can verify the location.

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
