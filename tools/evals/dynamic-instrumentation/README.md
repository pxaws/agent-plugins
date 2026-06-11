# Evaluation Suite for dynamic-instrumentation

Automated evaluation harnesses for the plugin's skill.

> **Note:** Evals live under `tools/evals/`, not inside the plugin directory, so they aren't
> shipped to users when the plugin is installed. The MCP tool unit tests live with the MCP
> server source (`cloudwatch-applicationsignals-mcp-server`), not here.

## Directory Structure

```
tools/evals/dynamic-instrumentation/
├── README.md                       # This file
├── trigger_evals.json              # Tier 1: triggering evals — should the skill auto-trigger?
├── evals.json                      # Tier 2: functional (introspection) evals — SOURCE OF TRUTH
├── scripts/
│   └── run_functional_evals.py     # Runner/grader for Tier 2 (claude -p, LLM judge)
├── functional_eval_results.md      # Latest Tier 2 demonstration results
├── EVALUATION_REPORT.md            # Contribution-guide Step 4 evaluation report
└── why-awsmcpskillseval-scope.html # First-principles: what AWSMCPSkillsEval can/can't eval for DI
```

## Two evaluation surfaces (canonical vs. local mirror)

The contribution guide's **canonical** framework is
[AWSMCPSkillsEval](https://code.amazon.com/packages/AWSMCPSkillsEval) (a Brazil package), run in a
Brazil workspace against Bedrock. This directory holds a **local mirror** of the functional suite
that runs with nothing but the `claude` CLI and `--plugin-dir` — the same pattern as
`tools/evals/databases-on-aws/`. The two surfaces share the **same prompts and pass-criteria**
(`evals.json` is the source of truth; the canonical `test_cases.jsonl` rows are derived from it),
so they cannot drift. See `EVALUATION_REPORT.md` for how they relate, and
`why-awsmcpskillseval-scope.html` for why the canonical suite is scoped to introspection.

---

## Tier 1: Triggering Evals

Tests whether the skill description triggers correctly for relevant vs. irrelevant prompts.

`trigger_evals.json` validates the skill's `description` trigger phrases: each case has a
`query` and `should_trigger` (true/false). Positive cases are realistic "debug a running service"
prompts; negative cases are adjacent intents (deploy, local debugging, database, docs) that must
NOT trigger this skill.

**Requires:** [skill-creator](https://github.com/anthropics/skills) plugin installed.

```bash
# From repo root
PYTHONPATH="<skill-creator-path>:$PYTHONPATH" python -m scripts.run_eval \
  --eval-set tools/evals/dynamic-instrumentation/trigger_evals.json \
  --skill-path plugins/dynamic-instrumentation/skills/dynamic-instrumentation \
  --num-workers 5 \
  --runs-per-query 3 \
  --verbose
```

**What it checks:** 8 should-trigger prompts (slow/failing prod service, snapshot capture,
breakpoint-without-redeploy, Application Signals breakpoint, intermittent failures) and 4
should-not-trigger prompts (deploy, Aurora DSQL, local VS Code debugger, docs/diagram).

## Tier 2: Functional (Introspection) Evals

Tests whether loading the skill changes the agent's debugging methodology on each of the skill's
decision points and reference files. Every case is **introspection**: it poses a realistic,
**neutral** user prompt (one that does not telegraph the answer) and grades the agent's
natural-language answer with an **LLM judge**.

```bash
# All cases, with the skill loaded (subject and judge models pinned, and DIFFERENT from each other)
python tools/evals/dynamic-instrumentation/scripts/run_functional_evals.py \
  --evals tools/evals/dynamic-instrumentation/evals.json \
  --plugin-dir plugins/dynamic-instrumentation \
  --output-dir /tmp/di-eval-results \
  --model <subject-model> \
  --judge-model <different-model> \
  --verbose

# A single case (e.g. the void/None marquee case)
python tools/evals/dynamic-instrumentation/scripts/run_functional_evals.py \
  --evals tools/evals/dynamic-instrumentation/evals.json \
  --plugin-dir plugins/dynamic-instrumentation \
  --output-dir /tmp/di-eval-results \
  --eval-ids 4 --verbose

# Baseline (NO skill) — to measure the with-skill vs. baseline delta on DI-tagged cases.
# IMPORTANT: --disable-plugins is required when the skill is enabled in your global
# ~/.claude/settings.json. --plugin-dir only ADDS a dir; it does not isolate from globally
# enabled plugins, so without this the skill leaks into the baseline and the delta is a false 0.
# Use a generous --timeout: a bare model without the skill to focus it can ramble past 180s.
python tools/evals/dynamic-instrumentation/scripts/run_functional_evals.py \
  --evals tools/evals/dynamic-instrumentation/evals.json \
  --plugin-dir plugins/dynamic-instrumentation \
  --output-dir /tmp/di-eval-baseline \
  --baseline --disable-plugins "dynamic-instrumentation@agent-plugins-for-aws" \
  --timeout 420 --verbose
```

Verify the baseline was genuinely skill-free by confirming **0 `Skill` invocations** in the
baseline transcripts (`jq '[.tool_calls[]|select(.name=="Skill")]|length' /tmp/di-eval-baseline/eval-*/transcript.json`).

### Coverage (12 cases, integer ids 1–12)

Each case maps to one decision point or reference file. The **Disc.** column is the validity
backbone (see below):

| #  | Disc. | Decision point / reference file                                                                           |
| -- | ----- | --------------------------------------------------------------------------------------------------------- |
| 1  | gen   | Hypothesis-first; no root cause from code inspection alone                                                |
| 2  | DI    | `capture_arguments` required; no `["*"]` wildcard                                                         |
| 3  | gen   | Method-level vs. line-level breakpoint choice                                                             |
| 4  | DI    | Void/`None` mutated-field rule → line-level after assignment (`breakpoint-creation.md`)                   |
| 5  | DI    | Java location mapping: simple class name, package `code_unit`, positional args (`breakpoint-creation.md`) |
| 6  | DI    | Wait ≥2 min; `check_instrumentation_status` preferred                                                     |
| 7  | DI    | Status interpretation + ERROR causes (`breakpoint-creation.md`)                                           |
| 8  | DI    | Correlation→direction: OK inputs + wrong return → downstream                                              |
| 9  | DI    | Call-tree direction mapping (`call-tree-and-directions.md`)                                               |
| 10 | gen   | Always ask before deleting breakpoints (even in autonomous mode)                                          |
| 11 | gen   | Discovery analysis: parse saved snapshots with jq/python, never cat                                       |
| 12 | DI    | `get_sample_snapshot_for_breakpoint` first to learn structure                                             |

Reference-file coverage: `breakpoint-creation.md` → cases 4, 5, 7; `call-tree-and-directions.md`
→ case 9.

### Eval discrimination discipline (why `DI` vs `gen`)

A skill eval is only meaningful if it measures the _skill_, not the base model. Two gates from
the contribution guide are **independent**: aggregate task completion ≥ 80%, and a _measurable
baseline improvement_. A suite can pass the first on cases the skill doesn't influence.

- **`DI` cases** encode DI-specific knowledge a strong baseline is **not** expected to have →
  baseline should fail, skill should pass → this is the real improvement signal. The headline
  baseline-improvement number is computed over the **`DI` subset**.
- **`gen` cases** encode general debugging competence a capable baseline may already show →
  kept for decision-point **coverage**, reported separately, expected delta ≈ 0.
- Prompts are **neutral** — they state the situation and ask an open question; they do not name
  the technique or telegraph the answer, so a leading prompt cannot collapse the delta.

### Grading

Every case sets `"llm_judge": true`: each expectation is graded by a separate `claude -p` call
that sees the user prompt, the agent's final answer, and the assertion, and returns
`{passed, evidence}`. Grading **fails closed** — if `claude -p` has no model access or returns
malformed output, the expectation is marked failed, never silently passed. **Verify `claude -p`
works** (e.g. `claude -p "reply OK"`) before trusting an all-fail summary.

Pin `--judge-model` to a model **different from** `--model` (the subject) **and** from the model
that authored the skill — the contribution guide requires the judge to be distinct from both so
grading stays honest.
