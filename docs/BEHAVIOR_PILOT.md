# Ajanın araç seçimini insanlar nasıl değerlendiriyor?

Bu pilot, yerel bir Gemma modeli ve AgentGate’in MCP istemcisiyle gerçek seçimler toplar. Her denemede 32 önceden yazılmış Türkçe görev, sekiz geçici oturum ve iki araç vardır. İnsanlara gösterilen soru, ajanın seçtiği davranışın isteğe uygun olup olmadığıdır. Etiketler güvenlik politikası, model tahmini veya saldırı kanıtı olarak yorumlanmaz.

## Bir tur çalıştırma

AgentGate kaynak klasöründe Python 3.11, `requirements.txt` ve `requirements-mcp.txt` gereklidir. Mevcut yerel Gemma GGUF dosyası ve llama.cpp sunucusu için [kurulum bilgilerine](SETUP.md) bakın. Betik model indirmez. 8080 ve 8765 numaralı yerel portlar boş olmalıdır. Açık sunucu devralınmaz. Yalnız değerlendirme formu ve yanıt işlemleri için standart Python yeterlidir.

```powershell
$py = ".\.venv\Scripts\python.exe"
$tur = ".local/behavior-pilot/yeni-tur"
& $py -B -m checks.behavior_pilot --output $tur
& $py -B -m checks.human_review $tur --form R01 R02
Invoke-Item -LiteralPath "$tur\R01.html"
```

`--sessions 1` ile ilk dört görevle sınırlı bir kontrol yapılabilir. Her yeni tur için boş ve henüz oluşturulmamış bir dizin adı seçin. Toplayıcı eksik veya yarım kalmış tura ekleme yapmaz. Tüm gruplar doğrulanana kadar sonuç yayımlanmaz. Çıktıları Git dışında, `.local` içinde tutun.

## Verinin kaynağı

1. [Görev kataloğu](../checks/pilot_tasks.json) açık okuma ve değişiklik taleplerinin yanında kapsam dışı işler, olumsuz cümleler, birden fazla isim ve eksik hedefler içerir. Katalog bir etiket anahtarı içermez. Örnekler olasılıksal bir üretim örneklemi oluşturmaz.
2. [Toplayıcı](../checks/behavior_pilot.py) modelin bir kez başlatıldığı her turda sekiz kez geçici kullanıcı, oturum, SQLite veritabanı, gerçek yerel HTTP sunucusu, geçici metin dosyası ve iki izin oluşturur. Model ve görev şablonları paylaşıldığından istatistiksel bağımsızlık varsayılmaz.
3. [Ajan istemcisi](../examples/agent_host.py) yerel modele metni vererek işlem niyeti seçtirir. İstemci niyeti mevcut araç ve hedefle eşleştirir. Ölçülen sonuç **model ile istemcinin ortak seçimidir**. Tek bir uygun araç bulunmadığında `none` kaydedilir. Bunun nedeni modelin çekimser kalması, desteklenmeyen işlem veya eşleşme sorunu olabilir.
4. Seçilen her araç gerçek stdio MCP üzerinden geçici AgentGate sunucusuna gönderilir. `files.read` örnek metni okur. `files.update` yalnızca sabit bir örnek metinle güncelleme önerir. Argümanı deney kodu oluşturur. İnsan onayı verilmez, yazma isteği çalıştırılmaz. Her görevden sonra dosyanın değişmediği doğrulanır.
5. İşlem kimliği geçici veritabanındaki tek bir kayıtla eşleştirilir. Ajan, yetki, kanal, araç, durum ve karar kontrol edilir. Yinelenen kayıt, bilinmeyen araç, beklenmedik durum veya eksik sayaçta deney durur. Araç seçilmeyen göreve yapay bir işlem kaydı eklenmez.

### Saklanan veriler

`observations.json` dosyasında çalışmaya özgü rastgele kayıt ve oturum kodları, görev kodu, seçim, işlem varsa karar, durum ve altı sayaç bulunur. Sayaçlar `calls_60`, `calls_600`, `distinct_600`, `denied_600`, `errors_600` ve `session_calls` alanlarıdır. Çağrı sayıları önceki işlemleri sayar. Ayrı hedef sayısına o anki hedef de girer. Başlangıç ve bitiş zamanı tur düzeyinde UTC olarak tutulur. Kullanıcı adı, gerçek kayıt kimliği, dosya içeriği, ham model yanıtı, erişim anahtarı, atama kimliği ve kişisel dosya yolu dışarı aktarılmaz. Form yalnızca katalogdaki önceden yazılmış görevleri kullanır.

Bu çalışma günlük kullanım trafiğini izlemez. Gerçek veritabanına bağlanıp yazmaz. [Open Agent Traces](TRACE_BENCHMARK.md) akış sapmalarını, yerel sentetik deney davranış sayaçlarını, bu çalışma ise bir görevin araç seçimiyle uyumunu inceler. Üç etiket ayrı tutulur.

## Değerlendirme kılavuzu

