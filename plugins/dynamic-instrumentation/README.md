# Dynamic Instrumentation

Interactive, evidence-based debugging of **running** AWS services using AWS Application Signals Dynamic Instrumentation. Place breakpoints/probes on live code, capture argument/return/local snapshots, and root-cause latency or errors — without redeploying. The skill drives a correlation-based methodology: hypothesize, instrument, observe, correlate, decide.

## Skills

| Skill                     | Purpose                                                                                                                                                                                                                                                           |
| ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dynamic-instrumentation` | Collaborative, confirmation-gated debugging loop over the Application Signals DI tools: propose breakpoints with code snippets, wait for traffic, query snapshots, correlate captured values to the observed problem, and produce a root-cause correlation chain. |

## MCP Servers

| Server                          | Type  | Purpose                                                                                                        |
| ------------------------------- | ----- | -------------------------------------------------------------------------------------------------------------- |
| `cloudwatch-applicationsignals` | stdio | The 11 Dynamic Instrumentation tools (create/list/get/delete instrumentation, status checks, snapshot search). |

### MCP setup (required)

The DI tools depend on a **private Application Signals service model** (`api_version 2024-04-15`). It is **not** in the public release, so the bundled `.mcp.json` is a template — point it at a **local checkout** of the DI-enabled `cloudwatch-applicationsignals-mcp-server`:

1. Edit `.mcp.json` `args` → replace `/absolute/path/to/cloudwatch-applicationsignals-mcp-server` with your local source path.
2. Set env vars:
   - `AWS_REGION`, `AWS_PROFILE` — standard AWS credential resolution.
   - `MCP_DYNAMIC_INSTRUMENTATION_SNAPSHOT_LOG_GROUP` — the CloudWatch log group your snapshots are written to (defaults to `/telemend/telemetry`). Set this if your snapshots land elsewhere.
   - `DYNAMIC_INSTRUMENTATION_ENDPOINT_URL` _(optional)_ — forces an Application Signals API endpoint override. If unset, the boto3 clients use normal AWS endpoint resolution.

Without the DI-enabled build, the 11 DI tools will not be exposed and the skill cannot run.

## Installation

```bash
/plugin install dynamic-instrumentation@agent-plugins-for-aws
```

Or test locally:

```bash
claude --plugin-dir ./plugins/dynamic-instrumentation
```

## Examples

- "Why is `checkout` slow in production? Set a breakpoint on the internal pricing function and confirm with snapshot data."
- "Capture the arguments to `authorize()` in the FraudService and find which orderId has a duplicate paymentRef."
- "This request intermittently returns 403 — instrument the auth check and compare snapshots between passing and failing calls."
- "Debug this live service without redeploying — place a line-level breakpoint after the cache-key assignment and capture the local."
