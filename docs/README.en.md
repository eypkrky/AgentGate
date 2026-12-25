<p align="center">
  <img src="assets/agentgate.svg" width="100%" alt="AgentGate · AI agent firewall">
</p>

<p align="center">
  <a href="../README.md">Türkçe</a> &nbsp; · &nbsp;
  <a href="#quick-start">Quick&nbsp;start</a> &nbsp; · &nbsp;
  <a href="FIREWALL.md">Firewall</a> &nbsp; · &nbsp;
  <a href="../app/product/gateway.py">Gateway</a> &nbsp; · &nbsp;
  <a href="../examples/firewall_mcp.py">MCP Firewall</a>
</p>

**AgentGate** is a multi-layer **AI Agent Firewall** that inspects connected agent tool requests before execution. It enforces identity, scoped grants, quotas, declarative glob-based firewall rules, ingress/egress DLP (secret & PII scanning), SSRF / outbound URL checks, prompt-injection detection with session taint tracking, and four-eyes human approval. Tools executed outside the gateway bypass these controls.

<table>
  <tr>
    <th width="50%"><a href="FIREWALL.md">Firewall rules & DLP simulator</a></th>
    <th width="50%"><a href="TOUR.md">Overview & decisions</a></th>
  </tr>
  <tr>
    <td width="50%"><a href="assets/firewall.png"><img width="100%" alt="Custom firewall rules and live DLP/injection simulator" src="assets/firewall.png"></a></td>
    <td width="50%"><a href="assets/home.png"><img width="100%" alt="Dashboard with 120 requests summary, tools, and recent activity" src="assets/home.png"></a></td>
  </tr>
  <tr>
    <th width="50%"><a href="ACTIONS.md">4-Eyes file change review</a></th>
    <th width="50%"><a href="ACTIONS.md">Version history & rollback</a></th>
  </tr>
  <tr>
    <td width="50%"><a href="assets/file-review.png"><img width="100%" alt="Review dialog comparing current and proposed text" src="assets/file-review.png"></a></td>
    <td width="50%"><a href="assets/versions.png"><img width="100%" alt="File version comparison and rollback screen" src="assets/versions.png"></a></td>
  </tr>
  <tr>
    <th width="100%" colspan="2"><a href="FIREWALL.md">ML & Anomaly console & threshold calibration</a></th>
  </tr>
  <tr>
    <td width="100%" colspan="2"><a href="assets/ml.png"><img width="100%" alt="ML & Anomaly evaluation and calibration screen" src="assets/ml.png"></a></td>
  </tr>
</table>

## Firewall layers

- **Declarative Policy Engine & Rule Bundles** (`app/product/firewall.py`): glob rules (`ALLOW` / `MONITOR` / `APPROVAL` / `BLOCK`) that can only escalate mandatory controls. Sensitive paths (`.env`, `*.pem`, `*.key`, `*id_rsa*`, `*credentials*`, `*secret*`, `.git/*`, `*.db`) are blocked by built-in guardrails. Portable JSON export/import (`GET /v1/firewall/export`, atomic `POST /v1/firewall/import`).
- **DLP Secret & PII Scanner** (`app/product/inspector.py`): detects and blocks/redacts AWS, OpenAI, Anthropic, GitHub, Slack, Google, Stripe, JWT, PEM private keys, Luhn-valid credit cards, TCKN, and TR IBANs without ever logging raw values.
- **Prompt Injection & Session Taint** (`app/product/inspector.py`): marks sessions reading untrusted data as `UNTRUSTED` (escalating writes/exec/egress to `APPROVAL`) and injection-flagged reads as `INJECTION_SUSPECT` (blocking risky actions until cleared by an administrator).
- **SSRF & Outbound URL Guard** (`app/product/inspector.py`): blocks non-HTTPS schemes, URL credentials, loopback/private/cloud-metadata IPs (`127.0.0.1`, `10.0.0.0/8`, `169.254.169.254`, etc.), and enforces optional `AGENTGATE_ALLOWED_DOMAINS` allowlists.
- **MCP Proxy & Credential Broker** (`app/product/mcp_proxy.py`): exposes operator-configured HTTP and real `stdio` upstream MCP tools under `mcp_<server>.<tool>` while keeping API tokens strictly server-side.
- **Semantic Prompt Injection Guard** (`app/product/semantic_guard.py`): pure-Python bilingual (EN/TR) Naive Bayes + concept-cluster detector catching paraphrased indirect injections.
- **ML & Anomaly Panel + Threshold Calibration** (`app/product/ml_ops.py`): `IsolationForest` / `ExtraTreesClassifier` shadow evaluation, `POST /v1/ml/calibrate` grid sweep, and optional live `ALLOW → MONITOR` escalation.
- **Per-Agent Token/USD Budgets** (`app/product/budgets.py`): rolling 24h limits with `BUDGET_WARNING` (`MONITOR`) and `BUDGET_LIMIT` (`BLOCK`).
- **Webhooks, SIEM Export & DB-Backed Login Limiter** (`app/product/webhooks.py`, `app/product/operations.py`, `app/product/auth.py`): SSRF-safe HMAC-SHA256 webhooks, `GET /v1/audit/export?format=jsonl|cef`, and shared DB-backed rate limiting.
- **Isolated Multi-Tenant Provisioning & Python SDK** (`app/product/tenants.py`, `agentgate_sdk/`, `pyproject.toml`): DB/schema-per-tenant isolation and OpenAI / LangChain / CrewAI tool adapters.
- **Desktop & Dynamic Multi-Grant MCP**: single-grant (`examples/desktop_mcp.py`) and dynamic multi-grant (`examples/firewall_mcp.py`) stdio adapters.

