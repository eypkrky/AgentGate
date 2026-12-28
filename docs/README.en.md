<p align="center">
  <img src="assets/agentgate.svg" width="100%" alt="AgentGate · AI Agent Firewall">
</p>

<p align="center">
  <a href="https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml"><img src="https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml/badge.svg?branch=main" alt="AgentGate verification"></a>
  <a href="../LICENSE"><img src="https://img.shields.io/badge/license-MIT-25754e" alt="MIT"></a>
  <a href="../pyproject.toml"><img src="https://img.shields.io/badge/Python-3.11%2B-326994" alt="Python 3.11+"></a>
</p>

<p align="center">
  <strong><a href="../README.md">Türkçe</a></strong> ·
  <a href="https://eypkrky.github.io/AgentGate/en.html">Website and demo</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="LOCAL_AGENTS.md">Windows clients</a> ·
  <a href="ACTIONS.md">REST and MCP</a> ·
  <a href="ARCHITECTURE.md">Architecture</a> ·
  <a href="VERIFICATION.md">Verification</a> ·
  <a href="TRACE_BENCHMARK.md">Trace benchmark (TR)</a>
</p>

**AgentGate checks AI agent tool calls before execution.** Grant an agent read access to one report, route edits to an independent reviewer and block access to unrelated files. The console shows both the policy decision and the outcome of requests handled by the gateway.

[![Windows console comparing Codex, Claude Code and Antigravity settings across two example projects](assets/local-agents.png)](LOCAL_AGENTS.md)

*The Windows console shows running applications, installation sources and per-project settings. This example uses temporary projects.*

## Quick start

Install Python 3.11 with the Windows `py` launcher. Initial setup requires internet access. You can try the console without model weights or an external account.

```powershell
git clone https://github.com/eypkrky/AgentGate.git
cd AgentGate
.\Kurulum.bat
.\AgentGate.bat
```

1. Create an administrator in the terminal. Use a password of at least 12 characters. The prompt hides your input.
2. Keep the terminal open and sign in at [127.0.0.1:8765](http://127.0.0.1:8765/). In the Turkish interface, open **Gözlem → Bu bilgisayar** to see detected applications.
3. Use **Proje seç** to choose a disposable project. Configure a trusted MCP server before installing a [client hook](LOCAL_AGENTS.md). Review the proposed file, confirm and enable the hook in the client. User-level settings can affect every project.
4. Choose the client under **Yeni kontrol çağrısı bekle**. Trigger a tool call from that client. Compare the incoming decision with the actual effect. This view waits up to 60 seconds and includes calls from any project for that client.

> [!IMPORTANT]
> Discovery alone cannot enforce policy. Coverage depends on routing requests through AgentGate or using a supported client that reports calls and honors the response. Other programs can act outside this boundary.

[Setup and local models](SETUP.md) · [Upgrade guide](UPGRADE.md) · [PostgreSQL, Docker and OIDC](OPERATIONS.md)

## How decisions work

AgentGate checks identity, grants, budgets and policies. For a file edit, a reviewer can compare the current text with the proposed change. The gateway rechecks permissions and the file version before execution.

| Decision | Effect |
| --- | --- |
| `ALLOW` | Execute the permitted request. |
| `MONITOR` | Execute and flag the request for review. |
| `APPROVAL` | Wait for an independent reviewer. |
| `BLOCK` | Stop before calling the target tool. |

| [Review a change](ACTIONS.md) | [Compare versions and roll back](ACTIONS.md) |
| --- | --- |
| [![File change review](assets/file-review.png)](assets/file-review.png) | [![Version history](assets/versions.png)](assets/versions.png) |

## Integrations

| Goal | Start here |
| --- | --- |
| Connect Codex, Claude Code or Antigravity | [Windows client hooks](LOCAL_AGENTS.md) |
| Bring your own agent | [Python SDK](../agentgate_sdk/), [REST and MCP](ACTIONS.md), [multi-grant MCP server](../examples/firewall_mcp.py) |
| Limit local access | [File tools, quarantine and restricted diagnostic commands](ACTIONS.md) |
| Configure policy | [Rules, sensitive data detection, injection signals, egress and budgets](FIREWALL.md) |
| Isolate a compatible process | [JavaScript on Windows](ISOLATION.md) and [external programs](EXTERNAL_AGENTS.md) |
| Try a sample integration | [Read assigned order status through CSV or WooCommerce](INTEGRATION.md) |

## Verification

Run `.\AgentGate-Kontrol.bat` for the automated suite or `.\Pilot-Kontrol.bat` for a 120-request drill against a temporary CSV source. The drill checks that 40 out-of-scope requests are blocked and that restoring a backup invalidates old sessions. See [verification notes](VERIFICATION.md) for platform requirements and limitations.

## Contributing

Read the [contributing guide](../CONTRIBUTING.md) and [report sensitive findings privately](../SECURITY.md). AgentGate is distributed under the [MIT license](../LICENSE).
