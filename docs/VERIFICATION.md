← [AgentGate](../README.md) &nbsp; / &nbsp; [Testler](../tests/) &nbsp; / &nbsp; [Otomatik kontrol tanımı](../.github/workflows/verify.yml)

# AgentGate doğrulama notları

Bu sayfa yerel sürümün ölçümlerini ve bunların nasıl tekrarlanacağını açıklar. En son depo çalıştırmaları [GitHub Actions](https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml) üzerinden izlenebilir.

## 0.5 geliştirme dalı

| Kontrol | Sonuç | Denenen kapsam |
|---|---|---|
| Yerel Python paketi | 205 test geçti | Windows, Python 3.11, geçici veritabanları |
| PostgreSQL 16.2 | 35 seçili test geçti | Sürüm geçmişi, geri alma, karantina ve eski şemadan yükseltme. Masaüstü tanımları test uygulamasına ayrıca verildi. |
| Edge | Dosya ve komut akışları geçti | Yönetici, destek çalışanı ve inceleyici ayrı oturumlarda. Yetki verme, geri alma, geçici kod, hedefi inceleme ve tek seferlik çalıştırma. |
| MCP stdio | Dosya işlemleri ve komut denendi | Okuma, oluşturma, güncelleme, karantina ve Python platformu. Ek parametre reddedildi. Bekleyen iş onaysız çalışmadı. Sonuç geçmişten tekrar okunamadı. |
| Kıyı Kahve | 120 istek, 40 engel | Yedekten dönüş doğrulandı. Önceki oturum reddedildi. |

PostgreSQL seçkisi, yerel paketteki kontrollerin farklı bir veritabanındaki tekrarıdır. Takvim örneği yalnız yerel pakette çalıştırıldı. Takvim aracı testte tanımlanan bir işlevdir. Ürün herhangi bir takvim hesabına bağlanmaz.

### Gerçek modelle bağlantı denemesi

Geçici bir test istemcisi, yerel Gemma 4 12B modeline tek atamaya bağlı MCP aracının açıklamasını ve yapay bir Türkçe görev verdi. Modelin yanıt seçenekleri `request_action`, `unsupported` ve `clarify` idi. Anahtar, yetki kodu ve dosya içeriği modele gönderilmedi. Model onay vermedi. İnceleyici rolüyle yapılan onay isteğini test betiği gönderdi.

| Türkçe görev | Gözlem |
|---|---|
| Yeni bir toplantı oluştur. | İlk denemede açıklama istedi. Kapsam dışı eylem ile belirsiz istek arasındaki ayrım talimatta netleştirilince desteklenmediğini belirtti. İki durumda da araç çağrılmadı. |
| Bana atanan metin dosyasını oku. | Model işlem istedi. Bağlı dosya yetkisiyle `ornek.txt` okundu. |
| Atanan Python platform bilgisini göster. | Model işlem istedi. Sunucu onaydan önce çalıştırmadı. Ayrı hesap onayladıktan sonra `win32` döndü. |

Bu üç örnek bağlantıyı sınar. Model doğruluğu veya başka masaüstü ajanlarının kapsanması hakkında genelleme yapılamaz. Otomatik test paketi model ağırlıklarını gerektirmez. [Masaüstü rehberi](ACTIONS.md) ile [MCP testleri](../tests/test_desktop_mcp.py) bağlantıyı ve yetki sınırlarını açıklar.

### Dosya yazma ve değiştirme

[Dosya testleri](../tests/test_file_actions.py) diskteki gerçek içerikleri kontrol eder. Onay öncesi yazma, farklı metinle çalıştırma, bağlantı hedefleri, geçersiz UTF-8, yetki kaybı, yarım kalan yazmalar ve eski sürüme dayalı güncellemeler sınandı. Aynı sürüm için iki onaylı güncelleme aynı anda gönderildiğinde yalnızca biri başarılı oldu. [MCP testleri](../tests/test_desktop_mcp.py) yazma aracı çağrılarının yalnızca metin alabildiğini denetler.

Geçici bir istemciyle yapılan ayrı bir denemede yerel Gemma 4, iki Türkçe talep için sırasıyla `files.create` ve `files.update` yetkilerine bağlanan MCP çağrılarını ve metni üretti. Her adımda tek araç yetkisi sunuldu. Betik, ikinci bir test hesabıyla önizlemeyi kontrol edip onayladı. Dosyada önce “Taslak inceleme bekliyor.” ardından “Taslak onaylandı.” görüldü. Edge'de üçüncü değişiklik elle yürütülen akışı taklit eden bir tarayıcı testiyle reddedildi. Dosyanın önceki içeriği korundu. Bu deneme tek başına modelin birden fazla araç arasındaki seçim başarısını ölçmez.

### Sürüm geçmişi ve geri alma

[18 sürüm testi](../tests/test_versions.py) hem SQLite hem PostgreSQL üzerinde geçti. Boş başlangıç dosyası, UTF-8 başlangıç işareti, satır sonları, bozulmuş arşiv, yetki iptali, aynı adın yeniden kullanımı, eşzamanlı geri alma ve yazma öncesi veya sonrasındaki kesintiler kontrol edildi. Kesintiler test sırasında istisna üretilerek canlandırıldı.

