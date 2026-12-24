# Harici ajan ve doğrulama

Dosya ve komut istekleri için [masaüstü yetkileri ve MCP](ACTIONS.md) adımlarını izle. Sipariş erişimi ayrı bir yetki türüdür.

## Sipariş yetkisi devri

Ajan sahibi bir destek kullanıcısıdır. Yönetici Ajanlar ekranından anahtarı bir kez üretir. Destek kullanıcısı kendi hesabındaki Ajanlar ekranından beş dakikalık yetki verir. İki gizli değer birbirinden bağımsızdır. Harici çağrıda aynı anda tarayıcı çerezi kullanılmaz. Oturum sona ererse, kullanıcı erişimi kapatılırsa veya anahtar yenilenirse yetki devri geçersizdir.

Ajan ve atama kimliğini ilgili görev için İşlemler → İncele bölümünden veya destek oturumunun `GET /v1/state` yanıtından al. `examples/request_status.py` için `AGENTGATE_AGENT_ID`, `AGENTGATE_ASSIGNMENT`, `AGENTGATE_AGENT_KEY` ve `AGENTGATE_DELEGATION` çalışma sürecine güvenli biçimde sağlanmalı. Sırları modele verme.

```text
POST /v1/requests
Content-Type: application/json
X-AgentGate: 1
X-Agent-Key: <ajan anahtarı>
Authorization: Bearer <kısa süreli yetki>
Idempotency-Key: <isteğe özel 16–64 karakter>

{"tool":"orders.get_status","agent":"<ajan kimliği>","assignment":"<atama kimliği>"}
```

İstek anahtarı rastgele ve benzersiz olmalı. Yinelenen denemede aynı anahtar ve aynı gövde kullanılmalı. Yeniden denemede önceki işlem durumu döner. Sipariş yanıtı ya da yeni bir teslim oluşturulmaz. İçerik değişirse 409 döner. Hassas bilgi anahtar veya URL parametresi olarak verilmemeli. İşlem kaydı saklama sınırını geçtikten sonra tekrar koruması sona erer.

| İşlem | Kullanım |
|---|---|
| `GET /openapi.json` | Uygulamanın güncel API şeması |
| `GET /v1/requests/{id}` | Yetkiye bağlı karar ve olay geçmişi |
| `POST /v1/reviews/{id}/decision` | Ayrı onay sorumlusunun sürüm ve gerekçeyle kararı |
| `POST /v1/requests/{id}/execute` | Onaylı sorguyu tekrar yetkilendirerek çalıştırma |
| `POST /v1/requests/{id}/receipt` | Tarayıcı tarafının teslim teyidi |
| `GET /v1/operations` | Yöneticiye sınırlı işletim ölçümleri |
| `GET /health` | Veritabanı kontrolü. Mağaza veya model garantisi vermez |

200 başarılı yanıt, 202 devam eden veya onay bekleyen iş, 401 kimlik, 403 kapsam, 409 durum çakışması, 422 şema veya belirsiz görev, 429 kota ve 503 bağımlılık hatası için kullanılır. Hata veya ağ kesintisinde ilk olarak ilgili işlem kimliğini kontrol et. Harici istemci için önerilen örnek sadece iş kimliği ve kararı günlükler. Yanıt satırlarını standart çıktıya basmaz.

