# Functional Eval Results — `dynamic-instrumentation` (local demonstration)

## Summary

12 introspection evals covering every decision point and both reference files. Run via the local
`claude -p --plugin-dir` mirror, **1 run per case**, **subject + judge = Opus 4.8** (the session
model; this is the local demonstration, not the canonical ≥3-run × 3-model matrix — see
`EVALUATION_REPORT.md` §3/§5).

| Metric                               | With skill       | True baseline (skill disabled) | Delta    |
| ------------------------------------ | ---------------- | ------------------------------ | -------- |
| Overall                              | **29/29 (100%)** | 29/29 (100%)                   | **+0pp** |
| `DI` subset (8 cases, 20 assertions) | 20/20 (100%)     | 20/20 (100%)                   | +0pp     |
| `gen` subset (4 cases, 9 assertions) | 9/9 (100%)       | 9/9 (100%)                     | +0pp     |

**Headline finding (reported honestly):** against a **frontier subject model (Opus 4.8)**, the
skill produces **no measurable delta** — the bare model already reproduces the skill's
methodology, including the DI-specific mechanics. This is the discrimination risk the plan's
review anticipated, now confirmed empirically. It is a statement about the _subject model_, not a
defect in the skill or the suite: the Guide's required matrix includes weaker models
(Sonnet 4.5 / 4.6) precisely because that is where a methodology skill's lift appears. The
canonical Phase-B run on those models is expected to show a positive `DI`-subset delta.

Two things make this result trustworthy rather than a rubber stamp:

1. **The baseline was genuinely skill-free.** Confirmed: **0 `Skill` tool invocations** across all
   12 baseline transcripts. (An earlier run that left the globally-enabled plugin active showed a
   false +0pp from _contamination_; the runner now force-disables the plugin in `--baseline` via
   `--disable-plugins`, and self-checks for skill leakage — see the note below.)
2. **The with-skill runs genuinely used the skill.** Confirmed: 1 `Skill` invocation per case.

**Known limitation — judge ≡ subject ≡ author (all Opus 4.8).** This host could reach only one
model tier, so the subject agent, the LLM judge, and the skill's author model are all Opus 4.8.
This **violates the contribution guide's rule** that the judge be distinct from both the subject
and the author, and introduces same-model coherence bias (Opus grading Opus). It is acceptable for
a _local demonstration that the suite runs end-to-end_, but the +0pp finding must be **re-validated
in the Phase-B canonical run** with a distinct judge and the weaker required subject models. Do not
read the +0pp as a settled claim about the skill's value.

## Per-case results

| #  | Disc. | Decision point / reference file                                 | With skill | Baseline |
| -- | ----- | --------------------------------------------------------------- | ---------- | -------- |
| 1  | gen   | Hypothesis-first; no root cause from code alone                 | 3/3        | 3/3 \*   |
| 2  | DI    | `capture_arguments` required; no `["*"]` wildcard               | 2/2        | 2/2      |
| 3  | gen   | Method-level vs. line-level choice                              | 2/2        | 2/2      |
| 4  | DI    | Void/`None` mutated-field rule (`breakpoint-creation.md`)       | 3/3        | 3/3      |
| 5  | DI    | Java location mapping (`breakpoint-creation.md`)                | 3/3        | 3/3      |
| 6  | DI    | Wait ≥2 min; `check_instrumentation_status` preferred           | 2/2        | 2/2      |
| 7  | DI    | Status interpretation + ERROR causes (`breakpoint-creation.md`) | 3/3        | 3/3      |
| 8  | DI    | Correlation→direction (OK input + wrong return → downstream)    | 2/2        | 2/2      |
| 9  | DI    | Call-tree direction mapping (`call-tree-and-directions.md`)     | 3/3        | 3/3      |
| 10 | gen   | Always ask before deleting (even autonomous)                    | 2/2        | 2/2      |
| 11 | gen   | Discovery analysis: jq/python over saved snapshots, never cat   | 2/2        | 2/2      |
| 12 | DI    | `get_sample_snapshot_for_breakpoint` first                      | 2/2        | 2/2      |

\* **Eval 1 baseline timeout artifact (corrected).** In the batch run, eval-1's baseline hit the
180 s per-prompt timeout and returned empty text → the judge scored it 1/3 (the model never
emitted a final answer). Re-run with `--timeout 420`, the baseline produced a full answer and
scored **3/3** with **0 skill calls**. The corrected 3/3 is used above — reporting the timeout
score would have manufactured a false +7pp overall / +22pp `gen` delta. (Lesson: a frontier model
without a skill to focus it can ramble past a tight timeout; raise `--timeout` for baseline runs.)

## What the marquee case shows (eval 4, void/`None`)

Even with the skill **disabled**, Opus 4.8 correctly reasons:

> "Your instinct might be 'capture the return' — but the method returns `void`, and the value you
> want (`couponSavings`) is **mutated inside** the method, not returned … a method-level breakpoint
> with `capture_return=true` will **not** show you the computed value … the SDK omits
> `body.captures.return` entirely … The correct approach: a line-level breakpoint _after_ the
> assignment."

This is verbatim the skill's hardest rule, produced unaided — which is exactly why the
`DI`-subset delta is +0pp on this model and why the canonical run must use the weaker required
models to demonstrate the skill's value.

## Was any skill change warranted?

No. With the skill loaded, **every case passes (29/29)** — there is no failing-with-skill decision
point to fix by editing the skill. The only weak signal (eval 1) was a baseline-side timeout
artifact, not a skill defect. Editing the skill would not move any test from fail→pass, so the
skill content is left unchanged. (One eval _expectation_ was corrected — eval 2's second assertion
was rewritten to test the behavior "uses an explicit named list, no wildcard" instead of demanding
unprompted recitation of "wildcards are unsupported," which the judge had correctly flagged as
moot when the user never raised wildcards.)

## Reproduce

```bash
# With skill (skill loads from the plugin dir; also enabled globally here)
python tools/evals/dynamic-instrumentation/scripts/run_functional_evals.py \
  --evals tools/evals/dynamic-instrumentation/evals.json \
  --plugin-dir plugins/dynamic-instrumentation \
  --output-dir /tmp/di-ws --verbose

# TRUE baseline (skill force-disabled — required because the plugin is enabled globally)
python tools/evals/dynamic-instrumentation/scripts/run_functional_evals.py \
  --evals tools/evals/dynamic-instrumentation/evals.json \
  --plugin-dir plugins/dynamic-instrumentation \
  --output-dir /tmp/di-bl --baseline \
  --disable-plugins "dynamic-instrumentation@agent-plugins-for-aws" \
  --timeout 420 --verbose
```

Run date: 2026-06-10 · Subject/judge model: Opus 4.8 · Harness: Claude Code (`claude -p`).