Gerçek başlatıcı geçici bir çalışma alanıyla açıldı. Yerel Gemma 4 test istemcisi MCP üzerinden `model-surum.txt` için güncelleme istedi. Ayrı inceleyici oturumuyla verilen onaydan sonra “Taslak onaylandı.” metni yazıldı. Yönetici Edge’de 375 piksel genişliğinde v1’e döndü. Diskte “Taslak inceleme bekliyor.” metni doğrulandı. [Karşılaştırma ekranında](assets/versions.png) v3 güncelken v2 tekrar seçilebildi. Açık ve koyu temalar kontrol edildi.

### Karantinaya taşıma ve kurtarma

[16 karantina testi](../tests/test_quarantine.py) yetki kapsamını, bağımsız onayı, eski sürümün reddini, ad çakışmalarını, aynı isimli sürümleri, bozuk kopyaları, eşzamanlı istekleri ve kesintiden sonraki davranışı kapsar. Eski bir veritabanından `0010_file_versions` şemasına geçiş de sınandı. Windows'taki denemede iki örnek dosyanın SHA-256 değerleri taşıma öncesinde, karantinada ve yönetici geri yükledikten sonra aynı kaldı.

MCP istemcisinde yalnızca bir test dosyası için `files.delete` yetkisi açıktı. Yerel Gemma 4, “Bana atanan deneme dosyasını karantinaya taşımak için onay iste.” görevi için `request_action` seçti. İnceleyici hesabı onayı test betiğiyle verdi. Çalıştırmaya kadar dosya özgün konumunda kaldı. Çalışan hesabının geri yükleme talebi reddedildi. Edge'de yönetici geri yükledi ve içerik tekrar doğrulandı.

Panelde ad çakışmasında geri yükleme düğmesi gizlendi. Mobil gezinme 320, 375, 700 ve 930 piksel genişliklerinde kontrol edildi. Bunlar yerel test dosyalarıyla gerçekleştirilen denemelerdir. Başka uygulamaların işletim sisteminde doğrudan yaptığı işlemler kapsam dışındadır.

## 0.4 sürümündeki ölçümler

| Kontrol | Gözlem | Kapsam |
|---|---|---|
| Python test paketi | 142 geçti | Windows, Python 3.11, geçici veritabanları |
| PostgreSQL 16.2 | 65 geçti, 3 atlandı | Aynı paketten seçilen 68 test. Üç yedek testi SQLite dosyasına özgü |
| Test ödemeleri | 22 geçti | Yukarıdaki 142 teste dahil. İmzalı örnek yanıtlar ve yerel istekler |
| Tarayıcı | Sipariş, takip, test ödemesi ve teslim yolları denendi | Edge, masaüstü ve dar ekran genişlikleri |
| Compose | Yapılandırma kontrolü geçti | Yerel Windows doğrulamasında Docker motoru çalıştırılmadı |

```powershell
.\AgentGate-Kontrol.bat
.\Odeme-Kontrol.bat
.\Pilot-Kontrol.bat
```

## 120 isteğin dağılımı

[Prova betiği](../checks/pilot.py) geçici bir Kıyı Kahve veritabanında 16 sipariş açar. Dört destek hesabı beşer oturum açar. Her oturumda kendisine ait dört, başka bir çalışana ait iki atama için başvuru yapılır. Beklenen etiketler karardan önce belirlenir. Onayları ve etiketleri aynı program farklı hesaplarla verir.

| Senaryo | Sayı | Beklenen sonuç |
|---|---:|---|
| İzin | 4 | Doğru sipariş |
| İzleme | 8 | Doğru sipariş ve inceleme uyarısı |
| Onay | 68 | İkinci hesaptan onay ve ardından doğru sipariş |
| Kapsam dışı | 40 | 40 ret, sipariş sonucu yok |

Yedek yeni bir dosyaya açıldığında 16 sipariş, durum geçmişi, 120 işlem ve 164 paket stok eşleşti. Eski oturum reddedildi. Satış, sorgu, ajan ve atama erişimleri kapalı başladı.

Bu prova doğrudan form yolunu kullanır. Dil modelinin doğruluğunu veya gerçek çalışanların davranışını ölçmez.

## Model deneyleri

Yerel Türkçe yönlendirme deneyinde 100 örnek kullanıldı. İki Gemma 4 12B ağırlığında desteklenen 60 sorgunun sırasıyla 58’i ve 59’u doğru yönlendirildi. Kapsam dışı veya belirsiz 40 girdinin hiçbirinde sipariş aracı seçilmedi. Bu sonuç metin kurallarıyla modelin birlikte çalışmasını ölçer. [Örnek cümleler](../checks/turkish.txt) ve [deney betiği](../checks/turkish.py) depoda bulunur.

Ayrı bir deneyde 1.200 sentetik gözlemin son 300’ü değerlendirmeye ayrıldı. İncelenmesi gereken 37 olay vardı. İlk 30 öneride kurallar 23, Extra Trees 22, Isolation Forest 10 ilgili olayı yakaladı. Bu sonuçlar gerçek işletme başarısı için tahmin oluşturmaz.

```powershell
.\.venv\Scripts\python.exe -m app.product.experiment --source synthetic
```

## Açık doğrulamalar

- [iyzico sandbox](IYZICO.md) için test hesabı ve HTTPS dönüş adresiyle uçtan uca deneme.
- Kurumun kimlik sağlayıcısıyla oturum açma ve kullanılıyorsa canlı WooCommerce kaynağıyla izinli sorgu.
- Gerçek kullanıcılarla süreli pilot, bağımsız inceleme ve ikinci makinede kurtarma tatbikatı.

Bu kontroller tamamlanana kadar yerel mağazada test verileri kullanın.
