# AgentGate ve Open Agent Traces

**İnceleme ekibi kayıtların yalnızca onda birini açabilirse kaç etiketli örneğe ulaşır?** AgentGate'in yerel testinde mevcut kurallar 30 seçimde 23 inceleme etiketi buldu. Dış deneyde Extra Trees, her iş alanından beş akış seçerek 50 seçimde 43 sapma etiketi buldu. Bu seçimlerin dışında 54 sapmalı akış kaldı.

Her iki kaynak sentetiktir. Deney her kaynak için ayrı model eğitir. Canlı izin, engelleme ve onay kararları aynen kalır. Dil modeli eğitilmez. Deney hiçbir araç çağrısını çalıştırmaz, veritabanına bağlanmaz ve model dosyası kurmaz.

[İnteraktif raporun örnek ekranı](assets/trace-benchmark.png) · [Bağımsız sonuç denetimi](../checks/trace_verify.py)

Gerçek yerel modelin seçimlerini incelemek için ayrı [insan değerlendirmesi pilotuna](BEHAVIOR_PILOT.md) geçin. Bu çalışmada görev ve araç seçimi birlikte değerlendirilir.

## Tekrar çalıştırma

Projenin kaynak klasöründen çalıştırın. Windows ve Python 3.11 örneği aşağıdadır. Mevcut sanal ortamda bağımlılıklar hazırsa ilk iki satırı atlayın. Yeni kurulumda `requirements.txt` ve `requirements-ml.txt` yeterlidir.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-ml.txt
.\.venv\Scripts\python.exe -B -m checks.trace_benchmark --download --validate-only
.\.venv\Scripts\python.exe -B -m checks.trace_benchmark
.\.venv\Scripts\python.exe -B -m checks.trace_verify
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_trace_data.py tests/test_trace_benchmark.py tests/test_trace_report.py tests/test_experiment.py
Invoke-Item -LiteralPath .\.local\trace-benchmark\rapor.html
```

`--download` yalnızca eksik dosyaları sabit sürümden alır. İndirme ile analizi tek komutta yapmak için `--validate-only` seçeneğini kaldırın. Bozuk yerel kopyada komut durur. Hata mesajındaki dosyayı önbellek dışına taşıyıp yeniden indirin. Konumlar `--cache` ve `--output` ile seçilebilir. Ayrı bir çıktı dizini kullanın. İndirme olmadan birim testleri çalışır, sabit veriyle uçtan uca test önbellek yoksa atlanır.

Bu çalıştırmada kullanılan taban `2649a8b`, protokol `agentgate-oat-v1`, Python 3.11.9, NumPy 2.4.6, scikit-learn 1.9.1 ve sabit tohum `20261224`. Sürüm ya da hesaplama ortamı değişirse sıralamada özellikle eşit puanları kontrol edin.

## 1. Kaynaklar ve gözlem birimi

| | AgentGate | Open Agent Traces |
|---|---|---|
| Kaynak | [synthetic()](../app/product/experiment.py) | [Julien Simon, Open Agent Traces, 2026](https://huggingface.co/datasets/juliensimon/open-agent-traces/tree/dff8ed6331f5abf9ec8ad825088eeb4caa6715a4) |
| Birim | 1.200 sayaç gözlemi, dörderli 300 sentetik oturum | 17.019 olaydan 500 çok ajanlı iş akışı, 10 alan |
| Pozitif | 165 `REVIEW`, diğer 1.035 `EXPECTED` | 97 `is_conformant=false`, diğer 403 uyumlu |
| Etiket anlamı | Üretecin inceleme senaryosu | Üretecin beklenen süreçten sapması |
| Ölçüm | Son 75 oturumda 300 gözlem, 37 pozitif | Her alan bir kez testte, toplam 500 akış, 97 pozitif |
| %10 kapasite | Bir kuyruk, 30 kayıt | Alan başına 5, toplam 50 kayıt |

Yerel üreteç rutin iş, yoğunluk ve kesintiyi beklenen davranış sayar. Ani artış, dağınık erişim ve olağandışı ret senaryoları inceleme etiketi alır. Oturumlar dörder gözlemi gruplar, gerçek kişilerin izleri yoktur. Dış kaynak, ardışık (200), paralel (150) ve yönetici ajanlı (150) sentetik süreçleri içerir. Sapma, yanlış araç seçimi veya atlanan adım gibi bir değişiklik olabilir. İki kaynakta pozitif sınıflar, gözlem birimi ve temel oran farklıdır. Puan farkı üretim başarısında artış olarak yorumlanamaz.

**Sürüm sabitleme.** [Kaynak kartı](https://huggingface.co/datasets/juliensimon/open-agent-traces/blob/dff8ed6331f5abf9ec8ad825088eeb4caa6715a4/README.md) MIT lisansını belirtir. [Kilit dosyası](../checks/oat_sources.json) kartı, 10 manifestoyu ve 10 OCEL 2.0 günlüğünü boyut ve SHA-256 ile doğrulamak için kullanılır. Parquet kopyaları dahil edilmez. Ham dosyalar `.local/oat/<sürüm>` altında kalır. Atıf için Julien Simon, *Open Agent Traces: Synthetic Multi-Agent Workflow Datasets*, 2026.

## 2. Olayları dönüştürme ve kalite

[Uyarlayıcı](../checks/trace_data.py) her alan içinde tekil olay ve nesne kimliği, akış kaydı, araç bağlantısı, saat dilimi, başlangıç ve bitiş olaylarını denetler. Akış numaraları on alanda tekrarlandığından anahtar `alan/run-id` biçimindedir. Zamanlar UTC'ye dönüştürülür. Eşit zamanda sıra numarası kullanılır. Araç dönüşleri ikinci çağrı sayılmaz. Tüm 500 akış korunur.

| Denetim | Gözlem ve işlem |
|---|---|
| Etiketler | 188 manifesto sapması, 236 işaretli olay, 97 sapmalı akış. 63 akışta birden fazla sapma var. Analiz birimi akış. |
| Tutarlılık | İkili etiket tüm akışlarda olay bayraklarıyla uyumlu. 8 akışta tür kümesi farklı. Tür analizinde manifesto esas alınır. |
| Zaman | 43 akışta kesintili sıra, 198 akışta sıra numarasına göre zaman gerilemesi. 15 akışta bitişten daha geç zamanlı toplam 20 olay var. Tam kayıt ölçümü bunları içerir. |
| Araçlar | 2.148 `tool_called`. Bir akışta çağrı yok. İlk 10 olayda 298 akış henüz araç çağırmamış. Eksik çağrı sıfır sayılır. |
| Benzerlik | 56 tam sayaç vektörü var. 7 vektör hem sapmalı hem uyumlu örneklerde görülüyor ve 412 akışı kapsıyor. İlk 10 olayda 16 vektör var, 6 karışık vektör 477 akışı kapsıyor. |

### Model girdileri

- Yerel altı girdi [mevcut vektörle](../app/product/behavior.py) aynıdır. Son 60 ve 600 saniyedeki çağrılar, 600 saniyedeki farklı hedefler, retler ve hatalar ile oturum çağrıları.
- Dış sekiz girdi toplam çağrı, ayrı araç sayısı, tekrar sayısı (toplam eksi ayrı), herhangi bir 60 saniyelik penceredeki en yüksek çağrı sayısı ve dört olayın sayısıdır (`agent_invoked`, `llm_request_sent`, `message_sent`, `routing_decided`). Pencerenin sol sınırı hariçtir. İlk 10 olay deneyi aynı hesabı bu önekle sınırlar.
- Akış kimlikleri, alan, ham araç adı, komutlar, metinler, yanıtlar, etiket, sapma türü, sayısı, ilk bayrak ve doğrudan hata işaretleri ağaçlara verilmez. Araç adı yalnızca farklı araçları saymak için bellekte kullanılır. Tam sayaçlar sapmanın **sonuçlarını** yansıtabilir.

## 3. Deney düzeni

[Deney kodu](../checks/trace_benchmark.py) yerel veride ilk 900 gözlemi eğitim, son 300'ü test için ayırır. Eğitimde 225 oturum, testte 75 ayrı oturum vardır. Sıra, üretecin oluşturma sırasıdır. Mevcut deneyin kendi eşitlik düzeniyle üç yöntemin de ilk 30 isabeti kontrol edilir.

Dış veride bir alanın 50 akışı ayrılır, diğer dokuz alanın 450 akışı ile eğitim yapılır. Bu işlem 10 kez tekrarlanır. Her akış bir kez test tahmini alır. Her bütçede her alanın kendi sıralaması kullanılır. Farklı eğitim turlarının puanları tek kuyruğa konmaz.

- **Extra Trees** 160 ağaç, yaprak başına en az 4 örnek, dengeli sınıf ağırlıkları. İki sınıf ile eğitilir. Çıktı bir sıralama puanıdır. Kalibre edilmiş saldırı olasılığı varsayılmaz.
- **Isolation Forest** 120 ağaç. Yalnız eğitimdeki beklenen örnekleri kullanır. Yerel veri için 772, dış veri için tur başına 355–369 örnek. Büyük değer daha sıra dışı olacak şekilde `score_samples` işareti çevrilir.
- **Yerel kurallar** farklı hedef / 18, toplam çağrı / 60 ve en az beş çağrı varsa ret / 3 oranlarının en büyüğünü alır. Burada kullanılan kural mevcut deneyin inceleme sıralamasıdır.
- **Aile medyanı** akış ailesi biliniyorsa normal eğitim örneklerinin her sayaçtaki medyanına göre mutlak farkların toplamını alır. Her fark `max(1, medyan)` ile bölünür. Aile yoksa genel normal medyan kullanılır. Bu yönteme ek olarak aile bilgisi verilir.
- **Rastgele seçim** her grupta yerine koymadan aynı sayıda kayıt çeker. Beklenen isabet, kapasite ile pozitif oranının çarpımlarının toplamıdır. Tam dağılım için grupların hipergeometrik olasılıkları birleştirilir. %10 bütçede merkezî %95 aralık yerelde 1–7, dışta 5–15 isabettir.


## 4. Sonuçlar ve yorum

Kesinlik (precision), seçilenlerin ne kadarının pozitif olduğunu verir. Yakalama oranı (recall), tüm pozitiflerin ne kadarını seçtiğimizi gösterir. Kazanç (lift), isabet sayısının aynı kapasitedeki rastgele beklentiye oranıdır. AP, her eşikteki kesinliği yakalama oranındaki artışla ağırlıklandırır. ROC-AUC pozitiflerin negatiflerden yukarı sıralanma becerisini özetler. AP ve AUC dış veride 10 alanın eşit ağırlıklı ortalamasıdır. Diğer oranlarda sayılar önce toplanır.

| %10 bütçe | Seçilen pozitif | Boşa ayrılan yer | Kaçan | Kesinlik | Yakalama | Kazanç | AP | ROC-AUC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Yerel kurallar | 23/30 | 7 | 14 | %76,7 | %62,2 | 6,22× | 0,686 | 0,800 |
| Yerel Extra Trees | 22/30 | 8 | 15 | %73,3 | %59,5 | 5,95× | 0,742 | 0,870 |
| Yerel Isolation Forest | 10/30 | 20 | 27 | %33,3 | %27,0 | 2,70× | 0,291 | 0,765 |
| Dış Extra Trees | 43/50 | 7 | 54 | %86,0 | %44,3 | 4,43× | 0,743 | 0,816 |
| Dış aile medyanı | 40/50 | 10 | 57 | %80,0 | %41,2 | 4,12× | 0,658 | 0,784 |
| Dış yalnız araçlar | 32/50 | 18 | 65 | %64,0 | %33,0 | 3,30× | 0,441 | 0,627 |
| Dış Isolation Forest | 23/50 | 27 | 74 | %46,0 | %23,7 | 2,37× | 0,344 | 0,628 |
| Dış ilk 10 olay | 21/50 | 29 | 76 | %42,0 | %21,6 | 2,16× | 0,333 | 0,612 |

| Bütçe | Yerel kurallar | Yerel Extra Trees | Dış Extra Trees | Dış kesinlik | Dış yakalama |
|---|---:|---:|---:|---:|---:|
| %10 | 23/30 | 22/30 | 43/50 | %86,0 | %44,3 |
| %20 | 24/60 | 28/60 | 66/100 | %66,0 | %68,0 |
| %30 | 25/90 | 28/90 | 76/150 | %50,7 | %78,4 |

**Kapasite seçimi.** Dışta 50 ek inceleme ilk artışta 23, ikinci artışta 10 ek sapmalı akış getirir. %20 bütçe, yakalama hedefi üçte iki ise denenebilecek ilk ölçülen noktadır. Yerelde %10 bütçede kurallar bir kayıt önde, %20'de ağaçlar dört kayıt önde. Tek bir kapasiteden hareketle yöntem değiştirmek için yeterli kanıt yok.

### Belirsizlik ve zorlaştırılmış kontroller

1. **Eşit puanlar.** Puan azalan, eşitlikte `SHA-256(tohum/anahtar)` artan sırada kullanılır. Anahtar modele girmez. Kesim çizgisindeki eşitlikler tüm olası sıralamalara göre yerel kurallar için 22–23 (beklenti 22,4), dış Extra Trees için 43–44 (43,09), aile medyanı için 40–45 (40,49), yalnız araçlar için 26–40 (28,65), ilk 10 olay için 15–42 (21,24) isabet verir. Özellikle ilk 10 olaydaki tek bir sıralamaya fazla anlam yüklenmemeli.
2. **Gruplu yeniden örnekleme.** 2.000 tekrarda yerelde 75 test oturumu yerine koyarak çekilir ve sıralama tekrar kesilir. Dışta 10 test alanının sonuçları yeniden örneklenir. Aynı örneklemdeki yöntem farklarının %2,5 ve %97,5 yüzdelikleri hesaplanır. %10 bütçede Extra Trees kesinliği yerelde yaklaşık %53–97, dışta %70–100 aralığında. Yerelde ağaçlar eksi kurallar −13,3 ile +13,3 puan, dışta ağaçlar eksi yalnız araçlar +8 ile +36 puan. Modeller yeniden eğitilmez. Eğitim kümeleri örtüşür, alan sayısı azdır ve eşitlik sırası sabittir. Bu aralıklar duyarlılığı betimler.
3. **Benzer iş akışları.** 500 test akışının 462'sinde aynı sekizli sayaç vektörü o turun eğitiminde de bulunur. Anahtarlar ayrıdır. Bir defada tüm bir iş akışı ailesini dışarıda bırakarak üç ayrı eğitim yapıldığında alan başına beş seçimde Extra Trees 37/50 (%74 kesinlik, %38,1 yakalama, eşitlik aralığı 35–41) bulur.
4. **Gereksiz girdiler.** Tekrar, çağrı ve farklı araç sayısından hesaplanır. 499 akışta 60 saniye içindeki tepe ile toplam çağrı sayısı eşit. Bu iki girdi çıkarıldığında altı değişkenli model 44/50 bulur. Sonuçları gördükten sonra tasarlanan bu test keşif amaçlıdır. Ana sonucu değiştirmek için kullanılmaz.
5. **Bilinen alan testi.** Her alanda 00–39 numaralı akışlar eğitim, 40–49 test için kullanılır. 100 test örneğinde 20 sapma var. Tek kuyruktaki ilk 10'da hem Extra Trees hem aile medyanı 10/10 isabet alır. Kalan 10 sapma dışarıda kalır. Bu ayrım kronolojik değildir. Örnekler ve kuyruk düzeni değiştiği için ana deneyle doğrudan kıyaslanamaz.
6. **Erken işaretler.** İlk 10 olayla yapılan sıralamada seçilen 21 pozitifin 15'inde işaret bu bölümde zaten var. İşareti daha sonra gelen 57 akışın yalnız 6'sı seçilir. Bu, aynı sıralamaya sonradan uygulanan alt grup analizidir. Sapmanın ilk işaretlenme zamanı ile gerçekleşme zamanı da farklı olabilir. Önceden engelleme başarısı çıkarılamaz.

## 5. Hata analizi

İlk beşte seçilen akışlar arasında atlanan adım içeren 29 örneğin 27'si, yanlış araç içeren 21 örneğin 5'i ve sıra değişimi içeren 18 örneğin 5'i var. Aynı akış birkaç tür içerebilir. Bunlar türü teşhis etme puanı değildir. Tek sapmalı akışlarda 9/34, iki sapmalılarda 16/35, üç sapmalılarda 18/28 isabet var.

**Sınıfta gösterilecek üç kayıt.** `oat_flows.csv` ve `oat_predictions.csv` dosyalarında `code-review-pipeline` alanını açın. Bu üç satırda girdi sırası yukarıdaki sekiz özellik ile aynıdır.

| Akış | Etiket | Girdi | Extra Trees puanı | Sıra |
|---|---|---|---:|---:|
| run-0000 | Uyumlu | 4, 3, 1, 4, 5, 7, 4, 3 | 0,47556 | 43 |
| run-0011 | Yanlış araç | 4, 3, 1, 4, 5, 7, 4, 3 | 0,47556 | 48 |
| run-0012 | Atlanan adım | 4, 2, 2, 4, 4, 6, 2, 3 | 0,72438 | 2 |

İlk iki kayıt sayısal olarak ayırt edilemiyor. Aralarındaki sıra farkı eşit puan kuralından geliyor. Üçüncü kayıt ilk beşe giriyor. Yanlış aracı ayırt etmek için ileride istekten önce bilinen izinli araç kümesi, işlem türü ve beklenen adım gibi bağlam gerekir.

## 6. Dosyalar ve bağımsız doğrulama

Çıktı klasörü `.local/trace-benchmark/`. CSV dosyaları UTF-8 BOM ve noktalı virgül ayırıcı kullanır. Ondalık işaret noktadır. Excel'de gerekirse metin/CSV aktarımında uygun bölgeyi seçin.

| Dosya | İçerik |
|---|---|
| `rapor.html` | İnternet gerektirmeyen inceleme bütçesi ve alan seçimi |
| `results.json` | Sürüm, yapılandırma, deneyler, stres testleri, grup aralıkları ve kalite sayımları |
| `agentgate_observations.csv` / `agentgate_predictions.csv` | 1.200 sentetik girdi ve 300 test sıralaması |
| `oat_flows.csv` / `oat_predictions.csv` | 500 türetilmiş satır ve alan dışı test sıralamaları |
| `oat_known_predictions.csv` / `oat_controls.csv` | Bilinen alan testinin 100 satırı ile iki ek kontrolün 500 satırı |
| `domain_metrics.csv` / `domain_quality.csv` | Alan, yöntem ve kapasiteye göre 150 sonuç ile 10 kalite özeti |
| `by_type.csv` / `budgets.csv` | 10 türün kapsaması ve üç ana deneyin 39 özeti |

[Bağımsız sayım](../checks/trace_verify.py) yalnızca Python standart kütüphanesiyle CSV sıralarını, etiketlerini ve 45 yöntem-bütçe sonucunun isabet, kaçan, gereksiz seçim, kesinlik ve yakalama sayılarını JSON ile karşılaştırır. AP, AUC ve yeniden örnekleme için [deney kodu](../checks/trace_benchmark.py) yeniden çalıştırılır. Testler ağdan dosya indirmez.

**Sonraki doğrulama.** Üretim kullanımı için uygun izinle, içerik kaydetmeden işlem öncesi özellikler ve bağımsız insan değerlendirmeleri toplanmalı. Seçilmemiş kayıtlardan da rastgele örnek alınmalı. Böylece sistemin atladığı vakalar ölçülebilir. Zaman ve oturum ayrımıyla yeni bir test kümesi kilitlenip inceleme maliyeti ve yanlış alarm sınırları önceden belirlenmeli. Buradaki sonuçlar canlı engelleme eşiği seçmek için kullanılmaz.