## Sample decision distribution · 120-request drill

| Decision | Effect | Count |
|---|---|---:|
| 🟢 **ALLOW** | Execute low-risk permitted request directly. | 4 |
| 🟡 **MONITOR** | Execute request and raise a review alert. | 8 |
| 🔵 **APPROVAL** | Wait for independent approval. Recheck permissions, quotas, and taint before execution. | 68 |
| 🔴 **BLOCK** | Stop before calling the target resource. | 40 |

The [local drill](../checks/pilot.py) uses four support accounts, 20 sessions, and 16 orders over a temporary CSV backend. All 40 out-of-scope requests were blocked and backup restoration was verified.

## Quick start

From the repository root on Windows with Python 3.11:

```powershell
.\Kurulum.bat
.\AgentGate.bat
```

The administrator can [compare and restore firewall revisions](assets/rule-history.png). Each rollback adds a revision. The [isolated launcher](ISOLATION.md) requires a verified Windows low-privilege AppContainer for each decision. Node hosts the JavaScript decision script in QuickJS/Wasm. The trusted Python host verifies the selection and submits tool calls through MCP. Failed isolation checks stop the request. Other applications, the model and the host remain outside this boundary.

On 64-bit Windows with Node.js and npm installed, run `.\Yalitilmis-Ajan.bat --check` after setup. This checks file access, loopback denial, the child process policy and a QuickJS decision without agent credentials or a running model.

The [external launcher](EXTERNAL_AGENTS.md) starts compatible single-file `.exe` and `.cjs` programs in verified Windows profiles. Run `.\Harici-Ajan.bat --check` for the Node example. For the C# example run `.\.venv\Scripts\python.exe -B -m checks.build_agent` once and then `.\Harici-Ajan.bat --check-exe`. Both examples completed a local Gemma and MCP exercise. Codex and Claude support is limited to isolated version checks.

Run `.\AgentGate-Kontrol.bat` for the automated test suite (`241` tests on Windows with the optional runtime installed) or `.\Pilot-Kontrol.bat` for the 120-request CSV pilot and backup/restore drill.

For PostgreSQL or Docker deployments, set `AGENTGATE_WORKSPACE_DIR` to enable workspace file tools and `AGENTGATE_TZ` to configure reporting timezone (defaults to `UTC+03:00`).

See [FIREWALL.md](FIREWALL.md), [ARCHITECTURE.md](ARCHITECTURE.md), [ACTIONS.md](ACTIONS.md), [INTEGRATION.md](INTEGRATION.md), and [VERIFICATION.md](VERIFICATION.md) for details (Turkish).
