# AgentGate’e katkı

Güncel uygulama [app/product](app/product/) altında. [Önceki demo](docs/LEGACY.md) farklı giriş noktaları ve geçici veri kullanır. İlk değişiklikten önce [istek akışını](docs/ARCHITECTURE.md) ve dokunacağınız modülün testlerini okuyun.

## Yerelde çalışın

Windows ve Python 3.11 ile proje kökünde `.\Kurulum.bat` dosyasını çalıştırın. [Kurulum kılavuzu](docs/SETUP.md) isteğe bağlı model ve veri kaynağı ayarlarını açıklar. Form akışını test etmek için model veya ödeme hesabı gerekmez.

| Değişiklik alanı | İlgili kontroller |
|---|---|
| Erişim, kota ve onay | [test_workspace.py](tests/test_workspace.py) · [test_identity_flow.py](tests/test_identity_flow.py) |
| Sipariş, stok ve ödeme | [test_shop.py](tests/test_shop.py) · [test_payments.py](tests/test_payments.py) |
| Analiz ve model değerlendirme | [test_insights.py](tests/test_insights.py) · [test_experiment.py](tests/test_experiment.py) |
| Tarayıcı arayüzü | Koyu ve açık tema, dar ekran ve klavye ile ilgili adımları deneyin. |

Bir hata düzeltirken aynı koşulu tekrar oluşturan bir test ekleyin. Şema değiştiğinde [Alembic sürümlerine](app/product/migrations/versions/) yeni bir geçiş ekleyin. Önceki sürümden kayıtlı verilerle yükseltmeyi de kontrol edin.

```powershell
.\AgentGate-Kontrol.bat
.\Pilot-Kontrol.bat
```

PostgreSQL testleri için yalnızca geçici şema açılabilen ayrı bir test sunucusu kullanın. Otomatik kontrollerin tam komutları [verify.yml](.github/workflows/verify.yml) dosyasındadır.

## İnceleme için hazırlayın

1. Değişikliği konuya özel bir dalda tutun. Açıklamada kullanıcıya etkisini, doğrulama adımlarını ve varsa veri geçişini belirtin.
2. Arayüz değişikliklerinde örnek verilerle alınmış bir ekran görüntüsü ekleyin. Takip kodu, hesap, kart, çerez veya erişim sırrı paylaşmayın.
3. `git diff --cached` ile gönderilecek dosyaları inceleyin. Yerel veritabanları, yedekler, model ağırlıkları, `.local` ve `.private` kaynak paketinin dışında kalmalıdır.
4. Güvenlik açısından hassas bir sorun gördüğünüzde ayrıntıları erişimi kısıtlı bir kanaldan depo sahibiyle paylaşın. Özel veri içeren günlükleri bir soruna veya değişiklik isteğine eklemeyin.
