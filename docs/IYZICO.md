# Kıyı Kahve · iyzico test ödemesi

| Açılacak dosya | Amaç | Gerekenler |
|---|---|---|
| `Magaza.bat` | Ana mağaza, dükkânda ödeme kaydı | Kendi yerel yönetici hesabın |
| `Odeme-Kontrol.bat` | İmzalı örnek yanıtlarla çevrimdışı ödeme kontrolleri | Kurulu proje. Dış bağlantı kurulmaz |
| `Iyzico-Test.bat` | iyzico’nun barındırdığı test sayfasındaki işlemi sorgulama | İki test anahtarı ve denetimindeki HTTPS dönüş adresi |
| `Pilot-Kontrol.bat` | Yetki, stok ve yedek provası | Kurulu proje. Geçici mağazayı kendisi oluşturur |

Kart numarası ve güvenlik kodu Kıyı Kahve ekranına, terminale veya sohbete yazılmaz. Test için yalnızca iyzico’nun yayımladığı test kartlarını iyzico’nun test ekranında kullan. Bu sürümde canlı ödeme adresi, gerçek para tahsilatı ve banka iadesi yoktur.

## Test hesabını bağlama

1. Normal mağaza çalışıyorsa terminalinde Ctrl+C ile durdur. Aynı bilgisayarda iki başlatıcı da 8765 bağlantı noktasını kullanır.
2. [iyzico sandbox kılavuzundaki](https://docs.iyzico.com/on-hazirliklar/sandbox) test hesabını kullan. Test panelinde **Ayarlar → Firma Ayarları** bölümünden API ve gizli anahtara erişebilirsin. İkisinin de `sandbox-` ile başladığını doğrula.
3. [iyzico’nun form başlatma şartlarına](https://docs.iyzico.com/en/payment-methods/checkoutform/cf-implementation/cf-initialize) uygun, geçerli sertifikalı bir HTTPS alan adı hazır olmalı. Yalnızca sana ait veya kullanmaya yetkili olduğun adresi kullan. Dönüş yolunu aşağıda belirtilen şekilde önceden bağla. Başlatıcı sertifika, tünel veya güvenlik duvarı kuralı oluşturmaz.
4. **Iyzico-Test.bat** dosyasını aç. Terminalde önce `https://` ile başlayan alan adını yol eklemeden, ardından iki test anahtarını gir. Anahtarlar yazarken görünmez. Uygulama bunları dosyaya kaydetmez. İsteğe bağlı süreç değişkenleri `IYZICO_TEST_ORIGIN`, `IYZICO_TEST_KEY`, `IYZICO_TEST_SECRET`. Bunları koda, komut geçmişine veya paylaşılan ayar dosyasına yazma.
5. İlk açılışta test mağazası için ayrı bir yönetici hesabı oluştur. Bu ekranda kurulum istenmesi normaldir. [Mağazada](http://127.0.0.1:8765/shop/) **TEST ORTAMI** ibaresini kontrol et. Sepete bir ürün ekle, **Test siparişi oluştur** düğmesini kullan. Takip kodunu sakla.
6. **iyzico test ekranını aç** yeni sekmede ödeme formunu açar. Formun alan adını doğrula. Dönüşten sonra Kıyı sekmesinde **Durumu yenile** ile sunucudan güncel sonucu iste. Bekleyen bir işlemi kontrol etmek için yeni sipariş oluşturma.
7. Ödeme doğrulanınca [yönetim](http://127.0.0.1:8765/) ekranında **Mağaza → Yönet** ile hazırlık ve teslim adımlarını dene. Teslim kodu gerekir. Ödeme tekrar istenmez. Test siparişleri gerçek satış veya teslimat olarak kullanılmaz.

## Yalnızca dönüş yolunu bağlama

- Test alan adına gelen `POST /v1/shop/iyzico/callback` isteğini aynı yolu koruyarak `http://127.0.0.1:8765` adresindeki test sunucusuna ilet. İç isteğin `Host` değeri `127.0.0.1:8765` olmalı. Form gövdesi, içerik türü ve gerçek içerik uzunluğu korunmalı. İstek formu en fazla 8 KiB olabilir.
- Sadece belirtilen POST yoluna izin ver. Diğer yolları dışarıya açma. Gövdeyi ve ödeme bağlantısını günlüklerde tutma. Uç noktaya müşteri oturumu ya da yönetici çerezi gerekmez. Uygulama yalnızca alan adının biçimini denetler. Alan adı sahipliği, sertifika ve dış erişim ayrıca doğrulanır.
- [Form sonucu](https://docs.iyzico.com/en/payment-methods/checkoutform/cf-implementation/cf-retrieve) için token ile sunucudan ayrıca sorgu yapılır. Tarayıcıdan gelen başarı bilgisi siparişi açmaz. Dönüş sekmesi kapanırsa takip koduyla **Durumu yenile** aynı sorguyu tetikler. Tekrar denemek için beş saniye bekle.

## Doğrulama ve arıza davranışı

İstekler yalnızca `https://sandbox-api.iyzipay.com` adresine [IYZWSv2](https://docs.iyzico.com/en/getting-started/preliminaries/authentication/hmacsha256-auth) ile gönderilir. Form açılışı ve sonuçta [yanıt imzası](https://docs.iyzico.com/en/advanced/response-signature-validation) kontrol edilir. Test alıcısı ve adresi sabit örneklerdir. Gönderilen sepet satırlarında sıra numarası, genel ürün tanımı ve satır tutarı vardır. Mağazanın takip kodu, ürün başlığı ve çalışan bilgileri iletilmez.

- Aynı takip koduyla aynı siparişi yeniden göndermek ikinci bir ödeme formu oluşturmaz. Ödeme onayı gelene kadar hazırlama ve teslim kapalıdır.
- Sunucu işlem kimliği, sepet, oturum anahtarı, TRY, iki tutar, imza, ödeme başarısı ve sağlayıcı onayını kontrol eder. Bir ödeme kimliği iki siparişe kullanılamaz.
- Form açılamazsa veya imzalı kesin başarısızlık gelirse stok serbest bırakılır. Sonuç şüpheliyse ya da bağlantı kesilirse sipariş bekler. 30 dakika sonunda uygulama açılışında veya dakikalık kontrolde rezervasyon çözülür. Geç dönüş otomatik teslim başlatmaz. Test paneliyle yerel sonuç farklıysa siparişi teslim etme.
- Test mağazası `.local/kiyi-sandbox.db` içinde kalır. Ana mağaza `.local/kiyi.db` dosyasını kullanır. Ödeme bağlantısı ve token bekleme sırasında test veritabanında yer alır. İşlem kapandığında alanlar temizlenir. Dosyalar ve eski yedekler özel tutulmalıdır. Test yedeğinden geri dönüş açık ödemeleri kapatır ve stoklarını geri verir.
- Ana mağaza yedeği test veritabanını kapsamaz. Test ortamından çıkmak için Ctrl+C kullan ve **Magaza.bat** ile normal mağazayı başlat.
