# AgentGate 0.2.0 · Yerel doğrulama sürümü

**24 Aralık 2026** · Başlangıç noktası `a44e21d`. Bu kaynak paketi geliştirme amaçlıdır. Tek kurulum tek mağazaya ayrılır. İşletme onayı ve bağımsız teknik inceleme bekleniyor.

## Kapsam

Kişisel davet, ajan sahipliği, süreli sipariş ataması, onay kuyruğu, işlem çizelgesi ve politika önizlemesi eklendi. Türkçe komut, form ve dış istemci aynı yetkilendirmeden geçer. Destek aracının tek işi atanmış siparişin durumunu okumaktır. İade başlatma, iptal, toplu sorgu ve finans aktarımı kapalıdır. Anomali deneyi yetki kararını değiştirmez.

- [Kurulum ve yönetim](../README.md) · Windows başlatıcısı, kullanıcı rolleri, veri bağlantısı ve model.
- [API ve örnek istemci](INTEGRATION.md) · Dış ajan, deneme komutları ve hata takibi.
- [İşletim ve olay yönetimi](OPERATIONS.md) · Yedek, geri yükleme, kimlik sağlayıcısı, PostgreSQL ve bakım.
- [Güncel doğrulama raporu](VERIFICATION.md) · Yapılan ölçümler, açık maddeler ve sınırlamalar.

## Kurulum ve yükseltme

1. Yeni bilgisayarda arşivi ayrı bir klasöre çıkar. Python 3.11 ortamını [kurulum adımlarına](../README.md) göre oluştur. Davranış deneyi için aynı ortamda ayrıca `python -m pip install -r requirements-ml.txt` çalıştır. Model ağırlıkları, sanal ortam ve işletme verileri kaynak paketinde bulunmaz.
2. İlk ürün kurulumunda boş bir veritabanı kullan. Eski örnek uygulamanın veritabanını bu ürüne bağlama. Örnek kayıtlar ve eski anahtarlar taşınmaz.
3. Önceki ürün şemasını yükseltirken sorguları durdur. Mevcut kodu ve ayarları koru. İşletim kılavuzundaki yöntemle yedek al ve ayrı ortama geri yükleyerek doğrula. Güncelleme sırasında çalışan süreçleri kapat.
4. Yeni sürümde doğru veritabanı ve mağaza kodunu seç. Kurulum yetkisiyle `python -m app.product.manage migrate` çalıştır. Beklenen son şema `0003_oidc`. Yerel başlatıcı da şemayı denetler. Kontrolleri test ortamında yap.
5. Yetkili test kullanıcısı için izinli kayıt, farklı çalışana ait kayıt, durdurulmuş ajan, bekleyen inceleme ve süre sonunu dene. Denetim çizelgesini doğrula. Beklenmeyen erişim, eksik kayıt veya hatalı eşleme varsa kapalı kal.
6. Geri dönüş gerektiğinde güncel veriyi olay incelemesi için koru. Önceki kodu ve o sürümle uyumlu doğrulanmış yedeği ayrı bir kurulumda kullan. Eski şemaya doğrudan dönüş komutu yok. Yedekten sonraki kayıtlar ve hesap iptalleri için sorumlu kişiyle mutabakat yap.

## İşlenen veriler

| Alan | Amaç ve sınır | Saklama davranışı |
|---|---|---|
| Hesap, rol, parola özeti, kurumsal kimlik bağı | Giriş ve işlem sahibi | Hesap kapatma erişimi durdurur. Hesap kaydını silmez |
| Davet, oturum ve ajan anahtarı özeti | Geçici erişim ve iptal | Süre ve geçerlilik erişimde denetlenir. Bakım eski oturum ve davetleri temizler |
| Sipariş kimliği, mağaza, çalışan ve süre | Atama doğrulaması | Ham kimlik atamada bulunur. Bitişten bir gün sonra bakım komutu kaydı kaldırır |
| Türkçe komut | İzinli modelden araç önerisi | Uygulama geçmişinde ham metin yok. Model servisinin günlükleri ve uzaktaki hizmetler ayrıca kontrol edilmeli |
| İşlem ve olay | Karar, sürüm, erişim, onay ve teslim incelemesi | Bakım 30 gün sonra hedef özeti, istek imzası ve özellikleri temizler. 90 gün sonra işlem ve olay kayıtlarını siler |
| Sipariş durumu | Yetkili çalışana anlık yanıt | Sonuç geçmişe kaydedilmez. Kaynak CSV, mağaza ve yedeklerin saklama kararları ayrıdır |

Bu süreler uygulamanın mevcut bakım davranışıdır. Otomatik silme planlanmadı. İşletme kendi sürelerine ve yedek imhasına karar vermeli. Sayısal kimliklerin özetleri kişiye bağlanabilir. Gerçek kayıtları anonim kabul etme.

## Bağımsız kontrol öncesinde

İşletme sorumlusu, ayrı test ortamını, izinli veriyi, denetçiyi, tarih aralığını ve durdurma koşullarını yazılı olarak belirlemeli. Bir geliştirici yalnız kılavuzu kullanarak kurulumu tekrarlamalı. İkinci bir yetkili rol sınırlarını, olay geçmişini, hesap iptalini ve kurtarma adımlarını doğrulamalı. Her bulgu için önem, kanıt, sorumlu, düzeltme ve tekrar kontrol tarihi tutulmalı. Gerçek sırlar ve müşteri satırları rapora eklenmemeli.

Docker, gerçek OIDC sağlayıcısı ve canlı WooCommerce üzerinde uçtan uca doğrulama açık. İlk pilot için izinli mağazada kısıtlı tek kullanıcıyla başlanmalı. Gerçek erişim sınırları doğrulanmadan dağıtım genişletilmemeli.
