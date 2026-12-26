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

### MCP bağlantısını seçme

Sunucunun desteklediği protokolü `transport` alanında belirtin. Bir araç çağrısı başarısız olursa AgentGate başka protokolle yeniden denemez.

| `transport` | Kullanım |
|---|---|
| `http` (varsayılan) | Yukarıdaki örnekte olduğu gibi doğrudan tek bir `tools/call` isteği kabul eden JSON-RPC uçları için kullanın. |
| `streamable-http` | [MCP Streamable HTTP](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) sunucuları için kullanın. Örnekteki `transport` değerini değiştirin ve `url` alanına sunucunun tam MCP adresini yazın. Her işlemde bağlantı başlatılır, varsa oturum kimliği kullanılır ve işlem sonunda oturumu kapatma isteği gönderilir. JSON ve SSE yanıtları desteklenir. |
| `stdio` | İşletmecinin belirlediği `command` ve `args` ile yerel program başlatılır. `env_passthrough` içinde belirtilen değişkenler aktarılır. İstemci ilk yanıtı aldıktan sonra aracı çağırır ve sonuç gelene kadar giriş kanalını açık tutar. |

Her iki MCP bağlantısında da araç argümanları, sunucu tarafından atanan `_resource` değerini içerir. Yanıt sınırı HTTP'de mesaj başına 64 KiB, stdio'da başlatma dahil toplam 64 KiB'dir. HTTP için 10, stdio için 15 saniye zaman aşımı uygulanır.

Dış sistemde değişiklik yapan araçların `classification` değerini işlevlerine göre `write`, `egress` veya `exec` seçin. Çağrı gönderildikten sonra yanıt kaybolursa sonuç `UNKNOWN` ve hata kodu `WRITE_UNKNOWN` olur. İşlemi yinelemeden önce dış sistemdeki kaydı doğrulayın.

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

## Kural geçmişi

Yönetici **Güvenlik duvarı → Kural geçmişi** ekranından geçmiş sürümleri karşılaştırıp geri alabilir. İlk sürüm, geçiş sırasında veritabanındaki özel kuralları saklar. Sonraki ekleme, açma, kapatma, silme ve içe aktarma işlemlerinde değişen kural kümesi ile işlem kaydı birlikte kaydedilir. Aynı ayarları yeniden yüklemek gereksiz sürüm oluşturmaz.

![Kural durumunu ve ajan kapsamını geri almadan önce karşılaştırma](assets/rule-history.png)

1. **Karşılaştır** seçeneğiyle eklenecek, kaldırılacak ve değişecek kuralları kontrol edin. Varsayılan korumalar bu geçmişin dışındadır.
2. Seçilen sürüme dönüşü onaylayın. Geri alma yeni bir sürüm oluşturur. Etkilenen planlanmış, onay bekleyen ve onaylanmış açık istekler iptal edilir. Yürütülmüş işlemler geri çevrilmez.
3. Başka bir yönetici ayarları değiştirirse eski karşılaştırmayla dönüş reddedilir. Listeyi yenileyin. Özel kuralları olmayan bir sürüme dönmek mevcut özel kuralları kaldırır.

| Yönetici isteği | İçerik |
|---|---|
| `GET /v1/firewall/history?before=42` | Sayfa başına 20 kayıt. İlk sayfada `before` alanını göndermeyin. |
| `GET /v1/firewall/history/{version}` | Güncel ve seçilen sürümler arasındaki farklar |
| `POST /v1/firewall/history/{version}/restore` | Gövdeye karşılaştırmadaki güncel numarayı `{"current": 7}` biçiminde yazın. Eski numara HTTP 409 ile reddedilir. |

## Paketler ve simülasyon

JSON paketinde `schema` değeri `agentgate.firewall.v1` olmalı, `rules` dizisinde en az bir geçerli kural bulunmalıdır. İçe aktarılan pakette ve sonuçta en fazla 1.000 kural olabilir. Geçersiz bir paket mevcut kuralları değiştirmez. `merge` aynı adlı kuralları günceller. `replace` tüm özel kuralların yerini alır. Dışa aktarma ajan kapsamını korur. Başka bir kurulumda ajan kimliklerinin eşleştiğini ayrıca kontrol edin. Kural geçmişi kurulumun veritabanında kalır.

