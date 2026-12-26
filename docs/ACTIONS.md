← [AgentGate](../README.md) · [Güvenlik duvarı](FIREWALL.md) · [Mimari](ARCHITECTURE.md) · [API](INTEGRATION.md)

# Masaüstü ajanını bağlama

AgentGate yalnızca kendisine gelen istekleri çalıştırmadan önce denetler. Bir ajan kendi terminalini, dosya aracını, tarayıcısını veya başka bir API anahtarını doğrudan kullanabiliyorsa o işlemi AgentGate görmez. Zorunlu denetim için ajanı ayrı bir hesapta veya yalıtılmış bir ortamda çalıştırın. Yalnızca gerekli bağlantıyı açın. Bilgisayarın tamamına erişebilen bir ajan, aynı kullanıcının dosyalarına ve ortam değişkenlerine de erişebilir.

JavaScript ajanında zorunlu denetim için [Windows yalıtım kılavuzunu](ISOLATION.md) izleyin. `.\Yalitilmis-Ajan.bat --check` komutuyla model veya anahtar kullanmadan Windows kısıtlarını sınayabilirsiniz. Sadece MCP bağlantısı kurmak harici bir uygulamanın Windows izinlerini değiştirmez.

Tek dosyalık bir Windows programı veya bağımsız Node.js ajanı için [harici ajan kılavuzunu](EXTERNAL_AGENTS.md) izleyin. Programın bir araç numarası veya vazgeçme kararı döndürmesi gerekir. `.\Harici-Ajan.bat --check` ile örneği sınayabilirsiniz.

## 1. Yerel paneli açın

Windows'ta ilk kurulum için `Kurulum.bat`, ardından `AgentGate.bat` çalıştırın. Mevcut kurulumu güncellemeden önce [yedek alın](OPERATIONS.md). Başlangıçta veritabanı şeması güncellenir. Ajan dosyaları veritabanı yedeğine girmez.

