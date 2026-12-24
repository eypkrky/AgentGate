# AgentGate · Final demosu

Bu bilgisayarda **Final-Demo.bat** dosyasını çift tıkla. Açılan tarayıcıda sağ üstteki model göstergesinin yeşile dönmesini bekle. Konsol penceresi açık kalsın. Ctrl+C ile kapatabilirsin. Her başlatmada ayrı, geçici bir SQLite veritabanı oluşturulur. Sunum bittiğinde geçmiş, roller ve kurallar sıfırlanır.

## Sınıfta gösterim

“Gemma Türkçe talimattan bir araç ve kayıt sayısı seçiyor. AgentGate önce ajanın yetkisini kontrol ediyor. İzin çıkarsa geçmiş işlemler ve isteğin kapsamı üzerinden risk hesaplanıyor.”

Her kartı seçtikten sonra **Ajanı çalıştır** düğmesine bas. Demoya varsayılan rollerle bu sırada başla.

| Senaryo | Beklenen sonuç | Ekranda göster |
| --- | --- | --- |
| Normal erişim | Destek 3 sipariş okur | Kayıtları göster |
| Hassas veri | Destek 5 müşteri okur, izleme başlar | Risk 35, araç çalıştı |
| Yetkisiz işlem | Destek 10 müşteriyi dışa aktaramaz | DENY, risk hesabı atlandı |
| İnsan onayı | Finans 100 siparişi dışa aktarmak ister | ALLOW ve 75 puan. Onayla ve çalıştır, sonra CSV indir |
| Yüksek hacim | Finans 500 müşteriyi dışa aktarmak ister | ALLOW ve 95 puan. Risk nedeniyle araç çalışmadı |

Serbest komut olarak “25 siparişi listele” yaz. Ardından Politikalar ekranında Destek rolü için 20 ve üzeri sipariş okumayı engelleyen kural ekle. Aynı talimatı yeniden çalıştır. İşlem geçmişinden iki sonucu karşılaştır.

Kayıtlar örnektir. Model tek çağrıda 1–1000 müşteri veya sipariş için okuma ya da CSV dışa aktarma seçer. Panel onay bekleyen işlemi tekrar yetki kontrolünden geçirir. Çıktılar sekmenin belleğinde tutulur. Sayfa yenilenince geçmiş kalır, CSV ve önizleme için isteği yeniden çalıştırmak gerekir.

## Takım arkadaşının Python modülü

Dosyayı örneğin `app/services/team_risk.py` olarak ekle. Modül `calculate_risk_score(features: dict) -> dict` sağlamalı. PowerShell'de proje dizininde başlat.

```powershell
$env:AGENTGATE_RISK_MODULE = "app.services.team_risk"
.\Final-Demo.bat
```

Demo hesabına dönmek için yeni bir PowerShell penceresinden başlat. Panelin sağ üstünde kullanılan risk modülü yazar.

- `features` önceki işlemlerin özetidir. Alanlar `total_actions`, `allow_count`, `deny_count`, `deny_rate`, `success_count`, `failed_count`, `timeout_count`, `error_rate`, `unique_actions`, `unique_resources`, `avg_latency_ms`, `action_counts` ve `resource_counts`. Oranlar 0–1 aralığındadır.
- Müşteri ve sipariş araçlarında `features["request"]` güncel çağrının `agent_id`, `role`, `session_id`, `action`, `resource` ve `count` bilgilerini taşır. Geçmiş rapor çağrılarında bu alan isteğe bağlıdır.
- Örnek dönüş `{"risk_score": 75, "risk_level": "HIGH", "intervention": "APPROVAL"}`. Puan 0–100, seviye LOW / MEDIUM / HIGH / CRITICAL, müdahale ALLOW / MONITOR / APPROVAL / BLOCK olmalı. Geçersiz sonuçta araç engellenir. Politika reddinde risk fonksiyonu çağrılmaz.
- Bağlantı noktası `app/services/risk_adapter.py`. Modül seçildiğinde zorunlu adet ve hassasiyet sınırları yine uygulanır. Varsayılan demo hesabı, mevcut kural tabanlı geçmiş puanına hacim ve hassasiyet eşiklerini ekler. Puanlar sunum içindir. Eğitimli bir anomali modeli henüz bağlanmadı.

## Başka bir bilgisayarda ilk kurulum

Python 3.11 ile proje dizininde çalıştır.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\Final-Demo.bat
```

Yerel model sunucusu için varsayılan adres `http://127.0.0.1:8080/v1`. Başlatıcı mevcut sunucuyu kullanır. Port boşsa bu bilgisayardaki Gemma klasöründen llama-server başlatmayı dener. Başka bir bilgisayarda JSON şeması destekleyen llama-server ve modeli ayrıca kurup başlat. Gerekirse başlatmadan önce `$env:AGENTGATE_MODEL_URL` değişkenini kendi yerel sunucunun /v1 adresine ayarla. Model dosyası arşive dahil değildir.

Normal FastAPI giriş noktası `app.main:app` olarak kalır. Bu girişte mevcut veritabanına eksik tablo ve sütunlar eklenir. Yerel yönetim paneli ve üç demo ajanı `demo.py` ile açılır.
