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

**AgentGate**, yapay zekâ ajanlarının araç isteklerini çalıştırmadan önce denetleyen çok katmanlı bir **AI Güvenlik Duvarıdır**. Sunucu her işlemden önce kimliği, yetki kapsamını, kotayı, deklaratif güvenlik duvarı kurallarını, DLP (sır/PII) taramasını ve prompt injection / oturum taint durumunu kontrol eder. Dosya oluşturma, değiştirme, karantinaya taşıma ve riskli dış çağrılar ayrı bir kişinin onayını gerektirir.

İstekler [REST API veya MCP](docs/FIREWALL.md) üzerinden gelir. AgentGate dışında doğrudan dosyalara, terminale veya başka araçlara erişen uygulamalar bu denetimin dışında kalır.

## Güvenlik duvarı katmanları

| Katman | Ne sağlar? |
|---|---|
| **Deklaratif kurallar** | Glob desenleriyle `ALLOW` / `MONITOR` / `APPROVAL` / `BLOCK` (yalnızca yükseltir, asla gevşetmez). `.env`, `*.pem`, `*.key`, `*id_rsa*`, `*secret*` yolları varsayılan olarak engellenir. |
| **DLP (Sır & PII tarama)** | Giriş ve çıkışta AWS, OpenAI, Anthropic, GitHub, Slack, Google, Stripe, JWT, PEM özel anahtar, Luhn kredi kartı, TCKN ve TR IBAN taraması; maskeleme veya engelleme. Ham sırlar günlüğe yazılmaz. |
| **Prompt injection & Taint** | Güvenilmeyen içerik okuyan oturumlar işaretlenir; şüpheli yönlendirme tespitinde yazma, komut ve dışa veri gönderimi otomatik engellenir. |
| **MCP Proxy & Credential Broker** | Harici MCP sunucularını (`AGENTGATE_UPSTREAMS`) araya girerek korur. API anahtarları yalnızca sunucuda tutulur; ajan asla görmez. |
| **4-Eyes onay & Sürüm kontrolü** | Dosya yazma/güncelleme/karantina ve riskli proxy eylemleri bağımsız inceleme gerektirir; sürüm geri alma ve karantinadan geri yükleme sonrası eski ajan yetkileri kapanır. |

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
2. [Yönetim panelinde](http://127.0.0.1:8765/) **Güvenlik duvarı** sekmesinden özel kurallarınızı ve canlı DLP/injection simülatörünü deneyin.
3. **Kullanıcılar** bölümünden bir destek çalışanı (ve gerekirse onay sorumlusu) davet edin.
4. **Ajanlar** bölümünde çalışanı bir ajana bağlayın ve **Araç yetkileri** üzerinden dosya/komut/proxy yetkisi verin.
5. Harici MCP istemcileri için [tek atamalı `desktop_mcp`](examples/desktop_mcp.py) veya [çoklu yetkili `firewall_mcp`](examples/firewall_mcp.py) kullanın.

PostgreSQL veya Docker kurulumlarında yerel dosya araçlarını açmak için `AGENTGATE_WORKSPACE_DIR` ortam değişkenini ayarlayın. Rapor saat dilimi `AGENTGATE_TZ` ile yapılandırılabilir (varsayılan `UTC+03:00`).

## Doğrulama komutları

| Komut | Ne yapar? |
|---|---|
| `.\AgentGate-Kontrol.bat` | Tüm otomatik test paketini çalıştırır (güvenlik, duvar kuralları, DLP/taint, MCP proxy, dosya/sürüm/karantina). |
| `.\Pilot-Kontrol.bat` | Geçici CSV kaynağıyla 120 istek, 40 engel ve yedekten geri dönüş provasını çalıştırır. |

## Belgeler

| Konu | Kılavuz |
|---|---|
| Güvenlik duvarı | [Kurallar, DLP, Taint ve MCP Proxy](docs/FIREWALL.md) |
| Kurulum | [Windows, Gemma ve veri kaynakları](docs/SETUP.md) |
| Geliştirme | [İstek akışı ve kod haritası](docs/ARCHITECTURE.md) · [Masaüstü ajanları](docs/ACTIONS.md) · [Python istemcisi ve MCP](docs/INTEGRATION.md) |
| İşletim | [PostgreSQL, Docker, OIDC ve yedekleme](docs/OPERATIONS.md) |
| Doğrulama | [Test sonuçları ve sınırları](docs/VERIFICATION.md) · [Katkı rehberi](CONTRIBUTING.md) |

<sub>Sürüm: 0.6 geliştirme dalı · Uygulama çekirdeği <a href="app/product/">app/product</a> altında.</sub>
