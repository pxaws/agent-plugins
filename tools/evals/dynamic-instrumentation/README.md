# Evaluation Suite for dynamic-instrumentation

Automated evaluation harnesses for the plugin's skill.

> **Note:** Evals live under `tools/evals/`, not inside the plugin directory, so they aren't
> shipped to users when the plugin is installed. The MCP tool unit tests live with the MCP
> server source (`cloudwatch-applicationsignals-mcp-server`), not here.

## Directory Structure

```
tools/evals/dynamic-instrumentation/
├── README.md            # This file
└── trigger_evals.json   # Tier 1: triggering evals — should the skill auto-trigger on a prompt?
```

`trigger_evals.json` validates the skill's `description` trigger phrases: each case has a
`query` and `should_trigger` (true/false). Positive cases are realistic
"debug a running service" prompts; negative cases are adjacent intents (deploy, local
debugging, database, docs) that must NOT trigger this skill.
