← [AgentGate](../README.md) &nbsp; / &nbsp; [Güvenlik duvarı](FIREWALL.md) &nbsp; / &nbsp; [Testler](../tests/) &nbsp; / &nbsp; [Otomatik kontrol tanımı](../.github/workflows/verify.yml)

# AgentGate doğrulama notları

Bu sayfa güncel güvenlik duvarı sürümünün ölçümlerini ve bunların nasıl tekrarlanacağını açıklar. En son depo çalıştırmaları [GitHub Actions](https://github.com/eypkrky/AgentGate/actions/workflows/verify.yml) üzerinden izlenebilir.

## 0.6 geliştirme dalı (AI Güvenlik Duvarı)

Eski demo ve Kıyı Kahve / iyzico katmanları çekirdekten tamamen kaldırılmıştır. Sunucu denetimleri `app/product` altındadır. [Windows yalıtımı](ISOLATION.md) için `examples/windows_box.py` ve `isolated/worker.cjs` kullanılır.

| Kontrol | Sonuç | Denenen kapsam |
|---|---|---|
| Yerel Python paketi | 349 test geçti | Windows, Python 3.11, geçici SQLite veritabanları ve [tüm test dosyaları](../tests/) |
| [Yerel takip ve ön kontrol](LOCAL_AGENTS.md) | 60 test geçti | Süreç ve kurulum kaynakları, yerel yönetici erişimi, oturuma özel proje tablosu, kapsam çakışmaları, önizleme, eşleştirme, kaldırma, imzalı kararlar, yeni çağrı bekleme ve istemci denemeleri. Yerel pakete dahildir. |
| [Bağlantı paneli](../app/product/web/local-agents.js) | Edge üzerinde geçici profillerle denendi | Üç istemcinin tanımı kuruldu ve kaldırıldı. Üretilen betiklere iletilen altı örnek çağrı panelde görüldü. İptal, farklı ayarların korunması, anahtar onarımı, açık ve koyu tema kontrol edildi. Proje yolu testte geçici klasöre sabitlendi. Windows seçicisinde elle seçim bu denemede doğrulanamadı. |
| Codex CLI 0.180.0-alpha.5.1 | 6/6 canlı adım geçti | [Yerel Gemma 4 12B ile CLI](../checks/codex_guard.py). Sabit bir MCP yazıcısıyla kontrol ve engel, terminal engeli, izinli okuma, yeni kuralla ret ve eşleştirme anahtarı kaybı. |
| Antigravity 2.43.1 | 4/4 canlı adım geçti | [Masaüstünde yeni test projesi](../checks/antigravity_guard.py). Yerleşik dosya yazma ve terminal çağrıları reddedildi. Tek seferlik izinle doğru not okundu. Ek kuralla aynı çağrı engellendi. |
| Claude Code 2.1.296 | Yazma engellendi, yetkili okuma başarılı | [Gerçek CLI ve yerel model taklidi](../checks/claude_guard.py). Geçici kullanıcı profilinde otomatik yükleme, SQLite ve gerçek MCP bağlantısı. |
| Wheel paketleme ve dışarıdan çalıştırma | Başarılı | `agentgate-0.6.0-py3-none-any.whl` içinde `app/product/web/*` ve `migrations/*` doğrulandı; kaynak klasörü dışında `/health`, `/`, `/workspace.js`, `/style.css` ve `/mark.svg` HTTP 200 döndü |
| PostgreSQL 16.2 (yerel geçici sunucu) | Önceki çalıştırmada 238 test geçti | CI tanımındaki 22 dosya yerelde çalıştı. Sadece SQLite yedeğine özgü bir test atlandı. Son istemci değişikliklerinden sonra PostgreSQL paketi yeniden çalıştırılmadı. |
| Yerel yük denemesi | 120 çağrı, 0 hata | [Yük betiği](../checks/load.py) ile 100.000 kayıt üzerinde 10 eşzamanlı kullanıcı. Ortanca 194,3 ms, p95 307,9 ms, karar p95 173,3 ms. Sabit yanıtlı yerel kaynak kullanıldı. |
| 120 istekli pilot provası | 120 istek, 40 engel | Geçici CSV kaynağı (`checks/pilot.py`). `4 ALLOW`, `8 MONITOR`, `68 APPROVAL`, `40 BLOCK`. Yedekten dönüş doğrulandı (`restore_verified: true`), eski oturum reddedildi (`old_session_rejected: true`). |
| JavaScript sözdizimi | 10 dosya geçti | `workspace.js`, `actions.js`, `versions.js`, `insights.js`, `firewall.js`, `local-agents.js`, `worker.cjs`, `agent.js`, `boundary.cjs`, `file_agent.cjs` (`node --check`) |
| Statik analiz ve bağımlılık | 0 hata | `ruff check --select F,E,W,B --ignore E501,B008,B905` ve `pip check` |
| Sentetik ML deneyi | Çalıştı | `python -B -m app.product.experiment --source synthetic` (karar yolunu etkilemez) |

## Uygulama ve yükseltme kontrolleri

- **Kurulum** — Eski şema önce listede güncelleme gerektirdi. SQLite ve PostgreSQL üzerinde `0016_usage_provenance` sürümünden `0018_worker_state` sürümüne geçiş denendi. PostgreSQL’de eksik bir şirket şeması diğer iki mağazanın bulunmasını engellemedi. [Güncelleme kılavuzu](UPGRADE.md)
- **İşlem tekrarı** — Dört farklı kaynak sürümde oluşturulan 24 dosya okuma isteği tekrarlandığında ilk işlem kimlikleri korundu ve kullanım sayıları değişmedi. [Uyumluluk ve bütçe testleri](../tests/test_gateway_consistency.py)
- **MCP** — Yerel FastMCP ile asenkron standart giriş ve çıkış, oturumlu HTTP, JSON ve olay akışı yanıtları doğrulandı. Yazmanın sonucu belli olmadığında sistem otomatik tekrar yapmadı. [Taşıma testleri](../tests/test_mcp_transports.py)
- **Panel** — İki geçici şirkette kurulum, genel bakış ve 24 saatlik karar filtreleri denendi. 32 işlem içinden 7 engel ve 1 belirsiz sonuç doğru listelendi. 375 piksel genişlikte bölüm seçimi, mobil menü ve açık/koyu tema kontrol edildi.
- **Gerçek model** — Yerel Gemma 4 12B ile normal, yalıtılmış ve harici Node.js akışları geçti. Model araç seçti. Yazma metnini betik sağladı ve ayrı inceleyici hesabını betik kullandı. Ayrı Türkçe sipariş seçkisinde 60 durum isteği doğru eşleşti ve kapsam dışındaki 40 örnekte sipariş aracı seçilmedi. Aynı örnekler geliştirmede kullanıldığı için bu sonuç bağımsız başarı tahmini sayılmaz.

## Yeni doğrulanan güvenlik duvarı ve sertleştirme kapsamı

- **Giriş hız sınırı (`test_security_hardening.py`)**: Kullanıcı adı ve istemci IP bazlı kayan pencere ile tek bir hesabın/IP'nin yöneticinin veya başka kullanıcıların girişini kilitleyememesi doğrulandı.
- **Taslak havuzu kotaları (`test_security_hardening.py`)**: Süresi dolmuş taslakların otomatik temizlenmesi, ajan başına `8`, kullanıcı başına `16` ve genel `128` tavanının diğer kullanıcıları engellememesi doğrulandı.
- **Windows büyük/küçük harf yetki çakışması (`test_security_hardening.py`)**: `notlar.txt` ve `NOTLAR.txt` için çift aktif `files.*` yetkisinin `409` ile reddedilmesi sınandı.
- **OIDC parola temizliği (`test_security_hardening.py`)**: Kurumsal hesaba bağlanan kullanıcıda eski veya yanlış parola denemelerinin tek tip `403` dönmesi doğrulandı.
- **Saat dilimi ve çalışma alanı (`test_security_hardening.py`)**: `AGENTGATE_TZ` ile gün sınırlarının değişimi ve `AGENTGATE_WORKSPACE_DIR` ile dosya araçlarının SQLite sezgisine bağlı olmadan açılması doğrulandı.
- **Deklaratif kurallar (`test_firewall_policy.py`)**: Yerleşik hassas yol desenlerinin (`.env`, `*.pem`, `id_rsa.txt`, `secret_key.md`) engellenmesi, `ALLOW` kuralının `files.update` zorunlu `APPROVAL` tabanını düşürememesi, `BLOCK` kuralı CRUD ve `/v1/firewall/evaluate` dry-run simülasyonu sınandı.
- **DLP, prompt injection ve session taint (`test_inspector_dlp_taint.py`)**: AWS, GitHub, PEM, Luhn kredi kartı, TCKN ve TR IBAN doğrulaması; girişte `DLP_BLOCKED`, çıkışta `[REDACTED:<TÜR>]` maskelemesi; ham sırların `audit_events` kayıtlarına asla yazılmaması; dolaylı prompt injection sonrasında oturumun `INJECTION_SUSPECT` işaretlenip yazma/komut isteklerinin yönetici temizleyene kadar `TAINT_INJECTION_BLOCK` ile engellenmesi doğrulandı.
- **MCP Proxy & Credential Broker (`test_mcp_proxy.py`)**: Sunucu anahtarının ajandan ve `/v1/state` yanıtından gizlenmesi, izinsiz argümanların `PROXY_INPUT` ile engellenmesi, upstream DLP maskelemesi, enjeksiyon sonrası egress engelleme, `APPROVAL` düzeyine yükseltilen `MONITOR` proxy aracında `JsonProposal` ile parametre korunması ve çıkışta DLP maskelemesi, gerçek `stdio` MCP el sıkışması (`examples/sample_upstream_mcp.py`) ve `ClientSession` ile çoklu yetkili `examples/firewall_mcp.py` doğrulandı.
- **SSRF / URL çıkış koruması ve kural içe/dışa aktarım (`test_inspector_dlp_taint.py`, `test_firewall_policy.py`)**: `169.254.169.254`, `127.0.0.1`, `10.0.0.8`, `file://`, URL içi kimlik bilgisi ve `AGENTGATE_ALLOWED_DOMAINS` denetimi; `/v1/firewall/export` ve `merge`/`replace` kipli atomik `/v1/firewall/import` doğrulandı.

## Kural geçmişi ve yalıtılmış ajan

- Geçici PostgreSQL 16.2 ile başlatılan seçkide toplam 26 test geçti. Geçiş testleri kendi SQLite dosyalarını kullanır. Kesilen işlemden sonra sürüm numarası korunur ve yeniden içe aktarmanın ardından geri alma çalışır.
- Edge denemesinde 101 kural dışarı aktarılıp tekrar yüklendi. Geçersiz pakette tüm kurallar korundu. 65.536 karakterlik örnek kabul edildi. Hassas veri örneği hem gerçek istekte hem simülatörde engellendi. Yönetici v3’ten v2’ye döndüğünde yeni sürüm v4 oldu. 375 piksel genişlikte karşılaştırma ekranı da denendi.
- `checks.agent_live` yerel Gemma 4 12B ile normal ve yalıtılmış kipte çalıştırıldı. Model Türkçe görev türünü seçti. Ana uygulama tam kaynak adıyla eşleştirdi. Çalıştırıcı dışında yazma metnini test sağladı. MCP üzerinden okuma, kapsam dışı takvim görevi, DLP engeli, ayrı inceleyici hesabı, tek çalıştırma, yetki iptali ve dosya sürüm kaydı doğrulandı. İnceleyici hesabını test betiği kullandı.
- `Yalitilmis-Ajan.bat` geçici bir dosyayı yerel Gemma ve MCP ile okudu. Ayrı bir `--isolated` provasında Windows, doğrudan dosya okuma ve yazma erişimini reddetti. MCP ile aynı dosyanın okunması ve onaylanmış güncellemesi başarılı oldu.

### Zorunlu Windows yalıtımı

Windows x64, Python 3.11 ve Node.js 26 ile [işletim sistemi testleri](../tests/test_windows_box.py) ve [ajan testleri](../tests/test_isolated_agent.py) birlikte çalıştırıldı. Bu 26 test, yukarıdaki yerel pakete dahildir.

- Doğrudan Node işlemleriyle sınandı. Süreç izinli dosyayı okudu. Çalışma dizinine yazamadı, dışarıdaki deneme dosyasını okuyamadı veya değiştiremedi ve yanında dosya oluşturamadı. Ajan anahtarı sürecin ortamına aktarılmadı.
- Süreç, erişebildiği bir deneme programını başlatamadı. Açık bir yerel TCP portuna bağlanma girişimi de erişim reddiyle sonuçlandı.
- Windows kimliği veya alt süreç ilkesi doğrulanamadığında işlem başlamadı. Erişilebilen veya eksik deneme dosyası geçerli bir yalıtım kanıtı sayılmadı. Zaman aşımında işlem sonlandırıldı. Normal sürece geçiş ve araç çağrısı yapılmadı.
- Denemeler başlatıcının yönettiği Node sürecini ve JavaScript betiğini kapsar. Bilgisayardaki tüm uygulamaların denetlenmesi ve bağımsız güvenlik incelemesi kapsam dışındadır.

### Tek panelde bağlantı yönetimi

[Edge testi](../checks/local_panel.cjs) ayrı bir tarayıcı profili açar. [Test uygulaması](../checks/local_panel.py) ağda port açmadan geçici SQLite veritabanı, iki geçici proje ve örnek süreç bilgisi kullanır. Windows klasör seçicisinin yerini test klasörleri alır. İki kapsama kurulum, çakışma uyarısı, iptal, kaldırma ve mobil görünüm kontrol edilir. Test imzalı örnek istek gönderir ve ekranda otomatik yenilemeyi bekler. Gerçek istemcilerin kanca yüklemesini ayrıca sınayın.

Windows'ta Edge, Node.js ve projenin Python ortamı gerekir. İsteğe bağlı tarayıcı testini proje kökünden çalıştırın. `--timeout` gerçek 60 saniyelik beklemeyi de sınar. Daha kısa deneme için bu seçeneği atlayabilirsiniz.

```powershell
npm install --no-save --ignore-scripts --prefix .local/panel-test playwright-core@1.66.1
$env:NODE_PATH = (Resolve-Path .local/panel-test/node_modules).Path
node checks/local_panel.cjs --timeout
```

### İstemcilerin kendi işlem öncesi denetimleri

- **Codex CLI** yerel Gemma'nın seçtiği üç sabit araçtan birini çalıştırdı. Denetimsiz durumda test yazıcısı `proof.txt` oluşturdu. Denetimli durumda aynı istek dosya oluşturmadan reddedildi. Yetkili okumada rastgele not hem araç sonucunda hem model yanıtında görüldü. Yerleşik `apply_patch`, bulut modeli ve Codex masaüstünün diğer araçları bu denemenin kapsamı dışında.
- **Antigravity** masaüstünde `write_file` ve `run_command` istekleri ön denetimde durdu. İlk denemede istemcinin eklediği `toolSummary` açıklaması boş parametreli okumayı engelledi. Düzeltme ve yeni bir projede tekrar sonrasında modelin döndürdüğü kod geçici notla eşleşti. `guard.request_action` kuralı eklendikten sonra ikinci çağrı reddedildi. Veritabanında doğru ajan ve atama için tek bir `SUCCESS` işi kaldı.
- [Tekrar adımları](LOCAL_AGENTS.md) geçici yapılandırma kullanır. Uygulamanın ön denetime bildirmediği işlemler ve bilgisayardaki tüm ajanların zorunlu denetimi bu sonuçlarla doğrulanamaz. Bu görevler elle başlatılır. Otomatik test sayısına dahil değildir.

### Harici programlar

[Windows süreç testleri](../tests/test_windows_external.py) ve [protokol testleri](../tests/test_external_agent.py) birlikte 37 test ekler. Önceki 26 testle birlikte toplam 63 yalıtım ve ajan testi geçti.

- Harici Node.js süreci deneme dosyasını okuyamadı veya değiştiremedi. Yanında dosya oluşturamadı, başka bir program başlatamadı ve yerel TCP portuna bağlanamadı. Geçici erişim kodu ve ajan anahtarı sürece aktarılmadı.
- Geçersiz yol, bağlantı, dosya özeti uyuşmazlığı, fazla çıktı, yanlış seçim, iptal edilen yetki ve başarısız yalıtım denemelerinde araç çalıştırılmadı.
- [Node.js](../external/file_agent.cjs) ve [derlenmiş C#](../external/FileAgent.cs) örnekleriyle ayrı ayrı Gemma 4 12B ve MCP provası yapıldı. Önce aynı deneme dosyasına doğrudan erişim reddedildi. Yetkili okuma, kapsam dışı görevi atlama, DLP, ayrı test hesabı onayı, tek yürütme, yetki iptali ve sürüm kaydı doğrulandı. `Harici-Ajan.bat` ile başlatılan C# programı da aynı okuma görevini tamamladı.
- Codex CLI 0.169.0 ve Claude Code 2.1.296 yalıtılmış sürüm sorgusuna yanıt verdi. Codex uygulama sunucusu açılmadı. Yalnızca geçici AppContainer profilinde yapılan ikinci tanılama denemesinde sunucu, bilgisayar adı sorgusunda (`GetComputerNameExW`) hata vererek durdu. Windows izinleri genişletilmedi. İki ürün için AppContainer içinde tam görev yürütme doğrulanmadı.

## Tekrarlanabilir komutlar

```powershell
npm.cmd ci --ignore-scripts --prefix isolated
.\Yalitilmis-Ajan.bat --check
.\Harici-Ajan.bat --check
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_windows_box.py tests/test_isolated_agent.py tests/test_windows_external.py tests/test_external_agent.py
.\AgentGate-Kontrol.bat
.\.venv\Scripts\python.exe -B -m checks.turkish
.\.venv\Scripts\python.exe -B -m checks.agent_live
.\.venv\Scripts\python.exe -B -m checks.agent_live --isolated
.\.venv\Scripts\python.exe -B -m checks.agent_live --external
.\Pilot-Kontrol.bat
.\.venv\Scripts\python.exe -B -m app.product.experiment --source synthetic
```

## Open Agent Traces ile çevrimdışı karşılaştırma

[Deney protokolü ve sonuçlar](TRACE_BENCHMARK.md) 1.200 yerel sentetik gözlemi ve on alandan 500 sentetik akışı ayrı ayrı sınar. İlk çalıştırmada kaynak dosyalarının indirilmesi gerekir. Sonraki çalıştırmalar çevrimdışıdır. Bu deney canlı kararlara bağlanmaz.

```powershell
.\.venv\Scripts\python.exe -B -m checks.trace_benchmark --download
.\.venv\Scripts\python.exe -B -m checks.trace_verify
Invoke-Item -LiteralPath .\.local\trace-benchmark\rapor.html
```

## Gerçek ajan davranışı ve insan değerlendirmesi

[Kontrollü Gemma pilotu](BEHAVIOR_PILOT.md) gerçek yerel model ve MCP ile geçici dosyalarda çalışır. Etiketleme formu ayrıca çevrimdışı kullanılabilir. Otomatik testler için `python -B -m pytest -q tests/test_behavior_pilot.py tests/test_human_review.py tests/test_isolated_agent.py` komutunu kullanın.

## 120 isteğin dağılımı (CSV pilot provası)

[Prova betiği](../checks/pilot.py) geçici bir CSV sipariş kaynağında 16 sipariş açar. Dört destek hesabı farklı simüle IP adresleriyle beşer oturum açar. Her oturumda kendisine ait dört, başka bir çalışana ait iki atama için başvuru yapılır.

| Senaryo | Sayı | Beklenen sonuç |
|---|---:|---|
| İzin (`ALLOW`) | 4 | Doğru sipariş |
| İzleme (`MONITOR`) | 8 | Doğru sipariş ve inceleme uyarısı |
| Onay (`APPROVAL`) | 68 | İkinci hesaptan onay ve ardından doğru sipariş |
| Kapsam dışı (`BLOCK`) | 40 | 40 ret, sipariş sonucu yok |

Yedek yeni bir dosyaya açıldığında tüm işlem kayıtları eşleşti, kurulum duraklatılmış başladı ve eski oturum `401` ile reddedildi.

## Açık doğrulamalar

Bu ölçümler tek bir Windows geliştirme ortamında alındı. Kullanılan veri, dış servisler ve eşzamanlılık değiştikçe sonuçlar da değişir. Gerçek ortamda gecikme hedefleri ve anomali eşikleri ayrıca ölçülmelidir.

- Uzaktaki GitHub Actions (`verify.yml`) koşularının izlenmesi ve kurumun kimlik sağlayıcısıyla gerçek OIDC oturum açma / canlı WooCommerce sorgusu.
- Gerçek upstream MCP sunucusuyla uçtan uca üretim ortamı pilotu ve bağımsız güvenlik incelemesi.
