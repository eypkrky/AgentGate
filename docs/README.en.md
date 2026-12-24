<p align="center">
  <img src="assets/agentgate.svg" width="100%" alt="AgentGate · AI agent access control">
</p>

<p align="center">
  <a href="../README.md">Türkçe</a> &nbsp; · &nbsp;
  <a href="#quick-start">Quick&nbsp;start</a> &nbsp; · &nbsp;
  <a href="../app/product/gateway.py">Gateway</a> &nbsp; · &nbsp;
  <a href="../examples/request_status.py">Python client</a> &nbsp; · &nbsp;
  <a href="../examples/agentgate_mcp.py">MCP tool</a>
</p>

**AgentGate** checks requests from connected agents before running a tool. It verifies ownership, scope, policy and recent activity. Agents can use the REST API or a local [MCP bridge](../examples/desktop_mcp.py). Tools used outside the gateway are beyond its control.

The repository includes **Kıyı Kahve**, a small pickup store. You can create orders and follow the decisions made by the gateway on the same machine.

<table>
  <tr><th width="50%"><a href="assets/home.png">Operations dashboard</a></th><th width="50%"><a href="assets/store.png">Kıyı Kahve storefront</a></th></tr>
  <tr><td width="50%"><a href="assets/home.png"><img width="100%" alt="Dashboard with the results of 120 scripted requests" src="assets/home.png"></a></td><td width="50%"><a href="assets/store.png"><img width="100%" alt="Coffee catalogue with roast filters" src="assets/store.png"></a></td></tr>
</table>

## Desktop tools

Run `AgentGate.bat` to open the local dashboard. Under **Araç yetkileri**, grant an agent permission to read, create or replace one UTF-8 file (`files.read`, `files.create`, `files.update`) or run a predefined Python diagnostic (`process.run`). Each write and diagnostic requires independent approval. The reviewer can compare both versions before a replacement. Stale updates are rejected. An approved `files.delete` request moves a file to [quarantine](assets/quarantine.png). Only an administrator can restore the original name. Restoration refuses name conflicts and revokes previous grants to that file. [Setup and permission guide](ACTIONS.md) · [Review screenshot](assets/file-review.png)

Open **Sürüm geçmişi** as a local administrator to [compare versions](assets/versions.png). AgentGate archives completed writes and the original bytes before the first edit. Rolling back adds a new revision and closes outstanding grants and requests for that filename. Back up the database and the entire workspace together. The hidden `.versions` directory holds plaintext copies and has no automatic retention limit.

## Order example

The only order tool is `orders.get_status`. The model can suggest that tool, ask for clarification or indicate that a request is unsupported. It cannot supply a different order ID, initiate a refund or retrieve a customer list.

| Decision | Effect | Count |
|---|---|---:|
| **ALLOW** | Read the assigned order’s status. | 4 |
| **MONITOR** | Read the status and raise a review alert. | 8 |
| **APPROVAL** | Wait for another user to approve. Recheck permissions before execution. | 68 |
| **BLOCK** | Stop before calling the order source. | 40 |

The [local drill](../checks/pilot.py) uses four test accounts, 20 sessions and 16 orders. All 40 out-of-scope requests were blocked. The drill uses the structured form and scripted reviews. It does not measure language model accuracy or real-world fraud detection.

## Quick start

To try the included store, from the repository root on Windows with Python 3.11 installed, run the following in PowerShell.

```powershell
.\Kurulum.bat
.\Magaza.bat
```

1. Create the initial administrator account and keep the terminal open. The password prompt hides your input.
2. Place an order in the [store](http://127.0.0.1:8765/shop/). Keep the tracking code private.
3. Sign in to the [dashboard](http://127.0.0.1:8765/). Use **Kullanıcılar** to invite a support user, **Ajanlar** to link an agent and **Mağaza → Destek ata** to assign the order.
4. Open a private browser window, activate the invitation and sign in. Leave the command blank and click **Durumu doğrula** to check the order without a model.

For Turkish prompts, configure a compatible local model server. The default endpoint is `http://127.0.0.1:8080/v1`. Weights are not included. Run `.\AgentGate-Kontrol.bat` for the full suite or `.\Pilot-Kontrol.bat` for the local drill.

**Scope** · The 0.5 development branch is intended for controlled local use. The store records payment at pickup. A separate iyzico sandbox requires test credentials and an HTTPS callback. Live card collection is unavailable. Keep the local store off the public internet.

The UI and detailed guides are in Turkish. See the [screen tour](TOUR.md), [architecture](ARCHITECTURE.md), [integration guide](INTEGRATION.md) and [verification notes](VERIFICATION.md).
