← [AgentGate](../README.md) · [Mimari](ARCHITECTURE.md) · [Doğrulama](VERIFICATION.md)

# AgentGate AI Güvenlik Duvarı

AgentGate, bağlı yapay zekâ ajanlarının araç isteklerini çalıştırmadan önce çok katmanlı güvenlik duvarından geçirir.

![Güvenlik duvarı kuralları ve canlı DLP/injection simülatörü](assets/firewall.png)

## 1. Savunma Katmanları

| Katman | Ne yapar? | Modül |
|---|---|---|
| Kimlik & yetki kapsamı | Kullanıcı, ajan, süre, kota ve ikinci kişi onayı (`APPROVAL`) | [auth.py](../app/product/auth.py) · [gateway.py](../app/product/gateway.py) |
| Deklaratif kural motoru | Glob tabanlı araç/kaynak kuralları; yalnızca denetim düzeyini **yükseltir** | [firewall.py](../app/product/firewall.py) |
| Hassas yol koruması | `.env`, `*.pem`, `*.key`, `*id_rsa*`, `*credentials*`, `*secret*`, `.git/*`, `*.db` için yerleşik `BLOCK` | [firewall.py](../app/product/firewall.py) |
| DLP sır ve PII tarayıcısı | AWS, OpenAI, Anthropic, GitHub, Slack, Google, Stripe, JWT, PEM, Luhn kredi kartı, TCKN, TR IBAN | [inspector.py](../app/product/inspector.py) |
| Prompt injection & taint | Güvenilmeyen okumalarda oturumu `UNTRUSTED` / `INJECTION_SUSPECT` işaretler | [inspector.py](../app/product/inspector.py) |
| SSRF / URL çıkış koruması | `egress` ve `mcp_*` parametrelerinde iç ağ IP, güvensiz şema, URL içi kimlik bilgisi ve `AGENTGATE_ALLOWED_DOMAINS` denetimi | [inspector.py](../app/product/inspector.py) |
| MCP Proxy & Credential Broker | Harici MCP sunucularının (HTTP ve gerçek `stdio` el sıkışması) anahtarlarını sunucuda tutar, argümanları şemayla sınırlar | [mcp_proxy.py](../app/product/mcp_proxy.py) · [Örnek sunucu](../examples/sample_upstream_mcp.py) |

## 2. DLP ve Gizlilik İlkesi

- Ham sırlar ve kişisel veriler **asla** veritabanına, `audit_events` tablosuna veya hata mesajlarına yazılmaz.
- Yalnızca bulgu türü ve adedi kaydedilir (ör. `{"AWS_KEY": 1}`).
- Giriş (`ingress`) tarafında yüksek güvenilirlikli bir anahtar tespit edilirse istek `DLP_BLOCKED` ile durdurulur ve taslak belleğe alınmaz.
- Çıkış (`egress`) tarafında varsayılan kip `REDACT` olup eşleşmeler `[REDACTED:<TÜR>]` ile maskelenir. İsteğe bağlı olarak kural bazında `BLOCK`, `MONITOR` veya `OFF` seçilebilir.

## 3. Prompt Injection ve Oturum Kirli Veri Takibi (Session Taint)

1. `read_untrusted` sınıfındaki bir araç (ör. `files.read` veya harici `mcp_*` okuma araçları) çalıştığında oturum `UNTRUSTED` olarak işaretlenir.
2. Çıktıda rol geçersiz kılma (`ROLE_OVERRIDE`), sistem etiketi taklidi (`SYSTEM_TAG_SPOOF`), veri dışarı çıkarma komutu (`EXFIL_DIRECTIVE`) veya görünmez Unicode (`STEALTH_UNICODE`) yakalanırsa oturum `INJECTION_SUSPECT` seviyesine çıkarılır ve `INJECTION_ALERT` üretilir.
3. `UNTRUSTED` oturumda yazma / komut / dışa gönderim (`write`, `exec`, `egress`) çağrıları en az `APPROVAL` düzeyine yükselir.
4. `INJECTION_SUSPECT` oturumda bu yüksek riskli işlemler yönetici temizleyene kadar `TAINT_INJECTION_BLOCK` ile engellenir.

## 4. MCP Firewall Proxy ve Credential Brokering

Operatör `AGENTGATE_UPSTREAMS` veya `AGENTGATE_UPSTREAMS_FILE` ile harici MCP sunucularını tanımlar:

```json
{
  "docs": {
    "transport": "http",
    "url": "https://mcp.example.com/rpc",
    "headers_env": {"Authorization": "DOCS_MCP_TOKEN"},
    "tools": {
      "search": {
        "title": "Doküman ara",
        "classification": "read_untrusted",
        "minimum": "MONITOR",
        "allowed_args": ["query"]
      },
      "reply": {
        "title": "Yanıt gönder",
        "classification": "egress",
        "minimum": "APPROVAL",
        "allowed_args": ["body"]
      }
    }
  }
}
```

Ajan `DOCS_MCP_TOKEN` değerini hiçbir zaman görmez. Araçlar `mcp_docs.search` ve `mcp_docs.reply` olarak kaydolur ve tüm güvenlik duvarı katmanlarından geçer.

### Çoklu Yetkili MCP İstemcisi

Tek atamaya kilitli [desktop_mcp.py](../examples/desktop_mcp.py) yanında, tüm aktif yetkileri dinamik olarak sunan [firewall_mcp.py](../examples/firewall_mcp.py) istemcisi kullanılabilir:

1. Destek çalışanı `POST /v1/agents/{id}/delegate` çağrısını `{"all_grants": true}` ile yaparak geçici güvenlik duvarı belirteci alır.
2. `AGENTGATE_AGENT_ID`, `AGENTGATE_AGENT_KEY` ve `AGENTGATE_DELEGATION` ile `python -m examples.firewall_mcp` çalıştırılır.
3. İstemci `/v1/agent/grants` üzerinden yalnızca bu ajana ait etkin yetkileri listeler.

## 5. Güvenlik Duvarı API Uçları

| Uç | Yetki | Açıklama |
|---|---|---|
| `GET /v1/firewall/rules` | Yönetici / Onay / Denetçi | Özel kuralları ve yerleşik hassas yol desenlerini listeler |
| `POST /v1/firewall/rules` | Yönetici | Yeni glob kuralı ekler (etkinse bekleyen ilgili işleri iptal eder) |
| `POST /v1/firewall/rules/{id}/toggle` | Yönetici | Kuralı açar veya kapatır |
| `POST /v1/firewall/rules/{id}/delete` | Yönetici | Kuralı siler (`DELETE /v1/firewall/rules/{id}` takma adı da vardır) |
| `POST /v1/firewall/evaluate` | Yönetici / Onay / Denetçi | Araç çalıştırmadan kural, DLP, SSRF ve yönlendirme simülasyonu (dry-run) |
| `GET /v1/firewall/export` | Yönetici / Onay / Denetçi | Kuralları taşınabilir JSON paketi (`agentgate.firewall.v1`) olarak indirir |
| `POST /v1/firewall/import` | Yönetici | Kural paketini `merge` veya `replace` kipinde atomik olarak içe aktarır |
| `GET /v1/firewall/taints` | Yönetici / Onay / Denetçi | Kirli işaretlenmiş etkin oturumları listeler |
| `POST /v1/firewall/taints/{session}/clear` | Yönetici | Oturumun kirli veri işaretini temizler |
| `GET /v1/agent/grants` | Delegasyonlu Ajan | Ajanın kendi etkin araç yetkilerini listeler |
