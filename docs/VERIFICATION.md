← [AgentGate](../README.md) &nbsp; / &nbsp; [Testler](../tests/) &nbsp; / &nbsp; [Otomatik kontrol tanımı](../.github/workflows/verify.yml)

# AgentGate 0.4 doğrulama notları

Bu sayfa yerel sürümün ölçümlerini ve bunların nasıl tekrarlanacağını açıklar. En son depo çalıştırmaları [GitHub Actions](https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml) üzerinden izlenebilir.

## Sonuçlar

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
