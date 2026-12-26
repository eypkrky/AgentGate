# Mevcut kurulumu güncelleme

Bu sürümde `0017_event_sequence` ve `0018_worker_state` geçişleri var. Paneli açmadan önce kullanılan veritabanını, çalışma klasörünü ve mağaza kodunu kontrol edin. Test ve işletme kayıtlarını ayrı tutun.

## Güncellemeden önce

1. Yeni iş kabulünü durdurun, açık istekleri inceleyin ve tüm sunucu süreçlerini kapatın. Taslaklar yalnızca onları oluşturan sürecin belleğinde kalır.
2. [İşletim kılavuzundaki](OPERATIONS.md) adımlarla veritabanını ve bağlı dosyaları birlikte yedekleyin. Sürümler ile karantina klasörlerini de alın. SQLite yedek komutu yalnızca veritabanı dosyasını kopyalar.
3. Önce bir kopyada deneyin. Eski ve yeni sunucu kodunu aynı veritabanına eşzamanlı bağlamayın. PostgreSQL'de şema değişiklikleri için yetkili bakım hesabını kullanın.

## Tek kurulum

Mevcut bağlantı ve mağaza ayarlarını koruyun. Windows yerel başlatıcısı açılışta şemayı günceller. Yalnızca geçişleri çalıştırmak istiyorsanız proje dizininde aşağıdaki komutu kullanın.

```powershell
.\.venv\Scripts\python.exe -m app.product.manage migrate
```

## Ayrı şirketler

`tenant-list` salt okunur biçimde kurulumları inceler. `hazır` mağaza kaydı ve beklenen şema sürümü bulunduğunu belirtir. `şema kontrolü gerekli` görünen eski kurulumları aşağıdaki örnekteki gibi tek tek güncelleyin. `acme` yerine listede görünen şirket kimliğini kullanın.

```powershell
.\.venv\Scripts\python.exe -m app.product.manage tenant-list
.\.venv\Scripts\python.exe -m app.product.manage tenant-migrate --tenant acme
.\.venv\Scripts\python.exe -m app.product.manage tenant-list
```

Eksik veya okunamayan bir kurulumda doğru veritabanını, yedeği ve bağlantı izinlerini kontrol edin. Yanlış şirket kimliği kullanmak boş bir kurulum oluşturmaz. Birden çok uygulamayı Python ile bağlarken yalnızca `ready` alanı doğru olan kayıtları açın ve diğerlerini işletim sorumlusuna bildirin. Güncellemeden sonra listeyi tekrar okuyun.

## İşletim kontrolleri

- **Onay ve çalıştırma** — Yazma taslağı süreçler arasında taşınmaz. Aynı şirketin oluşturma, inceleme ve yürütme isteklerini aynı sürece yönlendirin. Kullanıcı bazlı yönlendirme tek başına yetmez çünkü inceleyici farklı kişidir. Diğer bir süreç taslağı iptal etmez ve içeriği göstermez. İstek farklı süreçteyse panel uyarı verir. Kaynak süreç kaybedilirse süre dolduktan sonra yeni istek başlatın.
- **Uzak araçlar** — Klasik tek çağrılı JSON uçları için `http`, oturumlu MCP için `streamable-http` seçin. [Bağlantı seçeneklerini](FIREWALL.md) gözden geçirin. Sonucu `UNKNOWN` olan işlerde önce işlem kimliğiyle hedef sistemin kaydını doğrulayın. Yeni anahtarla körlemesine tekrar göndermek aynı değişikliği iki kez uygulayabilir.
- **Bütçe** — Onay sonrası düşürülen sınırlar çalıştırmadan önce tekrar kontrol edilir. Bilinmeyen maliyetler ayrıca gösterilir. İstemci beyanı, hizmet sağlayıcı faturasının doğrulandığı anlamına gelmez.
- **İstek tekrarları** — Aynı işlem anahtarını ve aynı içeriği koruyun. Yeni v3 kayıtlarda JSON alan sırası önemsizdir. Eski v2 kayıtlarda ilk gönderim sırası gerekir. Çok eski sürümlerde eksik maliyet ile sıfır birlikte saklanmışsa bu fark her istekte geriye dönük belirlenemez.
- **ML izleme** — Ayar açıldığında, etiketler düzeltildiğinde veya gerçek verilerle yeniden eğitim yapıldığında her süreç ilk durum kontrolünde ya da puanlamada yerel modeli yeniler. En az 100 etiketli kayıt ile zaman ve oturum ayrımından sonra yeterli eğitim örneği gerekir. Model hazır değilse panel uyarı verir.
- **Dosyalar** — Birden çok arşiv varsa karşılaştırmadan önce kaynak aracını ve dosya adını doğrulayın. Başka klasörde aynı adı taşıyan dosya farklı bir sürüm geçmişine sahiptir.

## Son kontrol ve geri dönüş

Sağlık kontrolü, yönetici oturumu, araç yetkileri, test okuması, ikinci hesapla onay, tek yürütme ve denetim olaylarını kontrol edin. Başarısızlıkta servisi kapatın ve aynı zamana ait yedekleri ayrı bir konumda önceki uygulama sürümüyle doğrulayın. Canlı veritabanının üzerine doğrudan yazmayın. Geri yükleme sonrasında oturumlar, yetkiler ve bağlantılar yeniden incelenmelidir.
