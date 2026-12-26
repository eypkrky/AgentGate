# İşletim kılavuzu

## Ortamlar

Her işletme için ayrı veritabanı, ayrı sırlar ve ayrı kurulum kullan. Test ortamının mağaza anahtarı, gerçek kullanıcısı ve model geçmişi canlı ortama taşınmamalı. Kurulumun işletmedeki veri kaynaklarına doğrudan erişebilen eski ajanlarını ayrıca incele. AgentGate yalnızca üzerinden geçen çağrıları kontrol eder.

## Yerel profil

Yerel çalışma alanı veritabanı `.local/workspace.db` dosyasında tutulur. PostgreSQL veya Docker kurulumunda dosya araçlarını etkinleştirmek için `AGENTGATE_WORKSPACE_DIR` ortam değişkenini ayarlayın. Raporlama saat dilimi `AGENTGATE_TZ` ile değiştirilebilir (varsayılan `UTC+03:00`).

Saat değişimi uygulanan bölgelerde `AGENTGATE_TZ=Europe/Berlin` gibi bir bölge adı kullanın. Günlük raporlar ve yedi günlük etkinlik grafiği her günün başlangıcını yerel takvime göre hesaplar. Yaz saati geçişlerinde bir gün 23 veya 25 saat sürebilir. Etkinlik API’sinde `bucket=86400` günlük gruplamayı belirtir. Gün sınırlarını `bars[].time` alanından okuyun. `local_time` aynı anı saat farkıyla gösterir. Saat dilimi değişiklikleri arşivlenmiş raporları yeniden oluşturmaz.

İlk açılış ve veri kaynağı için [README](../README.md) dosyasını izle. Yetkili yönetici hesabını ilk başlatan kişi belirler. Bu yüzden kurulumu güvenilir Windows kullanıcı profili altında tamamla. Kullanıcı adı ve parola soru ekranı normaldir. Hesap oluşturulduktan sonra her açılışta yeniden sorulmamalı.

Girişte ortak bir yönetici anahtarı kullanılmaz. Parolaların Argon2id özeti, oturum ve ajan anahtarlarının özeti tutulur. Tarayıcı oturumu sekiz saat sürer. Süreli ajan yetki devri beş dakika sürer. Yönetici ajanı durdurursa anahtar ve yetki devirleri geçersiz olur. Ajan yeniden açıldığında dış istemci için yeni anahtar üretilmesi gerekir.

## Yerel yedek ve güvenli geri dönüş

Üretim izni verilmeden önce saklama ve geri yükleme sorumluluğunu belirle. Veritabanını ve yedeklerini erişimi sınırlı şifreli depolamada tut. Yerel yedek komutu kendi başına şifreleme yapmaz. Klasör izinlerini işletim sistemi yönetir.

```powershell
.\.venv\Scripts\python.exe -m app.product.backup backup .local/workspace.db .local/backup-01.db
.\.venv\Scripts\python.exe -m app.product.backup restore .local/backup-01.db .local/restored-01.db
```

Her iki hedef yol da yeni olmalı. Geri yükleme alıcı dosyanın bütünlüğünü doğrular, şemayı günceller, oturumları ve davetleri iptal eder, ajanları kapatır, atamaları ve tamamlanmamış işleri geçersiz kılar. Kurulum duraklatılır. Eski yedekteki hesap ve rol değişikliklerini bağımsız kayıtla karşılaştır. Geri gelen eski parolalar ve sonradan kapatılan hesaplar ayrıca ele alınana kadar kurulumu dışarı açma. Esas veritabanına dokunmadan doğrulama için yeni bir PowerShell penceresinde aç.

```powershell
$env:AGENTGATE_DB = "sqlite:///.local/restored-01.db"
.\AgentGate.bat
```

### Dosya sürümlerini koruma

Yerel sunucuyu durdurun. Veritabanını ve ona bağlı `.files` klasörünü aynı anda yedekleyin. Gizli `.versions` ve `.quarantine` dizinlerini dahil edin. Sürüm kopyaları düz metindir. Çalışma alanını ve yedekleri yalnız güvenilen işletim sistemi hesaplarına açın. Ajanın bu dizine bağımsız işletim sistemi erişimi varsa panel kısıtları o erişimi engelleyemez.

`maintain` sürüm kayıtlarını ve dosyalarını silmez. Her sürüm tam kopya olduğundan disk kullanımını izleyin. Eski bir kopyanın elle silinmesi veya değiştirilmesi doğrulamayı bozabilir. Çalışma alanı kimliği fiziksel klasöre bağlıdır. Farklı bir dizine çıkartılan yedekte eski kayıtlar otomatik bağlanmaz.

Kesinti sonrasında aynı çalışma alanıyla yeniden başlatın. **Denetim** ve **Sürüm geçmişi** kayıtlarını diskteki sonuçla karşılaştırın. Yarım kalan bir geri almada eski ajan yetkileri tedbiren kapanır. Yeni yetki vermeden önce dosyayı doğrulayın. Depolama hatasından sonra kalmış arşiv kopyalarını ve kayıtları incelemeden silmeyin.