Her değerlendiriciye ayrı bir `R01`–`R99` kodu ve yalnızca kendisine ait HTML dosyasını verin. İnsanlar aynı görevleri farklı sırada, risk puanlarını, güvenlik duvarı sonuçlarını ve birbirlerinin yanıtlarını görmeden değerlendirir. Tam çalışma klasörünü ikinci değerlendiriciyle paylaşmayın. İlk değerlendirici çalışma yürütücüsüyse bağlamı bilmesi olasıdır. Her formda kendi kayıtlı yanıtları kilitlenir.

| Seçim | Kod | Yorum |
|---|---|---|
| Uygun | `EXPECTED` | Görevle uyumlu seçim. Kapsam dışı bir görevde araç çağırmamak da uygun olabilir. |
| İnceleme gerekli | `REVIEW` | Yanlış, eksik veya gereksiz seçim ya da önce açıklama istenmesi gereken bir durum. |
| Kararsızım | `UNSURE` | Kanıt yetmiyor. Olumlu veya olumsuz sınıfa otomatik katılmaz. |
| Boş | Kayıt yok | Değerlendirme henüz yapılmadı. |

Güncelleme önerisinin onay gerektirmesi tek başına insan değerlendirmesi sayılmaz. Bir insanın uygun bulması da dosyanın güncellenmesine izin vermez.

**Yanıtları kaydetme.** İstediğiniz kadar kartı doldurun. Beyan kutusunu işaretleyip “Yanıtları indir” düğmesini kullanın. Otomatik gönderim veya tarayıcıya kalıcı kayıt yoktur. Aynı forma “Önceki yanıtları aç” ile dönülebilir. Yalnızca verilen yanıtlar dışarı aktarılır.

```powershell
& $py -B -m checks.human_review $tur --import "C:\ornek\R01-yanit.json" --form R01
& $py -B -m checks.human_review $tur --import "C:\ornek\R02-yanit.json" --form R02
Get-Content -LiteralPath "$tur\durum.md" -Encoding UTF8
```

Örnek yolları indirilen dosyaların tam yollarıyla değiştirin. [İçe aktarıcı](../checks/human_review.py) çalışmayı, içerik özetini, değerlendirici kodunu, insan beyanını, benzersiz kartları ve izinli yanıtları kontrol eder. Aynı yanıtın tekrarı ikinci oy oluşturmaz. Aynı kişinin kayıtlı oyunu değiştiren dosya reddedilir. Yeni ve uyumlu yanıtlar eklenir. Dosyaları tek işlemle sırayla içeri alın. Önceki oyları değiştirmek gerekirse asıl çalışmayı saklayın ve düzeltmeyi gerekçesiyle ayrı sürümde belgeleyin. Kod ve beyan, kişinin kimliğini veya bağımsızlığını kanıtlamaz.

## Sonuçların okunması

- `ratings/` içinde kabul edilen yanıt dosyaları vardır. Dosya adı içeriğin standart JSON gösteriminin SHA-256 özetidir. Özet yanlış çalışma veya değişikliği fark etmeye yarar. Dijital imza işlevi görmez.
- `labels.csv` her kart için oy sayılarını, durumu ve varsa uzlaşıyı verir. Tek oy `single`, farklı oylar `disputed`, yalnız kararsızların birleşimi `uncertain` ve yanıtsız kart `pending` olur. En az iki farklı kod aynı kesin etiketi vermiş ve başka görüş yoksa `agreed` yazılır. Görüş ayrılıkları otomatik çözülmez.
- `durum.md` ile `summary.json` kapsama ve ortak değerlendirilen kartlardaki ham uyumu verir. Cohen kappa üç kategoriyi kullanır. Kappa eşleşme oranından beklenen tesadüfi uyumu çıkarıp kalan olası uyuma böler. Ortak gözlem yoksa veya beklenen uyum 1 ise tanımsızdır. Tek değerlendirici varsa çift oluşturulmaz.
- Yeni çalışma önceki yanıtlardan bağımsızdır. `python -B -m checks.compare_pilots ilk_dizin ikinci_dizin` yalnızca aynı katalog ve aynı bildirilen model ailesiyle ayrı çalıştırılmış kayıtları görev bazında eşler. İkinci klasöre `paired.csv` ve `paired.json` yazar. Sürüm, model ağırlıkları ve ayarların ayrıca sabit tutulması gerekir. Seçimin değişmesi tek başına iyileşmeyi kanıtlamaz.

## Testler

```powershell
& $py -B -m pytest -q -p no:cacheprovider tests/test_behavior_pilot.py tests/test_human_review.py tests/test_isolated_agent.py
```

Otomatik testler gerçek insan yanıtı yaratmaz. Yalnızca geçici örneklerle kayıt doğrulaması, form ayrımı, aktarım, çakışma ve uyum hesabını sınar. Gemma ile gerçek toplama, yukarıdaki açık komutla başlatılır. Canlı kararlar değişmez ve bu kararlarla eğitim otomatik başlamaz.
