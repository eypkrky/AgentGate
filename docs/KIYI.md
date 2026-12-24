# AgentGate 0.3 · Kıyı Kahve

Kıyı, aynı bilgisayarda sipariş alma, dükkândan teslim ve ajan denetimi için yerel mağazadır. İşletme hesabı, harici ödeme anahtarı veya WooCommerce gerektirmez. Altı kahve, başlangıç fiyatları ve her biri için 30 paket stok düzenlenebilir. Katalogdaki fiyatlar işletme kararı veya piyasa fiyatı sayılmaz. Gerçek satışa geçmeden önce ürünleri, adetleri ve fiyatları doğrula.

## Beş dakikada ilk sipariş

1. `Magaza.bat` dosyasını aç. İlk kullanımda 3–48 karakterlik, küçük İngilizce harf ve rakamlardan oluşan yönetici adı ile en az 12 karakterlik benzersiz parola belirle. Yazarken parolayı göremezsin. Terminali açık tut.
2. [Kıyı Kahve](http://127.0.0.1:8765/shop/) sayfasında bir kahve seç. **Sepete ekle** ve **Siparişi onayla** ile sipariş ver. Tutarı sunucu güncel fiyatlarla kontrol eder. Gerçek kart işlemi yapılmaz.
3. **Özel takip kodunu** sakla. Aynı sekmede son sipariş hatırlanır. Yeni bir sipariş vermeden önce öncekinin kodunu kaydet. Başka bir sekmede **Siparişim** bölümüne bu kodu gir. Başkasının kodu görmesi siparişe erişim sağlar. Ürün hazırlanmaya başlamadan önce müşteri iptal edebilir.
4. Ayrı sekmede [AgentGate yönetimine](http://127.0.0.1:8765/) gir. **Mağaza → Yönet → Hazırlamaya başla** ve **Teslime hazır** adımlarını uygula. Müşteri sekmesinde **Durumu yenile** işlemini dene.
5. Teslim sırasında yalnızca kısa teslim kodunu iste. Müşteri tam takip kodunu görevliye vermemeli. Ödemeyi gerçekten aldıktan sonra teslim kodunu yaz, **Ödemeyi tahsil ettim** kutusunu işaretle ve teslimatı kaydet. Sistemdeki tahsilat bu manuel teyidi ifade eder. Banka mutabakatı veya fiş düzenleme hizmeti bulunmaz.

## Ajanla kontrol

1. **Kullanıcılar** üzerinden bir destek çalışanı davet et. **Ajanlar** ekranında bu çalışana bağlı bir ajan oluştur.
2. **Mağaza** bölümünde siparişin yanındaki **Destek ata** ile kullanıcıyı ve süreyi seç. Kapanmış siparişleri bulmak için **Tümü** filtresini kullan. Bir görev yalnızca bir siparişe ve çalışana bağlıdır.
3. Gizli pencerede yönetim adresini aç. **Davet kodum var** üzerinden destek hesabını etkinleştir. Formu boş bırakarak durumu al. Daha sonra “Bu sipariş hangi aşamada?” komutunu dene. Gerçek yerel modelin yüklenmesi biraz sürebilir.
4. Ajan yalnızca atanmış sipariş kimliği, durum, kaynak ve kontrol zamanı alır. Tutarlar, sepet, takip ve teslim kodları araç yanıtında yer almaz. Model sipariş kimliği belirleyemez ve sipariş veremez.
5. **İşlemler → İncele** ekranında karar gerekçesini, o andaki politika sınırlarını ve hareketleri kontrol et. Denetim için ayrı bir onay sorumlusu ve denetçi oluşturabilirsin.

**İkinci onay denemesi** · Ayrı deneme kurulumunda politika eşiklerini sırasıyla 1, 2, 4 ve 12 olarak önizle. Yayımlamak bekleyen işleri iptal eder. Aynı destek çalışanına iki farklı sipariş ata ve ilkini sorgula. İkinci farklı siparişi on dakika içinde sorguladığında onay beklenir. Yönetici bir onay sorumlusu atayabilir. Onaylayan kişi doğruladıktan sonra çalışan **İşlemler → İncele → Güncel durumu getir** ile son durumu alır. Beş dakika geçer veya yetki kaldırılırsa sorgu yeniden açılmalıdır. Eski kuralları sürüm geçmişinden forma alıp yeniden yayımla.

## İşletme kontrolleri

- **Mağaza** ürün ekleme, fiyat, gramaj, kavrum, ambalaj, görünürlük, stok ve sipariş yönetimi sağlar. Para birimi TL, kayıt birimi kuruştur. Bir sipariş en çok 24 paket ve bir üründen en çok 12 paket içerebilir.
- Gönderim sırasında bağlantı kesilirse aynı sekmede **Sonucu kontrol et** ile aynı işlemi doğrula. Yeni bir sipariş başlatma. Sepet açıldıktan sonra stok veya ürün güncellendiğinde sepet yeniden onaylanır.
- **Yeni siparişleri durdur** satış kabulünü kapatır. Mevcut siparişlerin teslimi ve takibi sürer. **Bağlantı → Tüm sorguları durdur** ajan taleplerini durdurur. İki kontrol bağımsızdır.
- **Analiz** bölümündeki dağılımlar çalışan ve ajan bazında filtrelenebilir. 24 saatlik veya yedi günlük görünüm Türkiye saatine göredir. **Bildirimler** son yedi günün en yeni 50 uyarısını gösterir. Okundu işareti kullanıcıya özeldir. Panel görünürken beş saniyelik sorgularla güncellenir. Etkileşim sırasında formu bozmamak için yenileme ertelenebilir. Dış bildirim gönderilmez.
- Kişisel hacim karşılaştırması önceki yedi günde en fazla 1.000 çağrı ve en az altı etkin on dakikalık dönemi kullanır. Son on dakikadaki toplam en az sekiz ve olağan ortancanın en az üç katıysa inceleme sinyali üretir. Bu sinyal yalnızca bilgi verir.
- **Raporlar** günlük karar, sonuç ve etiket özetlerini indirir. Türkiye saatiyle 00.06 sonrasında uygulama çalışırken oluşturulur. Yeniden açılışta son yedi günlük eksikler tamamlanır. Son 30 rapor listelenir. Günlük rapor o andaki etiketlerin görüntüsüdür.
- **Magaza-Yedekle.bat** doğrulanmış yerel SQLite kopyasını `.local/backups` altına yazar. Konum şifreli değildir. Yedeği kimsenin erişemeyeceği güvenilir depolamada tut. [Kurtarma adımları](OPERATIONS.md) ayrı hedef dosya gerektirir. Geri dönüşte hem satış hem sorgu alımı durur. Sipariş ve tahsilat kayıtlarını kontrol ettikten sonra ayrı ayrı aç.
- Sipariş ve ürün geçmişi kalıcıdır. Oturum bakım komutu siparişleri silmez. İzleme kodu kaybolduğunda doğrulanmamış birine yeniden verilmez. Teslim edilemeyen açık siparişleri sorumlu kişi mağazadan iptal edebilir.

## Test ödemesi ve prova

**Iyzico-Test.bat** yalnızca iyzico test hesabını kullanır. Ayrı dosya, kullanıcı ve stok açılır. **Odeme-Kontrol.bat** çevrimdışı çalışır. [Test ödeme kılavuzu](IYZICO.md) gerekli ayarları açıklar.

**Pilot-Kontrol.bat** geçici bir mağazada 16 sipariş oluşturur. Dört farklı destek hesabı beşer kez oturum açar. Her oturumdaki altı talebin dördü kendi siparişlerine, ikisi bir başka çalışanın görevlerine yöneliktir. İkinci onay ve etiketleme farklı test hesaplarıyla otomatik yapılır. Taşınan yedekte ürünler, siparişler, durum geçmişi ve işlemler karşılaştırılır. Eski oturum, atamalar ve ajanlar kapalı olmalıdır. Program geçici dosyaları kapatıp temizler.

`requirements-ml.txt` kuruluysa son beş oturumda üç yöntem için inceleme sıralaması da gösterilir. Rol ve oturumlar gerçek çalışan kullanımını temsil etmez. Etiketler senaryodan gelir. Modellerin ürettiği sıralama erişim kararını değiştirmez.

## Kurulum sınırı

Kıyı için ayrılmış mağaza kimliği `kiyi`, varsayılan dosya `.local/kiyi.db`. Eski çalışma alanı ve CSV ayrı tutulur. Üretim verisi, örnek sipariş ve test hesapları aktarılmaz. Diğer bilgisayarda Python 3.11 ile önce `Kurulum.bat` çalıştır. Etkin bir sanal ortam, model ağırlıkları veya kişisel ayarlar kaynak paketine konmaz.

Yalnızca yerel kullanım için tasarlanan bu sürümü doğrudan internete yönlendirme. Sipariş vermek için müşteri girişi yoktur. Halka açık satış öncesinde müşteri doğrulama, sahte sipariş ve stok rezervasyonu yönetimi, ödeme, sipariş saklama süreleri, bağımsız inceleme, veri koruma ve işletme süreçleri ayrıca belirlenmeli.
