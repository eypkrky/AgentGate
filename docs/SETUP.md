# Kurulum ve yapılandırma

Kıyı Kahve sipariş, stok ve dükkândan teslim yönetimi sunar. AgentGate, destek çalışanının kendisine atanmış siparişin durumunu denetimli şekilde görmesini sağlar. Türkçe komut, form ve harici ajan aynı inceleme yoluna girer. Tek kurulum tek işletmeye ayrılır. Ürün profili örnek sipariş üretmez.

**Kullanım sınırı** · İlk sürüm kontrollü yerel doğrulamaya hazır. Gerçek veriye geçiş için işletme yetkisi, veri işleme gerekçesi, kaynak hesaplarının kapsamı ve işletim kontrolleri doğrulanmalı. Ajanlara siparişi değiştirme, para transferi, finansal dışa aktarma veya müşteri listesi erişimi verilmez.

## Windows’ta başlatma

**Önce `Magaza.bat` dosyasını aç.** [Mağaza](http://127.0.0.1:8765/shop/) ve [yönetim](http://127.0.0.1:8765/) birlikte çalışır. [İlk siparişten teslimata kadar ayrıntılı kılavuz](KIYI.md) ajan atama ve onay adımlarını da açıklar.

**Hesapsız prova** için `Odeme-Kontrol.bat` imzalı örnek ödeme yanıtlarını sınar. `Pilot-Kontrol.bat` dört destek hesabıyla 120 isteği, stok ve yedek geri dönüşünü denetler. İkisi de geçici dosyalar kullanır.

**iyzico test hesabı** için ayrı `Iyzico-Test.bat` başlatıcısı bulunur. [Test mağazası kılavuzunu](IYZICO.md) izle. Test mağazası ayrı yönetici ve stok ile çalışır. Gerçek kart kullanma.

`AgentGate.bat` yönetimi açar. Eski `.local/workspace.db` veya CSV varsa önceki kurulum tercih edilir. Kıyı'yı her zaman `Magaza.bat` ile seçebilirsin. Aynı anda yalnız bir yerel kurulum çalışır.

Başka bir bilgisayarda Python 3.11 ile önce `Kurulum.bat` çalıştır. İsteğe bağlı bileşenler olmadan temel kurulum için alternatif komutlar aşağıdadır.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\Magaza.bat
```

İlk açılışta bir yönetici adı ve en az 12 karakterlik bir parola belirle. Ad için küçük İngilizce harf ve rakam kullan. Parola yazılırken ekranda görünmez. Tarayıcı kendiliğinden açılmazsa [yerel paneli aç](http://127.0.0.1:8765/). Adresi tam bu şekilde kullan. Terminali açık tut. Çıkarken Ctrl+C ile kapat.

- Kıyı kayıtları `.local/kiyi.db`, önceki yerel çalışma alanı `.local/workspace.db` içinde kalır. Başka uygulamaların kullandığı `agentgate.db` ve eski test verileri içeri alınmaz.
- `AgentGate-Kontrol.bat` otomatik testleri çalıştırır. Testler geçici veritabanı kullanır.
- Önceki `Final-Demo.bat` ve `app.main` eski örnek uygulamaya aittir. Ayrıntılar [eski sürüm notlarında](LEGACY.md). Gerçek işletme için yalnızca `app.product` yollarını kullan.
- Yerel çalışma alanı sıradan HTTP ile yalnızca bu cihazda açılır. Başka cihazlara port yönlendirmesi yapma.

## İlk sorgu

Kıyı için önce mağazada bir sipariş ver. Sipariş numarasını **Mağaza → Destek ata** ile bağla. Diğer veri kaynakları için Atamalar ekranından gerçek kaydı seç.

1. Yönetici olarak **Kullanıcılar** ekranından bir destek hesabı aç. Tek kullanımlık daveti güvenli yolla ilgili kişiye ver. Kod 30 dakika geçerlidir. Parola belirlenmediyse aynı ad ve rolle yeni kod oluşturulabilir.
2. **Ajanlar** bölümünden destek hesabını sahip seç. Ardından **Atamalar** bölümünden o kullanıcıya belirli bir sipariş ve süre ata. Bu kayıt gerçek iş ilişkisini doğrulayan sorumlu kişi tarafından oluşturulmalıdır.
3. Çalışan ayrı bir tarayıcı profili veya gizli pencere açıp **Davet kodum var** ile kendi parolasını oluşturur. Giriş sonrası yalnızca aktif görevleri görünür.
4. Doğrudan sorgu için Türkçe komut alanını boş bırak. Modeli kullanmak için “Bu sipariş hangi aşamada?” yaz. Sipariş kimliği atamadan gelir. Komuta kişisel veri veya numara yazma.
5. Yönetici **İşlemler**, **Denetim** ve **Sistem sağlığı** üzerinden kararları izleyebilir. Sipariş sonucunun kendisi yalnızca yetkili talepte döner. Sayfa yenilendiğinde durum geçmişi kalır. Güncel bilgi için yeni sorgu gerekir.

## Kaynak seçenekleri

Yerleşik mağazanın özel kodu `kiyi`. Bu kodu harici CSV veya WooCommerce ile aynı kurulumda kullanma.

### Yerel CSV

İzinli, UTF-8, virgülle ayrılmış bir dosya kullan. En fazla 8 MB ve tam olarak iki sütun kabul edilir. İlk satır `id,status` olmalıdır. `id` pozitif sipariş kimliği, `status` kaynak kodudur. Örneğin `1842,processing` test için biçim gösterimidir. Uygulama bu örneği kendisi oluşturmaz.

`AgentGate.bat`, WooCommerce seçilmemişse `.local/orders.csv` dosyasını bulur. Başka bir dosya seçmek için aynı PowerShell penceresinde aşağıdaki yolu kendi izinli dosyana göre ayarla.

```powershell
$env:AGENTGATE_ORDERS_FILE = "C:\veri\orders.csv"
.\AgentGate.bat
```

CSV bir anlık görüntüdür. Ekrandaki saat, dosyanın sorgulandığı zamanı gösterir. Dosyanın ne kadar güncel olduğundan veri sahibi sorumludur. Aynı kimlik iki kez bulunursa sonuç verilmez. Beklenmeyen durum kodu “Bilinmeyen durum” olarak döner.

### WooCommerce

İlk kurulumdan **önce** `AGENTGATE_STORE` için sabit ve benzersiz mağaza kodu belirle. `AGENTGATE_WOO_URL` mağazanın HTTPS ana adresi olmalı. `AGENTGATE_WOO_KEY` ve `AGENTGATE_WOO_SECRET` sunucu sırlarıdır. Bunları tarayıcıya, kod deposuna, komut satırı geçmişine veya hata kaydına yazma. Kullanıcı hesabının kaynak izinlerini en aza indir. Anahtar salt okunur olmalı. [WooCommerce kimlik doğrulama](https://developer.woocommerce.com/docs/apis/rest-api/authentication/) ve [sipariş kaynağı](https://developer.woocommerce.com/docs/apis/rest-api/v3/orders/) temel alınmıştır.

Yalnızca atanmış kimlik için tek bir GET çağrısı yapılır. Her uygulama süreci aynı anda en fazla dört mağaza çağrısı yapar. Mağaza 429 yanıtı verdiğinde veya üç bağlantı hatasından sonra yeni denemeler yaklaşık 30 saniye bekletilir. Sistem sağlığı ekranında bekleme bitişini görebilirsin. Yanıttaki kimlik eşleşmelidir. Sipariş numarası farklı olan mağazalar önce güvenilir bir eşleme sağlamalı. Bu sürüm URL yönlendirmesi izlemez. Otomatik yeniden deneme yok. Sorun halinde önce işlem ayrıntısını incele.

Yeni işletme için ayrı bir veritabanı belirle. Örneğin `AGENTGATE_DB=sqlite:///.local/store-two.db`. Aynı veritabanının mağaza kodunu değiştirme. Aynı kodu farklı işletmelerde tekrar kullanma.

## Model

`AgentGate-QAT.bat` yerel önbellekte uyumlu Gemma 4 QAT ağırlığı varsa onu seçebilir. Önce açık sunucuyu durdur. Farklı model profillerini tanımlamak ve MCP kullanmak için [entegrasyon adımlarına](INTEGRATION.md) bak.

Yerel başlatıcı mevcut llama.cpp ve GGUF dosyalarını bulursa modeli 127.0.0.1 üzerinde açar. Yüklü sunucuya dokunmaz. Model bulunamadığında yapılandırılmış sorgular çalışmaya devam eder.

| Ayar | İşlev |
|---|---|
| `AGENTGATE_LLAMA_SERVER` | Güvenilir llama-server çalıştırılabilir dosyasının tam yolu |
| `AGENTGATE_GGUF` | İzinli model ağırlıklarının tam yolu |
| `AGENTGATE_AUTOSTART_MODEL` | Otomatik başlatmayı kapatmak için 0 |
| `AGENTGATE_GPU_LAYERS` | Varsayılan 99. CPU için 0 |
| `AGENTGATE_MODEL_URL` | Varsayılan `http://127.0.0.1:8080/v1` |
| `AGENTGATE_MODEL_NAME` | İsteğe bağlı sabit model adı |
| `AGENTGATE_REMOTE_MODEL` | Harici HTTPS modeline görev metni gönderimi ancak `allowed` ile açılır. İşletme izni ve veri incelemesi gerekir |

Model ağırlıkları ve sunucu ikilisi dağıtıma dahil değildir. Pilot öncesi kullanılan ağırlığın lisansını ve davranışını bağımsız değerlendirin. Uygulamanın metin kontrolleri hassas bilgi ayıklama garantisi vermez.

## Yetki ve inceleme

Sadece destek rolü atanmış sipariş durumunu okuyabilir. Onay sorumlusu bekleyen talebi inceler. Denetçi bağımsız etiket ekleyebilir. Yönetici kullanıcı ve sınırları düzenler. Yönetici rolü tek başına sipariş sorgusu yetkisi vermez.

Varsayılan olarak aynı kullanıcı için 10 dakikada 12 farklı siparişte izleme, 18'de ikinci kişi onayı başlar. 20 farklı siparişten fazlası ve 60 istekten sonrası engellenir. Bu değerler başlangıç ayarıdır. İşletmenin gerçek çalışma düzenine göre **Politikalar** ekranından ayarla. Etki önizlemesi son yedi gündeki en yeni 1.000 kaydı değerlendirir. Yeni sürüm, açık işleri iptal eder. Önceki kural forma alınarak yeni sürüm olarak yayımlanabilir.

Bekleyen işlem beş dakika geçerlidir. Yönetici, işlem ayrıntısından belirli bir onay sorumlusu seçebilir. Onay sorumlusu ayrı hesaptan doğrular. Sonuçlanmış işi karara katılmamış bir denetçi veya başka bir onay sorumlusu etiketleyebilir. Destek çalışanı **Yenile** ve **İncele** üzerinden güncel sonucu kendisi getirir. Onay, veriyi otomatik teslim etmez. Ajan durdurma, yetki iptali ve politika değişikliği bekleyen işi geçersiz kılar.

## Geliştirici ve işletim belgeleri

- [0.4 test ödemesi ve veri sınırları](IYZICO.md)
- [0.2 sürüm notları, yükseltme ve veri envanteri](RELEASE-0.2.md)
- [Yönetim, Docker, PostgreSQL, OIDC ve kurtarma](OPERATIONS.md)
- [Harici ajan entegrasyonu ve testler](INTEGRATION.md)
- [Doğrulama ve sınırlamalar](VERIFICATION.md)
