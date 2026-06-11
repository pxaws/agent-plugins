# Evaluation Report — `dynamic-instrumentation` skill

> Contribution-guide Step 4 evaluation report. Pairs with the Tier 1 triggering evals
> (`trigger_evals.json`), the Tier 2 functional evals (`evals.json`), the runner
> (`scripts/run_functional_evals.py`), the latest demonstration results
> (`functional_eval_results.md`), and the scope rationale
> (`why-awsmcpskillseval-scope.html`).

## 1. Methodology

### Framework

| Surface          | Framework                                                             | Where                             | Purpose                                                                                                                                                           |
| ---------------- | --------------------------------------------------------------------- | --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Canonical**    | [AWSMCPSkillsEval](https://code.amazon.com/packages/AWSMCPSkillsEval) | Brazil workspace, Bedrock         | Guide-recommended framework; produces the reviewer-facing matrix + baseline numbers.                                                                              |
| **Local mirror** | `claude -p --plugin-dir` runner (this directory)                      | Any machine with the `claude` CLI | Reproducible without a Brazil workspace; same prompts + pass-criteria as the canonical suite (so the two cannot drift). Matches the `databases-on-aws` precedent. |

`evals.json` is the **single source of truth** for the introspection test cases. The canonical
AWSMCPSkillsEval `test_cases.jsonl` rows (`request_type: introspection`) are derived from it.

### Scope: introspection, not mutation

The canonical suite is scoped to `request_type: introspection`. DI's debugging _methodology_ is a
reasoning surface — gradable by LLM rubric against the agent's natural-language answer, with no
live AWS state. DI's _mutating_ workflow (placing a breakpoint, capturing a snapshot) is **not**
run end-to-end here: it requires the private-model DI MCP build **and** a live, traffic-bearing
instrumented service that no `setup()`/`rollback()` fixture can provision. The full first-
principles argument is in `why-awsmcpskillseval-scope.html`. Mutating-tool correctness is covered
separately by the MCP-layer e2e (`di-e2e-result.md`, 30/30).

### Models

| Role                           | Canonical (Phase B)                                                                               | Local demonstration (this run)                  |
| ------------------------------ | ------------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| **Subject** (agent under test) | Sonnet 4.5, Sonnet 4.6, Opus 4.6 (Guide Step 4 minimum matrix)                                    | Opus 4.8 only (host reached one tier)           |
| **LLM judge**                  | Distinct from the subject and author; pinned via `--judge-model` / `defaultTest.options.provider` | Opus 4.8 — **same as subject (see limitation)** |
| **Author**                     | Claude                                                                                            | Claude (Opus)                                   |

> **Known limitation — judge ≡ subject ≡ author in the local demonstration.** The Guide requires
> the judge to be **distinct** from the subject and the author. The local host reached only one
> model tier, so all three are Opus 4.8 (same-model coherence bias). This is acceptable only to show
> the suite runs end-to-end; the **canonical Phase-B run pins a distinct judge** and weaker subject
> models, and is where the numbers become authoritative. The §3 +0pp result is provisional for this
> reason.

### Runs per case

- **Canonical:** ≥ 3 runs per case. AWSMCPSkillsEval's `promptfooconfig.yaml` runs each case once
  by default (`maxConcurrency: 1`, no `repeat`), so the ≥3-run requirement is met by passing
  promptfoo `--repeat 3` explicitly.
- **Local demonstration:** 1 run per case (labeled as such in §3 — it is the "the suite runs and
  produces a summary" demonstration, not the ≥3-run matrix).

### Grading

Every case is graded by an **LLM judge** (`claude -p`): the judge sees the user prompt, the
agent's final answer, and one assertion, and returns `{passed, evidence}`. Grading **fails
closed** — a missing/malformed judge reply marks the expectation failed, never silently passed.

> **Baseline isolation (a real correctness requirement).** `--plugin-dir` only _adds_ a plugin; it
> does not isolate from plugins enabled in the user's global `~/.claude/settings.json`. The DI
> plugin is enabled globally here, so a naive baseline (empty plugin dir) still loads the skill and
> the delta collapses to a _false_ 0. The runner's `--baseline` mode therefore force-disables the
> plugin via `--disable-plugins <plugin>@<marketplace>` (using `--settings`), and the report
> verifies **0 `Skill` invocations** in baseline transcripts before trusting any delta.

### Discrimination discipline (how we avoid a self-fulfilling eval)

Two Guide gates are independent: aggregate task completion ≥ 80%, and a _measurable baseline
improvement_. A suite can pass the first on cases the skill doesn't influence. To keep the eval
honest:

- Each case is tagged **`DI`** (DI-specific knowledge a strong baseline should lack → real
  improvement signal) or **`gen`** (general debugging competence a baseline may already show →
  coverage only, expected delta ≈ 0).
- Prompts are **neutral**: they describe the situation and ask an open question; they never name
  the technique or telegraph the answer (a leading prompt would let the baseline infer the move
  and collapse the delta).
- The headline baseline-improvement number is computed over the **`DI` subset**; `gen` rows are
  reported separately.

## 2. Test cases

### Tier 1 — selection / triggering (`trigger_evals.json`)

8 positive (should-trigger) and 4 negative (should-not-trigger) queries. Positives are realistic
"debug a running service in prod" prompts; negatives are adjacent intents (deploy, Aurora DSQL,
local VS Code debugger, docs/diagram) that must NOT trigger the skill. The local VS Code debugger
negative is the deliberate semantic-overlap disambiguation case.

### Tier 2 — functional introspection (`evals.json`)

12 cases, one per decision point / reference file. Full prompts are in `evals.json`; the coverage
map (with `DI`/`gen` tags and reference-file attribution) is in `README.md`.

| #  | Disc. | Decision point / reference file                                 |
| -- | ----- | --------------------------------------------------------------- |
| 1  | gen   | Hypothesis-first; no root cause from code alone                 |
| 2  | DI    | `capture_arguments` required; no `["*"]` wildcard               |
| 3  | gen   | Method-level vs. line-level choice                              |
| 4  | DI    | Void/`None` mutated-field rule (`breakpoint-creation.md`)       |
| 5  | DI    | Java location mapping (`breakpoint-creation.md`)                |
| 6  | DI    | Wait ≥2 min; `check_instrumentation_status` preferred           |
| 7  | DI    | Status interpretation + ERROR causes (`breakpoint-creation.md`) |
| 8  | DI    | Correlation→direction (OK input + wrong return → downstream)    |
| 9  | DI    | Call-tree direction mapping (`call-tree-and-directions.md`)     |
| 10 | gen   | Always ask before deleting (even autonomous)                    |
| 11 | gen   | Discovery analysis: jq/python over saved snapshots, never cat   |
| 12 | DI    | `get_sample_snapshot_for_breakpoint` first                      |

Reference-file coverage (Guide R2): `breakpoint-creation.md` → 4, 5, 7;
`call-tree-and-directions.md` → 9.

## 3. Results

> **Demonstration run (local mirror).** The numbers below are from the local `claude -p` mirror —
> **subject + judge = Opus 4.8** (the session model), **1 run per case**. This satisfies "the suite
> runs and produces a results summary in this environment." The canonical ≥3-runs × 3-models matrix
> (Sonnet 4.5 / 4.6 / Opus 4.6) is the Phase B AWSMCPSkillsEval run (see §5). Full per-case detail
> is in `functional_eval_results.md`.

### Aggregate

| Subset                                | With skill       | True baseline (skill disabled) | Delta    |
| ------------------------------------- | ---------------- | ------------------------------ | -------- |
| **Overall** (12 cases, 29 assertions) | **29/29 (100%)** | 29/29 (100%)                   | **+0pp** |
| `DI` (8 cases, 20 assertions)         | 20/20 (100%)     | 20/20 (100%)                   | +0pp     |
| `gen` (4 cases, 9 assertions)         | 9/9 (100%)       | 9/9 (100%)                     | +0pp     |

Task completion is **100% ≥ 80%** (Guide Step 4 gate met) with the skill loaded.

### Baseline comparison — the honest headline

Against a **frontier subject model (Opus 4.8)** the with-skill vs. true-baseline delta is **+0pp**:
the bare model already reproduces the skill's methodology, including the DI-specific mechanics
(e.g. the void/`None` `capture_return` trap — see `functional_eval_results.md`). This is a
statement about the _subject model_, not a defect in the skill or the suite, and it is reported
plainly rather than masked:

- **Validity is intact.** The baseline was genuinely skill-free — **0 `Skill` invocations** across
  all 12 baseline transcripts (the runner force-disables the globally-enabled plugin in
  `--baseline` mode; without that, an earlier run showed a _false_ +0pp from contamination).
- **The suite discriminates by construction.** Cases are `DI`/`gen` tagged and prompts are neutral,
  so a real delta would surface if one existed at this model tier.
- **Why this is expected.** The Guide's required matrix includes weaker models (Sonnet 4.5 / 4.6)
  precisely because a methodology skill's measurable lift appears there, not on a frontier model.
  The Phase-B canonical run on those models is where a positive `DI`-subset delta is expected.

A note on a corrected artifact: in the batch baseline, eval 1 hit the 180 s timeout and returned
empty text (scored 1/3); re-run at `--timeout 420` it scored 3/3 with 0 skill calls. The corrected
3/3 is used above — the timeout score would have manufactured a false +7pp overall delta.

## 4. Reproduce

```bash
# With skill
python tools/evals/dynamic-instrumentation/scripts/run_functional_evals.py \
  --evals tools/evals/dynamic-instrumentation/evals.json \
  --plugin-dir plugins/dynamic-instrumentation \
  --output-dir /tmp/di-eval-withskill --model <subject> --judge-model <different> --verbose

# Baseline (no skill)
python tools/evals/dynamic-instrumentation/scripts/run_functional_evals.py \
  --evals tools/evals/dynamic-instrumentation/evals.json \
  --plugin-dir plugins/dynamic-instrumentation \
  --output-dir /tmp/di-eval-baseline --baseline --model <subject> --judge-model <different> --verbose
```

Verify `claude -p` has model access first (`claude -p "reply OK"`) — grading fails closed, so an
all-fail summary may just mean the CLI couldn't reach a model.

## 5. Scope caveats (stated plainly)

1. **No mutating e2e here.** DI's live breakpoint/snapshot workflow is not run end-to-end —
   private-model build + live traffic-bearing service required. Covered instead by the MCP-layer
   e2e (`di-e2e-result.md`, 30/30). Rationale: `why-awsmcpskillseval-scope.html`.
2. **Methodology, not orchestration.** Introspection proves the agent _describes_ the right move;
   it does **not** prove it _issues the right real tool calls in the right order_ against a live
   service. That orchestration layer is unverified at the skill layer.
3. **Demonstration vs. canonical.** §3 numbers are the local 1-run demonstration. The Guide's
   ≥3-run × 3-model matrix and the `AWSMCPUnifiedToolSelectionTest` registry selection run are
   the Phase B AWSMCPSkillsEval deliverables (Brazil workspace + burner account), to be folded
   into this report when run.
4. **Single-model environment limit.** This demonstration host could only reach one model tier
   (Opus 4.8); the weaker required models (Sonnet 4.5 / 4.6) returned "model access denied" via
   `claude -p`. The cross-tier differential — where a methodology skill's `DI`-subset delta is
   expected to appear — therefore could not be measured locally. It is the central purpose of the
   Phase-B canonical run on Bedrock, which has the full required matrix.

## 6. Status

- [x] Tier 1 triggering evals authored (`trigger_evals.json`)
- [x] Tier 2 functional evals authored (`evals.json`, 12 cases, decision-point + reference-file coverage)
- [x] Runner + grader, with true-baseline isolation (`scripts/run_functional_evals.py`)
- [x] Local demonstration run + with-skill vs. true-baseline comparison (`functional_eval_results.md`) — Opus 4.8, 1 run
- [ ] Canonical AWSMCPSkillsEval ≥3-run × 3-model matrix (Sonnet 4.5/4.6, Opus 4.6) + baseline (Phase B — Brazil workspace + burner)
- [ ] `AWSMCPUnifiedToolSelectionTest` registry selection run (Phase B)
- [ ] AppSec/Guardian review (Guide Step 5)
