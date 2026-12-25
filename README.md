<p align="center">
  <img src="docs/assets/agentgate.svg" width="100%" alt="AgentGate · Yapay zekâ ajanları için güvenlik duvarı">
</p>

<p align="center">
  <a href="#hızlı-başlangıç"><strong>Hızlı&nbsp;başlangıç</strong></a> &nbsp; · &nbsp;
  <a href="docs/FIREWALL.md">Güvenlik&nbsp;duvarı</a> &nbsp; · &nbsp;
  <a href="docs/ACTIONS.md">Masaüstü&nbsp;ajanları</a> &nbsp; · &nbsp;
  <a href="docs/ARCHITECTURE.md">Mimari</a> &nbsp; · &nbsp;
  <a href="docs/INTEGRATION.md">API&nbsp;ve&nbsp;MCP</a> &nbsp; · &nbsp;
  <a href="docs/README.en.md">English</a>
</p>

**AgentGate**, yapay zekâ ajanlarının araç isteklerini çalıştırmadan önce denetleyen çok katmanlı bir **AI Güvenlik Duvarıdır**. Sunucu her işlemden önce kimliği, yetki kapsamını, kotayı, deklaratif güvenlik duvarı kurallarını, DLP (sır/PII) taramasını, SSRF / URL çıkış denetimini ve prompt injection / oturum taint durumunu kontrol eder. Dosya oluşturma, değiştirme, karantinaya taşıma ve riskli dış çağrılar ayrı bir kişinin onayını gerektirir.

İstekler [REST API veya MCP](docs/FIREWALL.md) üzerinden gelir. [Yalıtılmış JavaScript ajanı](docs/ISOLATION.md) ve [uyumlu harici programlar](docs/EXTERNAL_AGENTS.md) her kararı ayrı bir düşük ayrıcalıklı Windows sürecinde alır. AgentGate dışında doğrudan dosyalara, terminale veya başka araçlara erişen uygulamalar bu denetimin dışında kalır.

<table>
  <tr>
    <th width="50%"><a href="docs/FIREWALL.md">Güvenlik duvarı ve DLP simülatörü</a></th>
    <th width="50%"><a href="docs/TOUR.md">Genel bakış ve kararlar</a></th>
  </tr>
  <tr>
    <td width="50%"><a href="docs/assets/firewall.png"><img width="100%" alt="Özel güvenlik duvarı kuralları ve canlı DLP/injection simülatörü" src="docs/assets/firewall.png"></a></td>
    <td width="50%"><a href="docs/assets/home.png"><img width="100%" alt="120 istek özeti, araçlar ve son işlemler ekranı" src="docs/assets/home.png"></a></td>
  </tr>
  <tr>
    <th width="50%"><a href="docs/ACTIONS.md#dosya-yazma-denemesi">Dosya değişikliği onayı (4-Eyes)</a></th>
    <th width="50%"><a href="docs/ACTIONS.md#sürüm-geçmişi-ve-geri-alma">Sürüm geçmişi ve geri alma</a></th>
  </tr>
  <tr>
    <td width="50%"><a href="docs/assets/file-review.png"><img width="100%" alt="İnceleme ekranında mevcut metin ve önerilen yeni metin" src="docs/assets/file-review.png"></a></td>
    <td width="50%"><a href="docs/assets/versions.png"><img width="100%" alt="Dosya sürüm karşılaştırması ve geri alma ekranı" src="docs/assets/versions.png"></a></td>
  </tr>
  <tr>
    <th width="100%" colspan="2"><a href="docs/FIREWALL.md#6-anlamsal-prompt-injection-ml-paneli-webhook-ve-siem">ML & Anomali paneli, eşik kalibrasyonu ve gölge skorlama</a></th>
  </tr>
  <tr>
    <td width="100%" colspan="2"><a href="docs/assets/ml.png"><img width="100%" alt="ML & Anomali değerlendirme ve eşik kalibrasyon ekranı" src="docs/assets/ml.png"></a></td>
  </tr>
</table>

