<p align="center">
  <img src="docs/assets/agentgate.svg" width="100%" alt="AgentGate · Yapay zekâ ajanları için erişim denetimi">
</p>

<p align="center">
  <a href="#hızlı-başlangıç"><strong>Hızlı&nbsp;başlangıç</strong></a> &nbsp; · &nbsp;
  <a href="docs/TOUR.md">Ekran&nbsp;turu</a> &nbsp; · &nbsp;
  <a href="docs/ARCHITECTURE.md">Mimari</a> &nbsp; · &nbsp;
  <a href="docs/INTEGRATION.md">API&nbsp;ve&nbsp;MCP</a> &nbsp; · &nbsp;
  <a href="docs/README.en.md">English</a>
</p>

**AgentGate**, yapay zekâ ajanlarının sipariş verilerine erişimini denetleyen bir FastAPI uygulamasıdır. Destek çalışanı *“Bu sipariş hangi aşamada?”* diye sorar. Model bir araç önerir. Sunucu, çalışana hangi siparişin atandığını ve o anda sorgu yapıp yapamayacağını kontrol eder.

Projede bu akışı deneyebileceğiniz bir mağaza da var. **Kıyı Kahve** üzerinden sipariş oluşturabilir, bir destek çalışanına görev verebilir ve kararın gerekçesini yönetim panelinde inceleyebilirsiniz.

<table>
  <tr><th width="50%"><a href="docs/assets/home.png">AgentGate · Yönetim paneli</a></th><th width="50%"><a href="docs/assets/store.png">Kıyı Kahve · Mağaza</a></th></tr>
  <tr><td width="50%"><a href="docs/assets/home.png"><img width="100%" alt="120 test isteğinin sonuçları ve son işlemler" src="docs/assets/home.png"></a></td><td width="50%"><a href="docs/assets/store.png"><img width="100%" alt="Kıyı Kahve ürün kataloğu ve kavurma filtreleri" src="docs/assets/store.png"></a></td></tr>
</table>

## Bir sorgu nasıl sonuçlanır?

Ajan yalnızca `orders.get_status` aracını kullanabilir. Sipariş numarası sunucudaki süreli atamadan gelir. Ajan kendine başka bir sipariş seçemez, müşteri listesini okuyamaz veya iade başlatamaz.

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
.\Magaza.bat
```

1. İlk açılışta bir yönetici hesabı oluşturun. Parola yazarken terminalde görünmez. Sunucu çalışırken terminali açık bırakın.
2. [Mağazada](http://127.0.0.1:8765/shop/) sepete bir kahve ekleyip sipariş verin. Takip kodunu saklayın.
3. [Yönetim panelinde](http://127.0.0.1:8765/) **Kullanıcılar** bölümünden destek çalışanı davet edin. **Ajanlar** bölümünde ona bir ajan bağlayın. **Mağaza → Destek ata** ile siparişi seçin.
4. Ayrı bir gizli pencerede daveti etkinleştirin. Destek hesabıyla giriş yapın ve komut alanını boş bırakarak **Durumu doğrula** düğmesine basın.

Form üzerinden ilk sorgu için model gerekmez. Türkçe komutlar için [yerel model ayarlarını](docs/SETUP.md#model) yapın. Model ağırlıkları pakete dahil değildir. Sunucuyu `Ctrl+C` ile durdurabilirsiniz.

## Deneyin

| Komut | Ne yapar? |
|---|---|
| `.\Pilot-Kontrol.bat` | Geçici mağazada 120 isteği çalıştırır, yedekten geri yükleme ve eski oturumları kontrol eder. |
| `.\Odeme-Kontrol.bat` | Ödeme imzası, tutar, zaman aşımı ve stok kontrollerini çevrimdışı sınar. |
| `.\AgentGate-Kontrol.bat` | Otomatik test paketini çalıştırır. |

**Kullanım kapsamı · 0.4** &nbsp; Yerel mağazada ödeme teslim sırasında kaydedilir. [iyzico sandbox](docs/IYZICO.md) ayrı bir test mağazası kullanır. Canlı kart tahsilatı yoktur. Bu sürüm kontrollü yerel kullanım içindir. Mağazayı doğrudan internete açmayın.

## Belgeler

| Konu | Kılavuz |
|---|---|
| Kurulum | [Windows, Gemma ve veri kaynakları](docs/SETUP.md) · [Mağaza yönetimi](docs/KIYI.md) |
| Geliştirme | [İstek akışı ve kod haritası](docs/ARCHITECTURE.md) · [Python istemcisi ve MCP](docs/INTEGRATION.md) |
| İşletim | [PostgreSQL, Docker, OIDC ve yedekleme](docs/OPERATIONS.md) · [Test ödemeleri](docs/IYZICO.md) |
| Doğrulama | [Test sonuçları ve sınırları](docs/VERIFICATION.md) · [GitHub Actions](https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml) · [Katkı rehberi](CONTRIBUTING.md) |

<sub>Güncel uygulama <a href="app/product/">app/product</a> altında. <a href="docs/LEGACY.md">Önceki demo</a> ayrı bir giriş noktası kullanır.</sub>