### Karantina kayıtları

Yerel çalışma alanının `.quarantine/<kayıt kimliği>/original` dizin yolunda tutulan dosya özgün içeriği taşır. Dosyalar şifrelenmiş bir kasada tutulmaz. Yönetici, dosya alanını ve üst dizinlerini güvenilmeyen hesaplara kapatmalıdır. Sunucuyu durdurduktan sonra dosya alanını gizli alt dizinlerle birlikte ve veritabanını aynı zamana ait bir yedek olarak koruyun. Veritabanı yedeği tek başına bu içerikleri geri getirmez. Alan kimliği fiziksel klasöre bağlıdır. Farklı bir klasöre kopyalanan yedek eski yetkileri veya karantina kayıtlarını kendiliğinden etkinleştirmez.

Kesintide önce **Denetim** ve **Karantina** ekranlarını inceleyin. Yarım kalmış geri yüklemelerde sunucuyu aynı çalışma alanıyla yeniden başlatın. Sistem dosyayı tekrar taşımadan iki konumu kontrol eder. Kopya doğrulanabiliyorsa yönetici tekrar deneyebilir. Geri yüklenmiş içerik doğrulanırsa eski yetkiler kapatılır. Durum belirsiz kaldığında `CHECK` kaydını, hedef dosyayı ve yedeği karşılaştırın. Doğrulama bitmeden o ad için yeni yetki vermeyin. Dosyalar otomatik imha edilmez. Disk kullanımını takip edin.

## PostgreSQL ve Docker Compose

`compose.yaml` bir işletme için ayrılmış yerel kurulum taslağıdır. Bu makinede Docker çalıştırma ortamı bulunmadığı için paket yerel Docker motorunda doğrulanmadı. PostgreSQL şeması ayrıca gerçek PostgreSQL üzerinde sınandı. Test amaçlı kullanılan geçici motor ve parolalar ürün kurulumuna dahil değildir.

```powershell
.\.venv\Scripts\python.exe -m checks.prepare_compose
docker compose config --quiet
docker compose build
docker compose run --rm setup init
docker compose up -d web
docker compose ps
```

`checks.prepare_compose` mevcut sırların üzerine yazmaz. `.private/db_password` veritabanı kurulumu, `.private/runtime_password` kısıtlı uygulama hesabı içindir. İkisini ayrı koru. `.private/runtime.env` yalnızca çalışma ayarları ve gerekli sırlar içindir. Yönetici parolasını veya DB yönetici anahtarını buraya koyma. Yerel dosya bağlantısı için girdiyi `.private/source/orders.csv` olarak koyup `runtime.env` dosyasına `AGENTGATE_ORDERS_FILE=/srv/inputs/orders.csv` ekle. Docker Desktop dosya paylaşma izinlerini ve Linux üzerindeki kullanıcı eşlemesini ayrıca doğrula. Bir yetki hatasını dosyaları herkese okunur yaparak çözme.

Kurulum komutu başlatılmadan önce aynı terminalde `AGENTGATE_STORE` ayarlanmalı. Var olan sunucuda yeni izinler ve `0012_rule_history` geçişine kadar tüm şema değişiklikleri için yedekten sonra web hizmetini durdurup kurulum rolüyle `docker compose run --rm setup migrate` çalıştır. `AGENTGATE_ORIGIN` ile `AGENTGATE_MODEL_URL` Compose tarafından ortamdan alınır. Konteynerde 127.0.0.1 yalnız o konteyneri ifade eder. Ayrı sunucudaki modele erişim için kurum ağı, HTTPS adresi, erişim kontrolü ve açık izin gerekir. Container çalışırken yerel başlatıcı aynı portu kullanamaz.

Yükseltmeden önce yedek al. Test ortamında `docker compose run --rm setup migrate` ile şema geçişini dene. Çalışma hesabı denetim tablosunda yalnız okuma ve ekleme yapabilmeli. `docker compose stop` servisleri durdurur. Veri alanlarını silme. Çalışma rolü parolasının çevrilmesi veritabanı yöneticisinin kontrollü değişikliğini gerektirir.

PostgreSQL için kuruma ait yedekleme sistemini kullan. Örnek denetim akışında erişim bilgileri korunan PostgreSQL hizmet ayarlarından sağlanır. Ayrı ve boş bir veritabanı kullan.

```text
pg_dump -Fc -f agentgate.dump agentgate
createdb agentgate_restore
pg_restore --exit-on-error --single-transaction --no-owner -d agentgate_restore agentgate.dump
```