[Kural geçmişi ve geri alma](docs/FIREWALL.md#kural-geçmişi) · [Yalıtılmış ajan kurulumu](docs/ISOLATION.md) · [Gerçek modelle doğrulama](docs/VERIFICATION.md)

## Güvenlik duvarı katmanları

| Katman | Ne sağlar? |
|---|---|
| **Deklaratif kurallar & JSON paketleri** | Glob desenleriyle `ALLOW` / `MONITOR` / `APPROVAL` / `BLOCK` (yalnızca yükseltir, asla gevşetmez). `.env`, `*.pem`, `*.key`, `*id_rsa*`, `*secret*`, `.git/*`, `*.db` yolları varsayılan olarak engellenir. Kurallar `GET /v1/firewall/export` ve atomik `POST /v1/firewall/import` ile taşınır. |
| **DLP (Sır & PII tarama)** | Giriş ve çıkışta AWS, OpenAI, Anthropic, GitHub, Slack, Google, Stripe, JWT, PEM özel anahtar, Luhn kredi kartı, TCKN ve TR IBAN taraması; maskeleme veya engelleme. Ham sırlar günlüğe yazılmaz. |
| **Prompt injection & Taint** | Regex + saf Python iki dilli (TR/EN) anlamsal sınıflandırıcı (`semantic_guard.py`). Güvenilmeyen içerik okuyan oturumlar `UNTRUSTED` işaretlenir (yazma/komut/egress → onay); yönlendirme tespitinde (`INJECTION_SUSPECT`) riskli işlemler yönetici temizleyene kadar otomatik engellenir. |
| **ML & Anomali paneli & Kalibrasyon** | `IsolationForest` / `ExtraTreesClassifier` gölge değerlendirmesi, `POST /v1/ml/calibrate` eşik kalibrasyonu ve isteğe bağlı canlı `MONITOR` yükseltmesi (`ml_ops.py`). Otomatik `BLOCK` yapmaz. |
| **Ajan bütçe kotaları** | Ajan başına 24 saatlik kayan token ve USD harcama sınırları (`budgets.py`, `BUDGET_WARNING` → `MONITOR`, `BUDGET_LIMIT` → `BLOCK`). |
| **İzole çoklu kiracı & Python SDK** | Kiracı başına ayrı DB/şema (`tenants.py`), `pyproject.toml` paketi ve OpenAI / LangChain / CrewAI uyumlu `agentgate_sdk`. |
| **Webhook & SIEM dışa aktarım** | SSRF korumalı, HMAC-SHA256 imzalı üstveri webhook bildirimleri (`webhooks.py`), `GET /v1/audit/export?format=jsonl|cef` SIEM çıktısı ve veritabanı destekli giriş hız sınırı. |
| **SSRF & Giden URL koruması** | `egress` ve `mcp_*` parametrelerinde `https://` zorunluluğu, URL içi kimlik bilgisi reddi, iç ağ / loopback / `169.254.169.254` metadata engeli ve opsiyonel `AGENTGATE_ALLOWED_DOMAINS` beyaz listesi. |
| **MCP Proxy & Credential Broker** | Harici HTTP ve gerçek `stdio` MCP sunucularını (`AGENTGATE_UPSTREAMS`) araya girerek korur. API anahtarları yalnızca sunucuda tutulur; ajan asla görmez. Çoklu yetkili [firewall_mcp.py](examples/firewall_mcp.py) ile dinamik araç listesi sunulur. |
| **4-Eyes onay, sürüm & karantina** | Dosya yazma/güncelleme/karantina ve onaya yükselen proxy eylemleri bağımsız inceleme gerektirir; sürüm geri alma ve karantinadan geri yükleme sonrası eski ajan yetkileri otomatik kapatılır. |

## Örnek karar dağılımı · 120 istekli otomatik prova

| Karar | Sunucunun yaptığı işlem | Adet |
|---|---|---:|
| 🟢&nbsp;**ALLOW** | İzinli ve düşük riskli isteği doğrudan çalıştırır. | 4 |
| 🟡&nbsp;**MONITOR** | İşlemi çalıştırır ve inceleme için uyarı üretir. | 8 |
| 🔵&nbsp;**APPROVAL** | İkinci bir kişinin onayını bekler. Yürütmeden önce yetkiyi, kotayı ve taint durumunu yeniden kontrol eder. | 68 |
| 🔴&nbsp;**BLOCK** | Kaynağa gitmeden isteği durdurur. | 40 |

[120 istekli otomatik provada](docs/VERIFICATION.md) dört destek hesabı 20 oturumda 16 sipariş üzerinde çalıştı. Kapsam dışı 40 isteğin tamamı engellendi ve yedekten geri yükleme doğrulandı.

## Hangi yerel araçlar hazır?

| Araç | Sunucunun izin verdiği hedef | En düşük denetim |
|---|---|---|
| `files.read` | Ayrılmış klasörde tek bir UTF-8 metni (DLP + taint etkin) | İzleme |
| `files.create` | Henüz bulunmayan bir metin dosyası | Ayrı kişi onayı |
| `files.update` | Onaya sunulan sürümü korunmuş bir metin dosyası | Ayrı kişi onayı |
| `files.delete` | İncelenen dosya sürümünü karantinaya taşıma | Ayrı kişi onayı |
| `process.run` | Python sürümü veya işletim sistemi türü | Ayrı kişi onayı |
| `orders.get_status` | Çalışana atanmış bir sipariş (CSV / WooCommerce) | Yetki kontrolü |
| `mcp_<sunucu>.<araç>` | Operatörün `AGENTGATE_UPSTREAMS` ile tanımladığı proxy araçları | Sunucu ayarına göre |

## Hızlı başlangıç

Windows, Python 3.11 ve ilk kurulum için internet bağlantısı gerekir. PowerShell’de proje klasörünü açın:

```powershell
.\Kurulum.bat
.\AgentGate.bat
```

1. İlk açılışta bir yönetici hesabı oluşturun (en az 12 karakterli parola).
2. [Yönetim panelinde](http://127.0.0.1:8765/) **Güvenlik duvarı** sekmesinden özel kurallarınızı, JSON içe/dışa aktarımı ve canlı DLP/SSRF/injection simülatörünü deneyin.
3. **Kullanıcılar** bölümünden bir destek çalışanı (ve gerekirse onay sorumlusu) davet edin.
4. **Ajanlar** bölümünde çalışanı bir ajana bağlayın ve **Araç yetkileri** üzerinden dosya/komut/proxy yetkisi verin.
5. Harici MCP istemcileri için [tek atamalı `desktop_mcp`](examples/desktop_mcp.py) veya [çoklu yetkili `firewall_mcp`](examples/firewall_mcp.py) kullanın.

[Yalitilmis-Ajan.bat](Yalitilmis-Ajan.bat) ile açılan ajan için Windows AppContainer denetimi zorunludur. Windows, Node sürecini kısıtlar. JavaScript betiği QuickJS/Wasm içinde bir araç seçer. Ana uygulama seçimi doğrular ve sunucu isteği denetler. Yalıtım doğrulanamazsa araç çağrısı yapılmaz. Bu başlatıcı 64 bit Windows, 64 bit Python, Node.js ve npm gerektirir. [Kurulum ve kapsamı inceleyin.](docs/ISOLATION.md)

[Harici-Ajan.bat](Harici-Ajan.bat) tek dosyalık `.exe` ve `.cjs` programlarını aynı Windows kısıtlarıyla çalıştırır. Programın [standart girdi ve çıktı sözleşmesine](docs/EXTERNAL_AGENTS.md) uyması gerekir. C# ve Node.js örnekleriyle gerçek model ve MCP akışı denendi. Codex ve Claude için yalnızca yalıtılmış sürüm sorgusu destekleniyor.

PostgreSQL veya Docker kurulumlarında yerel dosya araçlarını açmak için `AGENTGATE_WORKSPACE_DIR` ortam değişkenini ayarlayın. Rapor saat dilimi `AGENTGATE_TZ` ile yapılandırılabilir (varsayılan `UTC+03:00`).

## Doğrulama komutları

| Komut | Ne yapar? |
|---|---|
| `.\AgentGate-Kontrol.bat` | Otomatik test paketini çalıştırır. Yalıtım bağımlılıkları kurulu Windows ortamında 241 test geçti. |
| `.\Harici-Ajan.bat --check` | Bağımsız Node.js programının okuma ve vazgeçme kararlarını doğrular. Derlenmiş C# örneği için `--check-exe` kullanın. |
| `.\Yalitilmis-Ajan.bat --check` | Anahtar ve model gerekmeden Windows yalıtımını ve QuickJS kararını sınar. |
| `.\.venv\Scripts\python.exe -B -m checks.agent_live --isolated` | Geçici dosyaya doğrudan erişimin engellendiğini, ardından Gemma ve MCP üzerinden okuma ve ayrı hesap onayıyla güncelleme yapılabildiğini sınar. |
| `.\Pilot-Kontrol.bat` | Geçici CSV kaynağıyla 120 istek, 40 engel ve yedekten geri dönüş provasını çalıştırır. |

## Belgeler

| Konu | Kılavuz |
|---|---|
| Güvenlik duvarı | [Kurallar, DLP, Taint, SSRF ve MCP Proxy](docs/FIREWALL.md) |
| Kurulum | [Windows, Gemma ve veri kaynakları](docs/SETUP.md) |
| Harici ajanlar | [Windows başlatıcısı, C# örneği ve program sözleşmesi](docs/EXTERNAL_AGENTS.md) |
| Geliştirme | [İstek akışı ve kod haritası](docs/ARCHITECTURE.md) · [Masaüstü ajanları](docs/ACTIONS.md) · [Python istemcisi ve MCP](docs/INTEGRATION.md) |
| İşletim | [PostgreSQL, Docker, OIDC ve yedekleme](docs/OPERATIONS.md) |
| Doğrulama | [Test sonuçları ve sınırları](docs/VERIFICATION.md) · [Katkı rehberi](CONTRIBUTING.md) |

<sub>Sürüm: 0.6 geliştirme dalı · Uygulama çekirdeği <a href="app/product/">app/product</a> altında.</sub>