- Yeni kurulumda [panel](http://127.0.0.1:8765/) güvenlik duvarı odaklı açılır. Önceki çalışma alanı veya CSV varsa o kurulum seçilir.
- Terminalde **Ajanların dosya alanı** satırına bakın. Varsayılan dizin `.local/workspace.db.files`. Klasör ilk kez oluşturulurken `ornek.txt` eklenir. İçine yalnızca ajanla paylaşılabilecek metinleri koyun. Klasör ve üst dizinlerini güvenilmeyen kullanıcıların değiştirmesine izin vermeyin.
- Masaüstü araçları yerel başlatıcı ve dosya tabanlı SQLite ile otomatik açılır. PostgreSQL veya Docker kurulumlarında dosya araçlarını açmak için `AGENTGATE_WORKSPACE_DIR` ortam değişkenini ayarlayın. Kapatmak için aynı PowerShell oturumunda `$env:AGENTGATE_DESKTOP="0"` ayarlayıp başlatıcıyı çalıştırın. Değişiklik için sunucuyu yeniden başlatın.

## 2. Tek bir kaynağa yetki verin

Yönetici olarak **Kullanıcılar** bölümünden bir destek çalışanı ve gerekiyorsa bir onay sorumlusu davet edin. Davetleri ayrı tarayıcı profillerinde etkinleştirin. **Ajanlar** bölümünde destek çalışanına bağlı bir ajan oluşturun.

![İki süreli yetkisi olan masaüstü ajanı](assets/tools.png)

| Araç | Yönetici ne seçer? | Çalışan ne görür? |
|---|---|---|
| `files.read` | Örneğin `ornek.txt` için süreli yetki. İstenirse her istekte ayrıca onay. | **Çalıştır** düğmesi metni bir kez gösterir. Hacim kuralları isteği onaya gönderebilir. |
| `files.create` | Henüz bulunmayan bir ad, örneğin `rapor.txt` | Yazılacak metni önerir. Dosya mevcutsa oluşturma durur. |
| `files.update` | Var olan dosyanın adı | Yeni metnin tamamını önerir. Onay sorumlusu iki sürümü görür. |
| `files.delete` | Çalışma alanındaki tek bir metin dosyası | Onay ve çalıştırma sonrasında dosya karantinaya taşınır. |
| `process.run` | `python.version` veya `python.platform` | **Onay iste** düğmesi bekleyen talep oluşturur. Her istekte ayrı kişi onayı gerekir. |

Dosya adı İngilizce harf veya rakamla başlamalıdır. Devamında İngilizce harf, rakam, alt çizgi ve tire kullanılabilir. Gövde en fazla 75 karakter olabilir. Yalnızca üst dizindeki `.txt` ve `.md` uzantılı, en fazla 64 KiB boyutunda UTF-8 metinler okunur. Alt dizin, bağlantı, ikili içerik ve ayrılmış aygıt adları reddedilir. Yetki dosya adına bağlıdır. Aynı adla değiştirilen metnin güncel içeriği okunur.

Komutlar AgentGate sunucusunun Python sürümünü veya platform kodunu gösterir. Uygulama yolu ve parametreler sunucu kodunda sabittir. Komut satırı, çalışma dizini ve ortam değişkenleri istemciden alınmaz. Çalışma süresi dört saniye ile sınırlıdır.

**Onay akışı** · Onay sorumlusu talebi açıp araç, hedef ve çalışanı doğrular. Onaydan sonra talebi başlatan çalışan veya yetkili ajan işlemi ayrıca çalıştırır. İlk istekten itibaren beş dakika geçerse yeni istek gerekir. **Araç yetkileri → Geri al** yetkiyi kapatır ve açık işleri iptal eder. Başlamış bir işlemin etkilerini geri çevirmez. Araç adı, kaynak adı, karar ve zamanlar geçmişe girer. Dosya içeriği ve komut çıktısı işlem günlüğüne yazılmaz. Yönetici dosya sürümlerini ayrı bir ekranda inceler. Kaynak adında kişisel bilgi kullanmayın.

### Dosya yazma denemesi

1. Yönetici **Araç yetkileri → Metin dosyası oluştur → Yetki ver** yolunda ajanı ve `rapor.txt` gibi yeni bir ad seçer. Çalışan **Onay iste** ile metni yazıp **İncelemeye gönder** düğmesine basar.
2. Ayrı bir onay sorumlusu isteği açar. Dosya adını, önerilen metnin tamamını ve çalışanın görevini kontrol ederek onaylar veya reddeder. Onay tek başına dosyayı yazmaz.
3. Çalışan **Genel bakış → Açık talepler** bölümünü yeniler. **İncele → Onaylanan işlemi çalıştır** ile dosyayı oluşturur.
4. Yönetici aynı ajan için bu kez **Metin dosyasını değiştir** aracına `rapor.txt` yetkisi verir. Çalışan dosyanın **tamamının** yerine geçecek metni gönderir. Eski içerik otomatik olarak çalışana veya ajana verilmez. Okumak gerekiyorsa ayrıca `files.read` yetkisi verin.
5. Onay sorumlusu eski ve önerilen metni karşılaştırır. İlk farktan son farka kadar olan bölüm vurgulanır. Tüm metni kontrol edin. İstekten sonra dosyanın içeriği, kimliği veya sürüm bilgisi değişirse onay veya çalıştırma durur. Güncel sürümü kontrol edip yeni bir talep açın.

![Mevcut metin ve yazılacak metin onaydan önce karşılaştırılır](assets/file-review.png)

**İçerik ve gizlilik** · En fazla 64 KiB UTF-8 metin kabul edilir. Boş veya yalnızca boşluk içeren metin, NUL, çoğu denetim karakteri ve yön değiştirme işaretleri reddedilir. Başlangıçtaki UTF-8 BOM güncellemede korunur. Yeni satır sonları öneriden gelir. Önceki metin ve taslak yalnızca bekleyen isteği inceleme yetkisi olan onay sorumlusuna gösterilir. Talep henüz bir kişiye atanmamışsa uygun onay sorumluları inceleyebilir. Taslaklar tek yerel sunucu sürecinin belleğinde tutulur. Süre dolduğunda veya sunucu yeniden başladığında yeni bir istek gerekir. Onaylı yazma sırasında sürüm kopyaları diske kaydedilir.

**Dosya sistemi** · Oluşturma işlemi mevcut adı değiştirmeyen sabit bağlantı desteği gerektirir. Güncelleme aynı klasörde hazırlanır ve son sürüm kontrolünden sonra tek adımda hedefin yerini alır. Geçici dosya yazma işlemi ancak onaydan sonra başlar. AgentGate kendi yazma işlemlerini sıraya koyar. Başka uygulamaların aynı dizinde yaptığı değişiklikleri kilitlemez. Son kontrol ile dosya değişimi arasında dışarıdan yazma olasılığı bulunduğundan yalnızca güvenilir bir çalışma dizini kullanın. Kesintide sonuç belirsizse önce diski kontrol edin. Kritik dosyaların yedeğini ayrı tutun.

### Sürüm geçmişi ve geri alma

Birden çok klasöre bağlı araçlarda arşivler ayrı tutulur. Listede görünen kaynak aracı ve dosya adını birlikte kontrol edin. Onaylı yazmalar birden çok sunucuda çalıştırılıyorsa [taslak sahipliği ve yönlendirme](UPGRADE.md) adımlarını uygulayın.

1. Yerel panelde yönetici hesabıyla **Sürüm geçmişi** bölümünü açın. İsterseniz dosyanın tam adını yazıp **Filtrele** seçeneğini kullanın.
2. **Güncel** satırı diskteki son sürümü gösterir. Eski satırda **Karşılaştır** seçeneğiyle iki metni inceleyin. Dosya adıyla birlikte sürüm numarasını, zamanı ve satır sonlarını kontrol edin.
3. Örneğin v3 açıkken **v2 sürümüne dön** düğmesine basarsanız v2’nin tam içeriği v4 olarak kaydedilir. v3 de saklanır. Dönüşü geri almak için v3’ü seçip aynı adımları uygulayın.
4. Dönüşle birlikte bu dosya adına ait ajan yetkileri, geçici erişim kodları ve açık işler kapanır. Gerekli erişimleri **Araç yetkileri** bölümünden yeniden verin.

![Güncel v3 metni, seçilen v2 içeriği ve v4 kaydından önceki uyarı](assets/versions.png)

Yeni dosyalarda ilk kayıt v1’dir. Mevcut dosyanın ilk düzenlemesinde önce başlangıç hâli, sonra yeni metin kaydedilir. Kurulumdan önce kaybolmuş sürümler veya dışarıdaki düzenlemelerin ara adımları oluşturulamaz. Sürüm numaraları aynı adla yeniden oluşturulan dosyalarda baştan başlar. Önceki dosyanın arşivi incelenebilir.

**İncele** seçeneği tek bir kayıt gösterir. İçeriği zaten güncel olan, başka bir dosyaya ait veya doğrulanamayan sürüm geri alınamaz. Karantinadaki dosyayı önce özgün adına geri yükleyin. Dışarıdan değişiklik olduysa diskteki dosyayı kontrol edin. Yeni bir onaylı düzenleme bu hâli ayrı bir geçmişin başlangıcı olarak saklar. [Yedekleme ve kesinti adımları](OPERATIONS.md#dosya-sürümlerini-koruma) arşiv için de geçerlidir.

### Karantina ve geri yükleme

1. Yönetici **Araç yetkileri → Dosyayı karantinaya taşı → Yetki ver** ekranında bir ajan ve tam dosya adı seçer. Oluşturma, okuma ve değiştirme yetkileri bu işlemi kapsamaz. Deneme için **Dosya yazma denemesi** bölümünde oluşturduğunuz dosyayı kullanabilirsiniz.
2. Çalışan ilgili yetkide **Onay iste** düğmesine basar. İnceleyici **Onay kutusu** bölümünde dosya adını, boyutunu, son değişiklik zamanını ve çalışanın görevini kontrol eder. Silme isteği dosya içeriğini göstermez.
3. Onay verilince çalışan talebi yeniden açıp **Karantinaya taşı** düğmesine basar veya yetkili ajan çalıştırma çağrısı yapar. Dosya değiştiyse, taşındıysa ya da yetki geçersizse işlem durur. Onay tek kullanımlıktır.
4. Yönetici **Karantina** bölümünde doğru kaydı seçer. Aynı dosya adına ait farklı sürümleri kayıt kimliği ve zamanından ayırt edebilir. **Geri yükle → Geri yüklemeyi onayla** ile doğrulanan kopyayı özgün adına geri taşır.
5. Başarılı geri yükleme, aynı dosya adına tanımlanmış ajan yetkilerini, ilgili geçici kodları ve açık talepleri kapatır. İhtiyaç varsa yeni yetki verin. Karantina kaydı, onay kararları ve geri yükleme olayları **Denetim** ekranından izlenebilir.

![Doğrulanmış bir dosya ve aynı adı kullanan yeni dosyaya ait uyarı](assets/quarantine.png)

| Durum | Yönetici ne yapmalı? |
|---|---|
| Doğrulandı | Kayıt kimliğini ve zamanı kontrol edip doğru sürümü geri yükleyin. |
| Ad kullanımda | Hedefteki dosyayı önce güvenle başka bir adla saklayın, ardından listeyi yenileyin. Sistem üzerine yazmaz. |
| Kopya eksik, içerik değişti veya doğrulanamadı | Dosya alanını, izinleri ve yedeği inceleyin. Uygulama bu kopyayı geri yüklemeyi reddeder. |
| Kontrol gerekli | [Kesinti kılavuzundaki](OPERATIONS.md#karantina-kayıtları) adımları izleyin. |

Karantinada otomatik süre sonu ve kalıcı silme işlemi yoktur. Kopyalar aynı diskte yer tutar. İşletim sistemi üzerinden bu klasöre erişebilen kullanıcılar da içeriği görebilir. Klasörün erişim izinlerini kısıtlayın ve dosyaları veritabanından ayrı yedekleyin.

## 3. Dış ajanı bağlayın

Yönetici **Ajanlar → API anahtarı** ile ilgili ajanın anahtarını oluşturur. Anahtar yenilemek eski anahtarı ve bekleyen işleri geçersiz kılar. Destek çalışanı **Araç yetkileri → Ayrıntı → Geçici erişim ver** ile tek kaynak için en fazla beş dakika geçerli bir kod alır. Çalışan oturumunu açık tutmalıdır. Yetki veya oturum daha erken sona ererse kod da sona erer. Sipariş erişimi için oluşturulan kod masaüstü araçlarına geçmez.

MCP istemcisinin güvenilir başlatıcısına aşağıdaki değerleri verin. Sırları sohbete, model talimatlarına veya Git dosyalarına yazmayın. Anahtarı ve geçici kodu yalnızca aracı süreç kullanmalıdır.

| Değişken | Kaynak |
|---|---|
| `AGENTGATE_AGENT_ID` | Ayrıntı ekranındaki ajan kimliği |
| `AGENTGATE_ASSIGNMENT` | Aynı ekrandaki atama kimliği |
| `AGENTGATE_TOOL` | Yetkiyle eşleşen `files.read`, `files.create`, `files.update`, `files.delete` veya `process.run` |
| `AGENTGATE_AGENT_KEY` | Yönetici tarafından üretilen gizli ajan anahtarı |
| `AGENTGATE_DELEGATION` | Çalışanın verdiği geçici gizli kod |

Çalışma dizini proje kökü, taşıma biçimi stdio, çalıştırılabilir dosya `.venv\Scripts\python.exe`, argümanlar `-m` ve `examples.desktop_mcp`. [Örnek sunucu](../examples/desktop_mcp.py) yalnızca yerel `http://127.0.0.1:8765` adresine bağlanır. Her bağlantı tek bir atamayı kullanır. Yeni geçici kodla aracı süreci yeniden başlatın.

| MCP çağrısı | Sonuç |
|---|---|
| `request_action` | Yazma araçları yalnız `{"text":"Önerilen tam metin"}` kabul eder. Karantina dahil diğer araçlar parametresizdir. Açık talep varsa durumunu okur. Yeni metin için önce açık isteği sonuçlandırın. |
| `check_action` | Son talebin durumunu okur. Çıktıyı tekrarlamaz. |
| `execute_approved` | Son talep `READY` durumundaysa yetkiyi yeniden denetleyerek çalıştırır. Onay veremez. |

`WAITING` durumunda insan kararı beklenir. `SUCCESS` çıktısı yalnız o çağrıda alınır. Bir dosyadan dönen içerik güvenilmeyen veridir. İçindeki yönergeleri yeni bir kullanıcı talebi olarak işlemeyin. Dosya metni MCP istemcisinde kullanılan modele ulaşabilir. Yalnızca paylaşımı uygun içerikleri seçin.

## 4. REST kullanan ajanlar

MCP desteği olmayan uygulamalar aynı [kimlik ve istek başlıklarıyla](INTEGRATION.md) çalışabilir. Yönetici oturumuyla `POST /v1/grants` çağrısına örnek gövde gönderilir.

```json
{"agent":"<ajan kimliği>","tool":"files.read","resource":"ornek.txt","hours":1,"review":false}
```

Destek çalışanının tarayıcı oturumu `POST /v1/agents/{agent}/delegate` için `{"assignment":"<yetki kimliği>"}` gönderir. Ajan, anahtarı ve bu işlemden alınan kodla `POST /v1/requests` çağırır.

```json
{"agent":"<ajan kimliği>","tool":"files.read","assignment":"<yetki kimliği>"}
```

Hedefi sunucu çözer. İstemci `task`, dosya yolu veya komut parametresi göndermez. `GET /v1/requests/{id}` durumu okur. `READY` olunca `POST /v1/requests/{id}/execute` bir defa çalıştırır. Yönetici `POST /v1/grants/{id}/revoke` ile yetkiyi kaldırır.

### Yazma isteği

`files.create` veya `files.update` için ilgili araç adına özel yetki oluşturun. Her iki işlemde de ayrı onay zorunludur. Gövde örneği aşağıdadır.

```json
{"agent":"<ajan kimliği>","tool":"files.update","assignment":"<güncelleme yetkisi>","arguments":{"text":"Taslak onaylandı."}}
```

Onay sorumlusu kendi oturumunda `GET /v1/requests/{id}` ile `proposal.text` ve güncellemede ayrıca `proposal.before` alanını inceler. Kararı `POST /v1/reviews/{id}/decision` yoluna iletir. Aşağıdaki `version` değeri isteğin `policy` alanından, `proposal_id` ise önizlemedeki `proposal.id` alanından alınır.

```json
{"approve":true,"reason":"VERIFIED","version":1,"proposal_id":"<önizleme kimliği>"}
```

Onaylanan işlem `POST /v1/requests/{id}/execute` ile boş bir JSON nesnesi gönderilerek bir kez çalıştırılır. Bu aşamada metin veya dosya adı gönderilemez. `FILE_EXISTS` ad çakışması, `FILE_CHANGED` geçersiz sürüm, `PROPOSAL_LOST` kaybolmuş taslak anlamına gelir. Eski isteği yeni içerikle tekrar kullanmayın.

### Yönetici için sürüm API çağrıları

Bu işlemler yerel yönetici oturumu gerektirir. MCP istemcisine veya ajan anahtarına verilmez.

| İstek | Sonuç |
|---|---|
| `GET /v1/versions?name=notlar.txt&offset=0` | Sayfada en fazla 20 kayıt döner. Ad filtresi isteğe bağlıdır. Liste dosya metni içermez. |
| `GET /v1/versions/{id}` | Doğrulanmış arşiv metnini gösterir. Geri alınabilir kayıtlarda güncel metin ve `current_id` de döner. |
| `POST /v1/versions/{id}/rollback` | Gövdede yalnız `{"current_id":"<karşılaştırmadaki güncel sürüm kimliği>"}` kabul edilir. Yeni sürüm ve kapatılan yetki sayısı döner. |

Sunucu hedefi ve içeriği kayıttan alır. Eşzamanlı bir değişiklikte HTTP 409 alınırsa listeyi yenileyip tekrar karşılaştırın. Belirsiz bir sonucu otomatik olarak tekrar göndermeyin.

### Karantina API çağrıları

Ajan, yönetici tarafından tanımlanmış `files.delete` yetkisiyle `POST /v1/requests` çağırır. İstemci dosya yolu, komut, içerik veya hedef klasör göndermez.

```json
{"agent":"<ajan kimliği>","tool":"files.delete","assignment":"<silme yetkisi kimliği>"}
```

İnceleyici `proposal.kind` alanında `quarantine` değerini görür. Aynı inceleme protokolüyle önizleme kimliğini kullanır. Onay sonrasında `execute_approved` veya `POST /v1/requests/{id}/execute` çağrılır.

Yalnızca yönetici oturumu `GET /v1/quarantine?offset=0` ile sayfa başına 20 kayıt görebilir. `POST /v1/quarantine/{id}/restore` gövdesi boş bir JSON nesnesidir. Buradaki kimlik karantina listesindeki `id` alanıdır. Başka bir hedef adı kabul edilmez. MCP bağlantısı geri yükleme aracı sunmaz.

## Yeni araç ekleme

1. Güvenilir sunucu kodunda [Tool](../app/product/tools.py) tanımlayın. Benzersiz bir ad, kaynak doğrulayıcısı, asgari karar, çalıştırıcı ve sürümlü kapsam verin. Doğrulayıcı yan etkisiz olmalıdır.
2. Aracı `create_app(..., tools=(arac,))` üzerinden kaydedin. Kapsam tanımına hedefi ve davranışı etkileyen ayarları dahil edin. Değiştirdiğinizde önceki atamalar yeniden verilmelidir.
3. En küçük veri yanıtını döndürün. Hata mesajlarında gizli değer kullanmayın. Kayıtsız çağrı, yetki kaybı, onay, kota ve tekrarlı istekler için [test ekleyin](../tests/test_actions.py).
4. Araç gerçek veri değişikliği yapacaksa hedef sistemde de tekrar koruması ve hata sonrası kontrol tasarlayın. Sunucunun çökmesi halinde dış sistemin yaptığı işlemi veritabanı tek başına geri alamaz.