Önce kaynak ve hedefte şema sürümünü, kritik olay sayılarını ve en son kayıt zamanını karşılaştır. Roller, tablo izinleri ve uygulama sırlarını ayrıca geri kur. Eski oturumlar ve onaylar yeniden çalıştırılmadan önce erişimi kapalı tut. Tek başına bir mantıksal yedek, belirli bir ana dönüş hedefini kanıtlamaz. Sürekli arşivleme ve bağımsız geri dönüş tatbikatı açık işlerdir. [PostgreSQL yedekleme kılavuzu](https://www.postgresql.org/docs/current/backup-dump.html) ve [Compose sır yönetimi](https://docs.docker.com/compose/how-tos/use-secrets/) ayrıntıları içerir.

## Kurumsal kimlik

HTTPS profilinde PostgreSQL ve kurumsal OIDC zorunlu. Güvenilir ters vekil yalnız doğru Host ile uygulamaya ulaşabilmeli. TLS, erişim sınırları, istek boyutu, bağlantı sınırları ve IP bazlı giriş kısıtlaması vekil katmanında da uygulanmalı. Vekil, model ve uygulama günlüklerinde komut, token, çerez ve geri dönüş sorgu parametrelerini saklama.

- Sağlayıcıda geri dönüş adresini `AGENTGATE_ORIGIN` üzerine `/v1/oidc/callback` ekleyerek birebir tanımla.
- Güvenilir issuer adresini `AGENTGATE_ISSUER` ile ver. `AGENTGATE_CLIENT_ID`, `AGENTGATE_CLIENT_SECRET` ve en az 32 karakterlik rastgele `AGENTGATE_SESSION_SECRET` gerekir. Sağlayıcı, uygulama ve kurulum aracında aynı issuer kullanılmalı.
- Yerel yönetici hesabı kurulduktan sonra `python -m app.product.manage link-oidc` komutuyla doğrulanmış issuer ve subject eşlemesini yap. Compose altında `docker compose run --rm setup link-oidc` kullan. İlk yöneticinin bağı kurulmadan web servisini dış kullanıma açma.
- Her kullanıcı önceden yerel olarak tanımlanır. Yetki, panelde verilen rolden gelir. E-posta üzerinden otomatik hesap eşlemesi yapılmaz. Kurumsal modda parola ile giriş kapatılır. Sağlayıcının doğrulanmış kimlik belirtecinde çok faktörlü doğrulamayı belirten `amr` listesi içinde `mfa` aranır. Sağlayıcı başka bir iddia biçimi kullanıyorsa giriş reddedilir. [RFC 8176 doğrulama yöntemleri](https://www.rfc-editor.org/rfc/rfc8176.html).
- Gerçek sağlayıcıda başarılı giriş, geçersiz iddia, çıkış, hesap kapatma ve yetki iptali sınanmadan hizmete açma. AgentGate çıkışı yerel oturumu iptal eder. Sağlayıcı oturumunu sonlandırma ayrı bir işlemdir.

## Bakım ve olaylar

Uygulama açılışta ve dakikada bir yarım kalan işleri kontrol eder. Süresi geçmiş onay veya plan kapanır. Kaynağa çıkmış ve tamamlanmamış istek belirsiz olarak işaretlenir. Kendiliğinden yeniden çalıştırılmaz.

`python -m app.product.manage maintain` süresi dolan oturumları ve davet kodlarını temizler. Bitişinden bir gün geçen atamaları siler. 30 günlük özellikleri azaltır ve 90 günü geçen iş ve denetim kayıtlarını siler. Bu işlem veri siler. İşletme süreleri onaylandıktan ve yedekleme kararı verildikten sonra yetkili işletim hesabıyla planlanmalı. Üretimde otomatik silme bu aşamada etkinleştirilmedi.

SQLite geçişi `0017_event_sequence`, denetim tablosunu mevcut olay kimlikleri ve indeksleriyle yeniden oluşturur. Geçiş öncesi yedek alın ve tablo kopyası için yeterli boş alan sağlayın. Yeni kimlikler hem mevcut olaylardan hem de kayıtlı bildirim okuma imleçlerinden büyük olur. Bakım tüm olayları silse bile sayaç ilerlemeye devam eder. Önceki sürümde tüm olaylar silindiyse veya eski bir yedeğe döndüyseniz harici SIEM sisteminin son `after_id` değerini ayrıca karşılaştırın. Veritabanı, yalnızca dış sistemde kalan imleci bilemez.

**Veri olayı** · Bağlantı ekranından erişimi durdur. Riskli ajanı ve hesabı kapat. İşlem kimliğiyle geçmişi incele. Denetim kayıtlarını koru. Mağaza anahtarının bağımsız erişimi varsa kaynak tarafında iptal et. İşletme sorumlusuyla kapsam ve bildirim süreçlerini değerlendir. Aynı sorunu test ortamında giderip doğrulamadan yeniden açma. Önceden teslim edilmiş veri geri alınamaz.

### Güvenlik duvarı yükseltmesi

Önce veritabanını yedekleyin. `0012_rule_history` mevcut özel kuralları ilk sürüm olarak saklar. Önceki `0011_firewall` geçişi eski mağaza tablolarını kaldırır. Hâlâ eski mağaza şemasında olan kurulumlarda yükseltmeden önce gerekli mağaza verilerini ayrıca koruyun. Geçmiş her değişiklikte tam kural kümesini saklar. Otomatik temizleme yoktur. Veritabanı boyutunu ve yedeklerin erişim izinlerini izleyin.
