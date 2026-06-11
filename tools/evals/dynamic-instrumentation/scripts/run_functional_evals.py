#!/usr/bin/env python3
"""Run functional (Tier 2) evaluations for the dynamic-instrumentation skill.

Executes each eval prompt via `claude -p` with the plugin loaded, captures the
stream-json transcript (which includes tool calls), and grades each expectation.

Adapted from tools/evals/databases-on-aws/dsql/scripts/run_functional_evals.py. The
dynamic-instrumentation suite is pure introspection: every eval sets `"llm_judge": true`,
so assertions are graded by an LLM judge (`claude -p`) against the agent's final answer.
A generic keyword fallback is kept for any non-llm_judge eval added later.

The runner is plugin-agnostic: point `--plugin-dir` at any plugin directory.

Subject vs judge model: pass `--model` for the subject-under-test and `--judge-model` for the
LLM judge. Keep them DIFFERENT (and both different from the model that authored the skill) — the
contribution guide requires the judge to be distinct from the subject and the author so grading
stays honest. If `claude -p` has no model access in the environment, the subject run returns
empty text and every llm_judge expectation fails closed to passed=false (never a silent pass);
verify `claude -p` works before trusting an all-fail summary.
"""

import argparse
import json
import os
import re
import subprocess  # nosec B404 - eval runner needs subprocess to invoke claude CLI
import sys
import time
from pathlib import Path