Simülatör gerçek istekle aynı araç tabanını, desen eşleşmesini, oturum riskini, DLP ve geçerli dış bağlantı kontrollerini kullanır. Denemede ajan, oturum türü ve özel onay seçeneği belirlenebilir. Örnek metin sınırı 65.536 karakterdir. Yönlendirme bulguları bilgilendirme amaçlıdır. Gerçek oturum işaretlerini değiştirmez. Simülasyon kimlik, kaynak durumu, parametre şeması, anlık kota ve davranış geçmişi denetimlerinin sonucunu garanti etmez.

Gerçek bir araç seçimini geçici dosya üzerinde denemek için [yalıtılmış ajan rehberini](ISOLATION.md) kullanın.

## 6. Anlamsal Prompt Injection, ML Paneli, Webhook ve SIEM

- **Anlamsal yönlendirme koruması ([semantic_guard.py](../app/product/semantic_guard.py)):** Dış ağırlık veya ağ bağlantısı gerektirmeyen, saf Python tabanlı iki dilli (TR/EN) Naive Bayes + kavram kümesi doğrulayıcısıdır. Klasik regex kalıplarına takılmayan dolaylı yönlendirmelerde `SEMANTIC_INJECTION` sinyali üretir (`AGENTGATE_SEMANTIC_INJECTION=0` ile kapatılabilir, eşik `AGENTGATE_SEMANTIC_THRESHOLD`, varsayılan `0.78`).
- **ML & Anomali paneli ([ml_ops.py](../app/product/ml_ops.py)):** Yönetim konsolundaki **ML & Anomali** sekmesinden sentetik kıyaslama, gerçek etiketli eğitim/gölge skorlama ve `POST /v1/ml/calibrate` eşik kalibrasyonu çalıştırılır. Canlı yükseltme açıkken bile yalnızca eşik üzerindeki `ALLOW` kararlarını `MONITOR` düzeyine yükseltir; otomatik `BLOCK` yapmaz.

  ![ML & Anomali değerlendirme ve eşik kalibrasyon ekranı](assets/ml.png)

- **Ajan bütçe kotaları ([budgets.py](../app/product/budgets.py)):** `POST /v1/agents/{id}/budget` ile ajan başına 24 saatlik token ve USD sınırları tanımlanır. İstemci `usage` göndermezse istek boyutundan tahmini token hesaplanır; uyarı eşiğinde `BUDGET_WARNING` (`MONITOR`), aşımında `BUDGET_LIMIT` (`BLOCK`) uygulanır.
- **İzole çoklu kiracı ([tenants.py](../app/product/tenants.py)):** `python -m app.product.manage tenant-create` ile her kiracı için ayrı SQLite veritabanı veya PostgreSQL şeması hazırlanır; `create_multi_tenant_app` her kiracıyı `/t/<slug>` altında izole bağlar.
- **Kurulabilir Python SDK & adaptörler ([agentgate_sdk](../agentgate_sdk/__init__.py)):** `pyproject.toml` ile paketlenen istemci (`AgentGateClient`) ve OpenAI / LangChain / CrewAI uyumlu sarmalayıcılar tüm çağrıları güvenlik duvarından geçirir.
- **Webhook bildirimleri ([webhooks.py](../app/product/webhooks.py)):** `FIREWALL_BLOCK`, `REVIEW_REQUESTED`, `DLP_ALERT`, `INJECTION_ALERT`, `FIREWALL_REVISION`, `FAILED` ve `PAUSED` olayları işlem onaylandıktan (`after_commit`) sonra SSRF korumalı HTTPS uçlarına HMAC-SHA256 (`X-AgentGate-Signature`) imzasıyla ve yalnızca üstveri olarak gönderilir. Yerel geliştirme testleri için `AGENTGATE_ALLOW_LOCAL_WEBHOOKS=1` kullanılabilir.
- **SIEM denetim dışa aktarımı ([operations.py](../app/product/operations.py)):** Yönetici ve denetçi rolleri **Denetim** sekmesinden veya `GET /v1/audit/export?format=jsonl|cef` ucundan kayıtları NDJSON veya CEF biçiminde indirebilir.
- **Veritabanı tabanlı giriş hız sınırı ([auth.py](../app/product/auth.py)):** `login_attempts` tablosu çoklu süreç/worker kurulumlarında aynı kullanıcı ve IP penceresini paylaşır; eski kayıtlar `maintain` komutuyla temizlenir.
