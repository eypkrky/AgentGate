<p align="center">
  <img src="docs/assets/agentgate.svg" width="100%" alt="AgentGate · Yapay zekâ ajanları için erişim denetimi">
</p>

<p align="center">
  <a href="#hızlı-başlangıç"><strong>Hızlı&nbsp;başlangıç</strong></a> &nbsp; · &nbsp;
  <a href="docs/ACTIONS.md">Masaüstü&nbsp;ajanları</a> &nbsp; · &nbsp;
  <a href="docs/ARCHITECTURE.md">Mimari</a> &nbsp; · &nbsp;
  <a href="docs/INTEGRATION.md">API&nbsp;ve&nbsp;MCP</a> &nbsp; · &nbsp;
  <a href="docs/README.en.md">English</a>
</p>

**AgentGate**, bağlı ajanların araç isteklerini çalıştırmadan önce denetler. Sunucu işlemden önce kimliği, hedefi, süreyi ve kotayı kontrol eder. Dosya oluşturma, değiştirme ve karantinaya taşıma işlemleri ayrı bir kişinin onayını gerektirir.

İstekler [REST API veya MCP](docs/ACTIONS.md) üzerinden gelir. AgentGate dışında doğrudan dosyalara, terminale veya başka araçlara erişen uygulamalar bu denetimin dışında kalır. [Kıyı Kahve](docs/KIYI.md) aynı karar motorunu kullanan örnek mağazadır.

<table>
  <tr><th width="50%"><a href="docs/assets/file-review.png">Dosya değişikliği onayı</a></th><th width="50%"><a href="docs/TOUR.md">Kararlar ve geçmiş</a></th></tr>
  <tr><td width="50%"><a href="docs/assets/file-review.png"><img width="100%" alt="İnceleme ekranında mevcut metin ve önerilen yeni metin" src="docs/assets/file-review.png"></a></td><td width="50%"><a href="docs/assets/home.png"><img width="100%" alt="120 test isteğinin sonuçları ve son işlemler" src="docs/assets/home.png"></a></td></tr>
</table>

## Hangi işlemler hazır?

| Araç | Sunucunun izin verdiği hedef | En düşük denetim |
|---|---|---|
| `files.read` | Ayrılmış klasörde tek bir UTF-8 metni | İzleme |
| `files.create` | Henüz bulunmayan bir metin dosyası | Ayrı kişi onayı |
| `files.update` | Onaya sunulan sürümü korunmuş bir metin dosyası | Ayrı kişi onayı |
| `files.delete` | İncelenen dosya sürümünü karantinaya taşıma | Ayrı kişi onayı |
| `process.run` | Python sürümü veya işletim sistemi türü | Ayrı kişi onayı |
| `orders.get_status` | Çalışana atanmış bir sipariş | Yetki kontrolü |