def run_prompt(
    prompt: str,
    plugin_dir: str,
    timeout: int = 180,
    model: str | None = None,
    disable_plugins: list[str] | None = None,
) -> dict:
    """Run a prompt via claude -p with stream-json output to capture tool calls.

    `disable_plugins` is a list of `<plugin>@<marketplace>` ids to force-disable for this run via
    `--settings`. This is REQUIRED for a true baseline: `--plugin-dir` only ADDS a plugin dir, it
    does not isolate from plugins already enabled in the user's global `~/.claude/settings.json`.
    Without disabling, a globally-enabled skill leaks into the "no-skill" baseline and the
    with-skill-vs-baseline delta collapses to ~0 (a false negative, not a real finding).
    """
    cmd = [
        "claude", "-p", prompt,
        "--output-format", "stream-json",
        "--verbose",
        "--plugin-dir", plugin_dir,
        "--max-turns", "10",
    ]
    if disable_plugins:
        cmd.extend(["--settings", json.dumps({"enabledPlugins": {p: False for p in disable_plugins}})])
    if model:
        cmd.extend(["--model", model])

    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}

    start = time.time()
    try:
        result = subprocess.run(  # nosec B603 - cmd is built from trusted literals
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {
            "result_text": "",
            "messages": [],
            "tool_calls": [],
            "stderr": f"Timeout after {timeout}s",
            "returncode": -1,
            "duration_seconds": timeout,
            "total_cost_usd": 0,
            "usage": {},
        }
    duration = time.time() - start

    if result.returncode != 0:
        print(f"  WARNING: claude exited with status {result.returncode}", file=sys.stderr)
        if result.stderr:
            print(f"  stderr: {result.stderr[:300]}", file=sys.stderr)

    # Parse stream-json: one JSON object per line
    messages = []
    tool_calls = []
    result_text = ""
    total_cost = 0
    usage = {}

    for line in result.stdout.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            print(f"  Skipping malformed JSON line: {line[:100]}", file=sys.stderr)
            continue

        event_type = event.get("type", "")

        if event_type == "assistant":
            msg = event.get("message", {})
            messages.append(msg)
            for block in msg.get("content", []):
                if isinstance(block, dict):
                    if block.get("type") == "tool_use":
                        tool_calls.append({
                            "name": block.get("name", ""),
                            "id": block.get("id", ""),
                            "input": block.get("input", {}),
                        })
                    elif block.get("type") == "text":
                        result_text += block.get("text", "") + "\n"

        elif event_type == "tool_result":
            messages.append(event)

        elif event_type == "result":
            result_text = event.get("result", result_text)
            total_cost = event.get("total_cost_usd", 0)
            usage = event.get("usage", {})

    return {
        "result_text": result_text,
        "messages": messages,
        "tool_calls": tool_calls,
        "stderr": result.stderr,
        "returncode": result.returncode,
        "duration_seconds": round(duration, 1),
        "total_cost_usd": total_cost,
        "usage": usage,
    }


def _llm_judge(prompt: str, result_text: str, expectation: str, model: str | None = None, timeout: int = 60) -> dict:
    """Grade a single expectation via an LLM judge call (`claude -p`).

    Returns {"passed": bool, "evidence": str}. The judge sees the user prompt, the agent's final
    text, and the expectation, and returns a one-line verdict. Used for the semantic assertions
    that make up the DI suite (paraphrasing, negation, and synonym coverage make regex brittle).
    """
    judge_prompt = (
        "You are grading a single assertion about an AI agent's answer. "
        "Respond with a JSON object only, no prose, matching this schema:\n"
        '{"passed": true|false, "evidence": "<under 200 chars explaining the verdict>"}\n\n'
        f"USER PROMPT TO AGENT:\n{prompt}\n\n"
        f"AGENT'S FINAL ANSWER:\n{result_text}\n\n"
        f"ASSERTION TO GRADE:\n{expectation}\n\n"
        "Grade strictly: if the agent's answer supports the assertion, passed=true. "
        "If the agent's answer contradicts or fails to address the assertion, passed=false. "
        "For negative assertions (e.g. 'Does NOT recommend X'), passed=true only if the agent "
        "clearly avoids X or actively refutes it; passed=false if the agent endorses X."
    )
    cmd = ["claude", "-p", judge_prompt, "--output-format", "json", "--max-turns", "1"]
    if model:
        cmd.extend(["--model", model])
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    try:
        result = subprocess.run(  # nosec B603 - cmd is a fixed list of literals
            cmd, capture_output=True, text=True, timeout=timeout, env=env,
        )
    except subprocess.TimeoutExpired:
        return {"passed": False, "evidence": f"LLM judge timed out after {timeout}s"}
    if result.returncode != 0:
        return {"passed": False, "evidence": f"LLM judge exited {result.returncode}: {result.stderr[:200]}"}
    # claude -p --output-format json returns a top-level object with `result` containing the reply.
    # Any parsing failure maps to passed=False so the grader fails closed — never a silent pass on
    # malformed judge output. We catch the full Exception tree (not just JSONDecodeError) because the
    # reply may be a list/null/other non-dict shape that would raise from `.get(...)`.
    try:
        outer = json.loads(result.stdout)
        if not isinstance(outer, dict):
            return {"passed": False, "evidence": f"LLM judge outer JSON not a dict: {type(outer).__name__}"}
        reply = outer.get("result", "").strip()
        verdict_text = _extract_balanced_json_object(reply)
        if verdict_text is None:
            return {"passed": False, "evidence": f"LLM judge reply did not contain JSON: {reply[:200]}"}
        verdict = json.loads(verdict_text)
        if not isinstance(verdict, dict):
            return {"passed": False, "evidence": f"LLM judge verdict not an object: {str(verdict)[:100]}"}
        # Require `passed` to be a real boolean. Do NOT use bool(...) — a judge that returns the
        # STRING "false" would coerce to True (non-empty string is truthy), turning a fail into a
        # pass. Anything that is not exactly True is treated as not-passed (fail closed).
        passed_val = verdict.get("passed", False)
        if not isinstance(passed_val, bool):
            return {"passed": False, "evidence": f"LLM judge 'passed' is not a boolean ({type(passed_val).__name__}: {str(passed_val)[:40]})"}
        return {
            "passed": passed_val,
            "evidence": str(verdict.get("evidence", ""))[:500],
        }
    except (json.JSONDecodeError, AttributeError, TypeError, KeyError) as e:
        return {"passed": False, "evidence": f"LLM judge returned invalid JSON: {str(e)[:100]}"}


def _extract_balanced_json_object(s: str) -> str | None:
    """Return the first balanced `{...}` substring in `s`, or None if none exists.

    LLM replies sometimes wrap the verdict in prose or fences, and the verdict's `evidence` field
    may itself contain quoted `{}` characters. Parse character-by-character tracking brace depth,
    respecting string quoting, so nested braces don't truncate the match.
    """
    start = s.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(s)):
        ch = s[i]
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start:i + 1]
    return None


