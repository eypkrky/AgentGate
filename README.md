<p align="center">
  <img src="docs/assets/agentgate.svg" width="100%" alt="AgentGate · AI Agent Firewall">
</p>

<p align="center">
  <a href="https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml"><img src="https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml/badge.svg?branch=main" alt="AgentGate verification"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-25754e" alt="MIT"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.11%2B-326994" alt="Python 3.11+"></a>
</p>

<p align="center">
  <strong><a href="docs/README.en.md">English</a></strong> ·
  <a href="https://eypkrky.github.io/AgentGate/">Site ve demo</a> ·
  <a href="#hızlı-başlangıç">Hızlı başlangıç</a> ·
  <a href="docs/LOCAL_AGENTS.md">Windows ajanları</a> ·
  <a href="docs/ACTIONS.md">REST ve MCP</a> ·
  <a href="docs/ARCHITECTURE.md">Mimari</a> ·
  <a href="docs/VERIFICATION.md">Testler</a> ·
  <a href="docs/TRACE_BENCHMARK.md">Veri deneyi</a>
</p>

**AgentGate, yapay zekâ ajanlarının araç çağrılarını çalıştırılmadan önce denetler.** Bir ajana raporu okuma yetkisi verebilir, değişiklikleri ikinci bir kişinin onayına gönderebilir ve kapsam dışındaki dosyalara erişimi engelleyebilirsiniz. Her isteğin kararını ve sonucunu panelden izleyebilirsiniz.

[![Örnek Windows panelinde Codex, Claude Code ve Antigravity bağlantılarını iki proje için karşılaştırma](docs/assets/local-agents.png)](docs/LOCAL_AGENTS.md)

*Geçici projelerle hazırlanmış örnek görünüm. Windows’ta açık uygulamaları, kurulum izlerini ve proje ayarlarını tek ekranda karşılaştırabilirsiniz.*

## Hızlı başlangıç

Windows için Python 3.11, `py` başlatıcısı ve ilk kurulumda internet bağlantısı gerekir. Paneli denemek için model ağırlığına veya harici bir servis hesabına ihtiyacınız yok.

```powershell
git clone https://github.com/eypkrky/AgentGate.git
cd AgentGate
.\Kurulum.bat
.\AgentGate.bat
```

1. Terminalde yönetici hesabı oluşturun. En az 12 karakterlik bir parola belirleyin. Yazarken parola görünmez.
2. Terminali açık tutun ve [yerel panele](http://127.0.0.1:8765/) giriş yapın. **Gözlem → Bu bilgisayar** ekranında keşfedilen uygulamaları inceleyin.
3. İlk denemede **Proje seç** ile ayrı bir klasör kullanın. [Bağlantı rehberine](docs/LOCAL_AGENTS.md) göre güvenilir MCP sunucusunu hazırlayın, tanımı inceleyin ve istemcide etkinleştirin. Kullanıcı kapsamındaki değişiklikler tüm projeleri etkileyebilir.
4. **Yeni kontrol çağrısı bekle** bölümünde istemciyi seçin. İstemcide bir deneme işlemi başlatıp paneldeki kararı işlemin gerçek sonucuyla karşılaştırın.

> [!IMPORTANT]
> Keşif tek başına bir işlemi durdurmaz. Denetim, AgentGate’e yönlendirilen istekleri ve desteklenen istemcilerin bağlantıya bildirdiği çağrıları kapsar. Windows genelinde tüm programları zorunlu olarak denetlemez.

[Kurulum ve yerel model](docs/SETUP.md) · [Mevcut kurulumu yükseltme](docs/UPGRADE.md) · [PostgreSQL, Docker ve OIDC](docs/OPERATIONS.md)

## Bir istek nasıl sonuçlanır?

Sunucu ajanın kimliğini, hedefe verilen yetkiyi, kullanım sınırlarını ve kuralları kontrol eder. Örneğin bir dosya değişikliğinde inceleyen kişi mevcut metinle öneriyi yan yana görür. Onayın ardından işlem yürütülürken yetkiler ve hedef sürüm tekrar kontrol edilir.

| Karar | Sonraki adım |
| --- | --- |
| `ALLOW` | Yetki kapsamındaki isteği çalıştırır. |
| `MONITOR` | İsteği çalıştırır ve inceleme için işaretler. |
| `APPROVAL` | Bağımsız bir kişinin kararını bekler. |
| `BLOCK` | Hedef aracı çağırmadan durur. |

| [Değişikliği incele](docs/ACTIONS.md) | [Sürümleri karşılaştır ve geri al](docs/ACTIONS.md) |
| --- | --- |
| [![Önerilen metni karşılaştırma](docs/assets/file-review.png)](docs/assets/file-review.png) | [![Sürüm geçmişi](docs/assets/versions.png)](docs/assets/versions.png) |

## Entegrasyonlar

| İhtiyaç | Nereden başlamalı? |
| --- | --- |
| Codex, Claude Code ve Antigravity | [Proje veya kullanıcı düzeyinde işlem öncesi kontrol](docs/LOCAL_AGENTS.md) |
| Kendi ajanınız | [Python SDK](agentgate_sdk/), [REST API ve tek araçlı MCP](docs/ACTIONS.md), [birden fazla yetkiyle MCP](examples/firewall_mcp.py) |
| Dosya ve komut yetkileri | [Okuma, oluşturma, güncelleme, karantina ve sınırlı tanılama komutları](docs/ACTIONS.md) |
| Politika ve veri koruma | [Kurallar, hassas veri taraması, yönlendirme tespiti, ağ hedefleri ve bütçeler](docs/FIREWALL.md) |
| İşlem yalıtımı | [Windows üzerinde JavaScript ajanı](docs/ISOLATION.md) ve [uyumlu harici programlar](docs/EXTERNAL_AGENTS.md) |
| Örnek veri kaynağı | [CSV veya WooCommerce üzerinden atanmış sipariş durumunu okuma](docs/INTEGRATION.md) |

## Doğrulama

```powershell
.\AgentGate-Kontrol.bat
.\Pilot-Kontrol.bat
```

İlk komut otomatik testleri çalıştırır. İkinci komut geçici CSV verileriyle 120 istek gönderir, kapsam dışındaki 40 isteğin engellendiğini ve yedekten dönüşün ardından eski oturumun reddedildiğini doğrular. [Test kapsamı ve ölçümler](docs/VERIFICATION.md) · [Panel turu](docs/TOUR.md)

## Katkı ve güvenlik

Hata bildirmeden önce [katkı rehberini](CONTRIBUTING.md) inceleyin. Güvenlik bulgularını [özel kanaldan bildirin](SECURITY.md). Proje [MIT lisansıyla](LICENSE) yayımlanır.