[Dosya yazma denemesi](docs/ACTIONS.md#dosya-yazma-denemesi) için her araca ayrı yetki verin. Hedefi yönetici belirler. Ajan yazılacak metni önerebilir. [Karantinaya alınan dosyaları](docs/ACTIONS.md#karantina-ve-geri-yükleme) yalnızca yönetici geri yükleyebilir. Kayıtsız araçlar ve tanımsız parametreler engellenir. [Yeni araç ekleme](docs/ACTIONS.md#yeni-araç-ekleme) sunucu tarafında yapılır.

Yönetici [Sürüm geçmişi](docs/ACTIONS.md#sürüm-geçmişi-ve-geri-alma) ekranında güncel metni eski bir kopyayla karşılaştırıp önceki içeriğe dönebilir. Geri alma yeni bir sürüm oluşturur ve o dosyaya verilmiş eski ajan yetkilerini kapatır. [Karşılaştırma ekranını görün](docs/assets/versions.png).

### Örnek karar dağılımı · Kıyı Kahve

| Karar | Sunucunun yaptığı işlem | Adet |
|---|---|---:|
| 🟢&nbsp;**ALLOW** | Atanan siparişin durumunu okur. | 4 |
| 🟡&nbsp;**MONITOR** | Sorguyu çalıştırır ve inceleme için uyarı oluşturur. | 8 |
| 🔵&nbsp;**APPROVAL** | İkinci bir kişinin onayını bekler. Çalıştırmadan önce yetkiyi tekrar kontrol eder. | 68 |
| 🔴&nbsp;**BLOCK** | Sipariş kaynağına gitmeden isteği durdurur. | 40 |

[120 istekli otomatik provada](docs/VERIFICATION.md) dört test hesabı 16 sipariş üzerinde çalıştı. Başka bir çalışana atanmış siparişlere yönelik 40 isteğin tamamı engellendi. Bu sayılar yalnızca bu senaryoyu gösterir.

## Hızlı başlangıç

Windows, Python 3.11 ve ilk kurulum için internet bağlantısı gerekir. Projeyi indirdikten sonra PowerShell’de proje klasörünü açın.

```powershell
.\Kurulum.bat
.\AgentGate.bat
```

1. İlk açılışta bir yönetici hesabı oluşturun. Parola yazarken terminalde görünmez. Sunucu çalışırken terminali açık bırakın.
2. [Yönetim panelinde](http://127.0.0.1:8765/) **Kullanıcılar** bölümünden bir destek çalışanı davet edin. Ayrı bir tarayıcı oturumunda daveti etkinleştirin.
3. Yönetici olarak **Ajanlar** bölümünde çalışanı bir ajana bağlayın. **Araç yetkileri → Metin dosyasını oku → Yetki ver** yoluyla `ornek.txt` dosyasını seçin.
4. Çalışan hesabında **Araç yetkileri → Çalıştır** düğmesine basın. Yönetici olarak yetkiyi geri alın. Çalışanın panelini yenileyince yetkinin kaldırıldığını görebilirsiniz.

Panelden deneme için model gerekmez. [Masaüstü ajanını bağlamak](docs/ACTIONS.md) için MCP veya API kullanın. Türkçe sipariş komutları için [yerel model ayarlarını](docs/SETUP.md#model) yapın. Mağazayı doğrudan açmak için `Magaza.bat` kullanın. Sunucuyu `Ctrl+C` ile durdurabilirsiniz.

## Deneyin

| Komut | Ne yapar? |
|---|---|
| `.\Pilot-Kontrol.bat` | Geçici mağazada 120 isteği çalıştırır, yedekten geri yükleme ve eski oturumları kontrol eder. |
| `.\Odeme-Kontrol.bat` | Ödeme imzası, tutar, zaman aşımı ve stok kontrollerini çevrimdışı sınar. |
| `.\AgentGate-Kontrol.bat` | Otomatik test paketini çalıştırır. |

**Kullanım kapsamı · 0.5 geliştirme dalı** &nbsp; Masaüstü araçları yerel SQLite kurulumunda açılır. [iyzico sandbox](docs/IYZICO.md) ayrı bir test mağazası kullanır. Canlı kart tahsilatı yoktur. Bu sürüm kontrollü yerel kullanım içindir. Mağazayı doğrudan internete açmayın.

## Belgeler

| Konu | Kılavuz |
|---|---|
| Kurulum | [Windows, Gemma ve veri kaynakları](docs/SETUP.md) · [Mağaza yönetimi](docs/KIYI.md) |
| Geliştirme | [İstek akışı ve kod haritası](docs/ARCHITECTURE.md) · [Python istemcisi ve MCP](docs/INTEGRATION.md) |
| İşletim | [PostgreSQL, Docker, OIDC ve yedekleme](docs/OPERATIONS.md) · [Test ödemeleri](docs/IYZICO.md) |
| Doğrulama | [Test sonuçları ve sınırları](docs/VERIFICATION.md) · [GitHub Actions](https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml) · [Katkı rehberi](CONTRIBUTING.md) |

<sub>Güncel uygulama <a href="app/product/">app/product</a> altında. <a href="docs/LEGACY.md">Önceki demo</a> ayrı bir giriş noktası kullanır.</sub>