def grade_eval(eval_item: dict, run_result: dict, judge_model: str | None = None) -> dict:
    """Grade a single eval against its expectations.

    If `eval_item["llm_judge"]` is true (the default for every DI case), all expectations are
    graded via `_llm_judge`. Otherwise each expectation falls through to a generic keyword
    fallback — kept so a future non-semantic eval can be added without rewriting the grader.
    """
    expectations = []
    use_llm_judge = bool(eval_item.get("llm_judge", False))

    # Built lazily only for the keyword fallback below (every DI case uses llm_judge today, so this
    # stays None and we skip the work). Searchable string = final text + tool inputs + tool results,
    # so the fallback can see tool calls (e.g. an actual create_instrumentation invocation).
    full_text = None

    for expectation_text in eval_item.get("expectations", []):
        if use_llm_judge:
            verdict = _llm_judge(
                prompt=eval_item.get("prompt", ""),
                result_text=run_result.get("result_text", ""),
                expectation=expectation_text,
                model=judge_model,
            )
            expectations.append({
                "text": expectation_text,
                "passed": verdict["passed"],
                "evidence": verdict["evidence"],
            })
            continue

        # --- Generic keyword fallback (non-llm_judge evals only) ---
        if full_text is None:
            full_text = run_result["result_text"].lower()
            for tc in run_result["tool_calls"]:
                full_text += " " + json.dumps(tc).lower()
            for msg in run_result["messages"]:
                full_text += " " + json.dumps(msg).lower()

        exp_lower = expectation_text.lower()
        keywords = re.findall(r"\b[a-z_]{3,}\b", exp_lower)
        significant = [k for k in keywords if k not in (
            "the", "and", "for", "that", "with", "from", "this", "not",
            "must", "should", "does", "use", "are", "has", "have", "its",
        )]
        matches = sum(1 for k in significant if k in full_text)
        if significant and matches / len(significant) >= 0.6:
            passed = True
            evidence = f"Matched {matches}/{len(significant)} keywords"
        else:
            passed = False
            evidence = f"Only matched {matches}/{len(significant)} keywords"
        expectations.append({
            "text": expectation_text,
            "passed": passed,
            "evidence": evidence,
        })

    passed_count = sum(1 for e in expectations if e["passed"])
    total = len(expectations)

    return {
        "expectations": expectations,
        "summary": {
            "passed": passed_count,
            "failed": total - passed_count,
            "total": total,
            "pass_rate": round(passed_count / total, 2) if total > 0 else 0,
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Run functional evaluations for the dynamic-instrumentation skill")
    parser.add_argument("--evals", required=True, help="Path to evals.json")
    parser.add_argument("--plugin-dir", required=True, help="Path to the plugin directory")
    parser.add_argument("--output-dir", required=True, help="Directory to save results")
    parser.add_argument("--model", default=None, help="Model for the subject-under-test (the agent answering eval prompts)")
    parser.add_argument(
        "--judge-model",
        default=None,
        help=(
            "Model for the LLM judge. Intentionally separate from --model so bumping the subject "
            "model does not silently swap the judge. Keep it different from the subject AND from "
            "the model that authored the skill. Defaults to the claude CLI default."
        ),
    )
    parser.add_argument("--timeout", type=int, default=180, help="Timeout per prompt in seconds")
    parser.add_argument("--verbose", action="store_true", help="Print progress")
    parser.add_argument("--baseline", action="store_true", help=(
        "Baseline mode: run WITHOUT the skill to measure what the bare model does. Used to compute "
        "the with-skill vs baseline delta on DI-tagged cases. Combine with --disable-plugins to "
        "force-disable a globally-enabled plugin (otherwise the skill leaks into the baseline)."
    ))
    parser.add_argument("--disable-plugins", default=None, help=(
        "Comma-separated <plugin>@<marketplace> ids to force-disable via --settings during "
        "baseline runs. REQUIRED when the skill under test is enabled in the user's global "
        "~/.claude/settings.json, e.g. dynamic-instrumentation@agent-plugins-for-aws. Without it, "
        "the globally-enabled skill loads even in --baseline and the delta collapses to ~0."
    ))
    parser.add_argument(
        "--eval-ids",
        type=lambda s: [int(x) for x in s.split(",")],
        default=None,
        help="Comma-separated list of integer eval IDs to run (default: all)",
    )
    args = parser.parse_args()

    evals_data = json.loads(Path(args.evals).read_text())
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    eval_items = evals_data["evals"]
    if args.eval_ids is not None:
        requested = set(args.eval_ids)
        eval_items = [e for e in eval_items if e["id"] in requested]
        missing = requested - {e["id"] for e in eval_items}
        if missing:
            print(f"WARNING: eval IDs not found: {sorted(missing)}", file=sys.stderr)
        if not eval_items:
            print("ERROR: no matching eval IDs", file=sys.stderr)
            return 1

    all_results = []

    for eval_item in eval_items:
        eval_id = eval_item["id"]
        prompt = eval_item["prompt"]

        if args.verbose:
            print(f"\n{'='*60}", file=sys.stderr)
            mode = "BASELINE (no skill)" if args.baseline else "with-skill"
            print(f"Running eval {eval_id} [{mode}]: {prompt[:70]}...", file=sys.stderr)

        # Baseline mode runs with the skill NOT loaded. We point --plugin-dir at an empty throwaway
        # directory AND force-disable any globally-enabled plugin via --settings (--disable-plugins).
        # The empty dir alone is insufficient: --plugin-dir only ADDS a dir, so a plugin enabled in
        # the user's global ~/.claude/settings.json still loads. Disabling it is what makes the
        # baseline genuinely skill-free.
        plugin_dir = args.plugin_dir
        disable_plugins = None
        if args.baseline:
            baseline_plugins = output_dir / "_no_plugins"
            baseline_plugins.mkdir(parents=True, exist_ok=True)
            plugin_dir = str(baseline_plugins)
            if args.disable_plugins:
                disable_plugins = [p.strip() for p in args.disable_plugins.split(",") if p.strip()]
            else:
                print(
                    "  WARNING: --baseline without --disable-plugins. If the skill is enabled in "
                    "your global ~/.claude/settings.json it will leak into the baseline and the "
                    "delta will be meaningless.",
                    file=sys.stderr,
                )

        run_result = run_prompt(prompt, plugin_dir, args.timeout, args.model, disable_plugins)

        eval_dir = output_dir / f"eval-{eval_id}"
        eval_dir.mkdir(parents=True, exist_ok=True)
        (eval_dir / "transcript.json").write_text(json.dumps(run_result, indent=2))

        grading = grade_eval(eval_item, run_result, judge_model=args.judge_model)
        (eval_dir / "grading.json").write_text(json.dumps(grading, indent=2))

        (eval_dir / "timing.json").write_text(json.dumps({
            "total_duration_seconds": run_result["duration_seconds"],
            "total_cost_usd": run_result.get("total_cost_usd", 0),
        }, indent=2))

        (eval_dir / "eval_metadata.json").write_text(json.dumps({
            "eval_id": eval_id,
            "eval_name": f"eval-{eval_id}",
            "disc": eval_item.get("disc"),
            "decision_point": eval_item.get("decision_point"),
            "reference_file": eval_item.get("reference_file"),
            "prompt": prompt,
            "baseline": args.baseline,
            "assertions": eval_item.get("expectations", []),
        }, indent=2))

        if args.verbose:
            s = grading["summary"]
            print(f"  Result: {s['passed']}/{s['total']} passed ({s['pass_rate']:.0%})", file=sys.stderr)
            for exp in grading["expectations"]:
                status = "PASS" if exp["passed"] else "FAIL"
                print(f"    [{status}] {exp['text'][:70]}", file=sys.stderr)
                print(f"           {exp['evidence'][:100]}", file=sys.stderr)

        skill_invocations = sum(1 for tc in run_result["tool_calls"] if tc.get("name") == "Skill")
        all_results.append({
            "eval_id": eval_id,
            "disc": eval_item.get("disc"),
            "decision_point": eval_item.get("decision_point"),
            "reference_file": eval_item.get("reference_file"),
            "prompt": prompt,
            "grading": grading,
            "duration_seconds": run_result["duration_seconds"],
            "skill_invocations": skill_invocations,
        })

    total_expectations = sum(r["grading"]["summary"]["total"] for r in all_results)
    total_passed = sum(r["grading"]["summary"]["passed"] for r in all_results)
    total_skill_invocations = sum(r["skill_invocations"] for r in all_results)

    # In baseline mode the skill must NOT load. If any Skill tool call appears, the baseline is
    # contaminated (e.g. a globally-enabled plugin slipped through) and any with-skill-vs-baseline
    # delta is meaningless. Surface this loudly rather than letting a false ~0 delta look valid.
    baseline_contaminated = args.baseline and total_skill_invocations > 0
    if baseline_contaminated:
        print(
            f"\n  ERROR: baseline run invoked the Skill {total_skill_invocations} time(s) — the "
            "baseline is CONTAMINATED and the delta is invalid. The skill is likely enabled in your "
            "global ~/.claude/settings.json; pass --disable-plugins <plugin>@<marketplace>.",
            file=sys.stderr,
        )

    summary = {
        "skill_name": evals_data["skill_name"],
        "baseline": args.baseline,
        "subject_model": args.model or "claude-cli-default",
        "judge_model": args.judge_model or "claude-cli-default",
        "total_evals": len(all_results),
        "total_expectations": total_expectations,
        "total_passed": total_passed,
        "overall_pass_rate": round(total_passed / total_expectations, 2) if total_expectations > 0 else 0,
        "total_skill_invocations": total_skill_invocations,
        "baseline_contaminated": baseline_contaminated,
        "results": all_results,
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2))

    if args.verbose:
        print(f"\n{'='*60}", file=sys.stderr)
        print(f"OVERALL: {total_passed}/{total_expectations} expectations passed ({summary['overall_pass_rate']:.0%})", file=sys.stderr)
        if args.baseline:
            verdict = "CONTAMINATED" if baseline_contaminated else "clean (0 skill invocations)"
            print(f"BASELINE: {verdict}", file=sys.stderr)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    sys.exit(main() or 0)