## Tekrarlanabilir kontroller

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m checks.turkish
.\.venv\Scripts\python.exe -m app.product.experiment
```

Türkçe kontrolü yalnızca model önerisini ve yerel komut kontrollerini ölçer. Gerçek sipariş çalıştırmaz. Model kurulumu ve seçilen ağırlık sınama sırasında sabit kalmalıdır. Komutların bir kısmı model çağrısına girmeden yerel sınırlar tarafından reddedilir.

`AGENTGATE_TEST_POSTGRES` sadece ayrı, geçici PostgreSQL sunucusuna yönlendirilmeli. Test amaçlı şema açma izni gerekir. `python -m pytest tests/test_workspace.py` ve `python -m checks.load` işlemleri kendi geçici şemalarını oluşturup temizler. Yük testi 100 bin eski olay üzerine 10 kullanıcıyla 120 yerel HTTP istemcisi çağrısı yapar. Bağlantı, süreç içinde sabit test sonucu döndürür. Karar süresi uygulama kabul ve kayıt süresidir. Örneklem web ağı veya gerçek mağaza gecikmesi içermez.

## Veri ve model

`app.product.experiment` varsayılan olarak sabit tohumlu sentetik oturumlarda Isolation Forest ile basit bir kural sıralamasını eşit inceleme kapasitesinde karşılaştırır. Gerçek müşteriden herhangi bir veriye ihtiyaç duymaz. Farklı oturumlardaki gerçek hayat performansı ayrıca ölçülmeli.

Kurum onayıyla yeterli bağımsız etiket biriktiğinde `python -m app.product.experiment --source reviewed` yerel etiketli veriyi değerlendirir. En az 100 gözlem, zaman ayrımından sonra 50 normal eğitim gözlemi ve 20 test gözlemi gerekir. Bu sayılar yalnız hesaplamanın alt sınırıdır. İşletme için istatistiksel yeterlilik sağlamaz.

`--shadow` eklenirse yalnızca değerlendirilen dönemden sonraki en fazla 1.000 etiketsiz iş için model puanı ve sürümü arka planda saklanır. Komut kendiliğinden çalışmaz. Model puanı bir olasılık değildir. Yetki ve onay davranışını değiştirmez. Veri sahibi izni yoksa gerçek olaylarda kullanma.

Model karşılaştırması, uyarı almayan işlerden de örnek seçilerek sürdürülmeli. Kural reddi, onay sorumlusunun kararı, teknik hata ve bağımsız etiket ayrı tutulur. Verileri işletmeler arasında birleştirme.

## MCP üzerinden sipariş istemcisi

`Kurulum.bat` MCP paketini içerir. Elle kurulumda `python -m pip install -r requirements-mcp.txt` kullan. MCP istemcisini yerel stdio sunucusunu şu şekilde başlatacak biçimde ayarla.

- Çalışma klasörü proje kökü olmalı.
- Çalıştırılabilir dosya `.venv\Scripts\python.exe` ve argümanlar `-m`, `examples.agentgate_mcp`.
- Sürece yalnızca yukarıda açıklanan ajan kimliği, atama kimliği, anahtar ve süreli yetkiyi güvenilir bir aracı üzerinden sağla. Değerleri Git'e, sohbete veya model talimatlarına koyma.
- Tek araç `assigned_order_status`. Parametre kabul etmez. Başka sipariş seçemez. Müşteri alanlarını, tutarı ve anahtarları döndürmez. Bekleyen onay insan tarafından yürütülür. İstemciye aynı işi tekrarlatmak yeni bir sorgu olarak sayılır.
- Yetki beş dakika sonra sona erer. Yeni yetkiyle istemci sürecini yeniden başlat. Testte üst oturum kapandığında sonraki çağrı reddedildi.

## Model profilleri

`AGENTGATE_MODELS` sunucuda tanımlanmış ek profilleri içerir. Örneğin ayrı bir yerel model sunucusu hazır olduğunda aynı PowerShell penceresinde aşağıdaki ayarı kullanabilirsin.

```powershell
$env:AGENTGATE_MODELS = '{"ikinci":{"url":"http://127.0.0.1:8181/v1","name":"yerel-model"}}'
.\Magaza.bat
```

Buradaki ikinci adres ve model adı örnektir. Gerçek sunucunun yapılandırmasını gir. Model, uyumlu sohbet ve yapılandırılmış çıktı API'si sunmalı. Boş ad için modeller listesindeki ilk kayıt kullanılır. Seçim, `POST /v1/requests` içinde `profile` olarak görevle birlikte iletilir. İstemci sunucu adresi belirleyemez. Dış adresler yalnız HTTPS ve `AGENTGATE_REMOTE_MODEL=allowed` ile kullanılabilir. Bu izin verilmeden model trafiğini kuruluş dışına yönlendirme.

## Mağaza ve analiz uçları

| Uç | Yetki ve işlev |
|---|---|
| `GET /v1/shop/catalog` ve `/availability` | Kıyı kataloğu ve satış durumu |
| `POST /v1/shop/order`, `/track`, `/cancel` | Yalnız Kıyı. Sepet ve takip kodu gövdede gönderilir |
| `POST /v1/shop/iyzico/callback`, `/iyzico/check` | Yalnız [iyzico test mağazası](IYZICO.md). Form dönüşü veya takip koduyla sunucudan doğrulama |
| `GET /v1/shop/manage` | Yönetici sipariş ve ürün özeti |
| `POST /v1/shop/orders/{id}`, `/products/{id}`, `/availability` | Yönetici durum, ürün ve satış işlemleri |
| `GET /v1/insights/activity` | Yönetici, inceleme veya denetim. Zaman, çalışan ve ajan filtreleri |
| `GET /v1/insights/alerts`, `POST /v1/insights/ack` | Kişiye özel bildirim okuma durumu |
| `GET /v1/insights/reports`, `/download` | Son günlük özetler ve JSON çıktısı |

İşlem kayıtlarında kişisel hacim karşılaştırması ayrıca tutulur. İstatistiksel uyarı risk kararını değiştirmez. Eğitim komutu uygun bağımsız etiketler varsa Extra Trees karşılaştırmasını da yapar. Bu model karar veya etiket yazmaz.
