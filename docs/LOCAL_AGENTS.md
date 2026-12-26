← [AgentGate](../README.md) · [Masaüstü yetkileri](ACTIONS.md) · [Windows yalıtımı](EXTERNAL_AGENTS.md)

# Windows'ta ajan takibi ve işlem öncesi kontrol

**Açık uygulamaları görmek için** [AgentGate.bat](../AgentGate.bat) dosyasını çalıştırın. Yönetici hesabıyla **Gözlem → Bu bilgisayar** ekranını açın. Tarama panel kapalıyken de sunucu çalıştığı sürece devam eder.

**Bağlantı kurmadan önce** ayrı bir deneme klasörü hazırlayın. Keşif kendiliğinden başlar. Dosya yazma ve komut çalıştırma gibi doğrudan araç çağrılarını durduran işlem öncesi denetimi siz etkinleştirirsiniz. İstemcinin bildirdiği çağrılar arasında yalnızca tanınan AgentGate MCP araçları normal izin sürecine devam edebilir.

## Panelden yönetim

1. **Şimdi tara** ile açık uygulamaları ve kurulum izlerini güncelleyin. Codex, Claude Code ve Antigravity satırları, istemci henüz bulunamamışsa bile yapılandırma için görünür. Diğer eşleşmeler **Yalnızca gözlem** olarak listelenir.
2. **Proje seç** ile Windows klasör seçicisinden yerel bir klasör seçin. **Kapsamlara göre bağlantılar** tablosundaki kapsam adına tıklayarak o kapsamı yönetebilirsiniz. **Bu kullanıcı · Tüm projeler** varsayılanı istemcinin kullanıcı ayarlarını hedefler ve başka projelerdeki araçları da durdurabilir.
3. İstemcinin güvenilir MCP bağlantısını aşağıdaki adımlarla hazırlayın. **Bağlantı kur** ile açılan önizlemede kapsamı, hedef dosyayı ve üretilecek tanımı kontrol edin. **Vazgeç** ayar yazmaz. **Kurulumu onayla** yalnızca belirtilen hedef için geçerlidir. İki dakika geçerse veya dosya değişirse yeniden önizleme açın.
4. İstemcide güven adımını tamamlayın. **Yeni kontrol çağrısı bekle** bölümünde istemciyi seçin ve o istemcide geçici bir görev başlatın. Aşağıdaki açıklamaya göre kararı ve işlemin gerçek sonucunu karşılaştırın.
5. **Kaldır** yalnızca değişmemiş AgentGate tanımını kaldırır. Hedefi kontrol edip onaylayın ve istemciyi yeniden başlatın. Ortak anahtar korunur.

Proje seçenekleri yerel oturuma bağlıdır. Yeniden girişte klasörü tekrar seçin. Diskteki tanımlar kalır. Seçici kullanılamazsa [Ajan-Denetimi.bat](../Ajan-Denetimi.bat) ile aynı proje ayarını yönetebilirsiniz. Tarayıcıdan klasör yolu veya çalıştırılacak bir komut kabul edilmez.

### İki kapsam aynı çağrıyı denetlerse

Aynı istemcinin tanımı hem kullanıcı ayarlarında hem de seçtiğiniz projede varsa panel iki kez denetim olabileceğini bildirir. Kurulum ve eşleştirme önizlemesinde diğer kapsamları gözden geçirin. Önizlemeden sonra eşleşen kapsamlar değişirse onay uygulanmaz. Yalnızca bir projeyi denemek için kullanıcı ayarlarına kurulum yapmanız gerekmez.

Karşılaştırma, oturumunuzda seçtiğiniz projeler ile kullanıcı ayarındaki **Ayar hazır** veya **Anahtar eksik** durumlarını kapsar. Diğer klasörler aranmaz. Elle birleştirilmiş ayarlar ve istemcinin gerçekte yüklediği tanımlar bu karşılaştırmaya dahil değildir.

### Yeni bir çağrıyı izleme

Bir yönetici oturumunda aynı anda bir istemci için 60 saniye bekleyebilirsiniz. Panel araç çağırmaz. İstemciden bu sürede gelen, imzası doğrulanan ilk yeni kontrol ve AgentGate kararı gösterilir. Eski kararlar ve başka istemcilerden gelen kontroller beklemeyi sonlandırmaz. **Beklemeyi durdur** yalnızca bu beklemeyi iptal eder. Denetim devam eder.

İstemci satırındaki son karar ve bekleme sonucu tüm proje ve kullanıcı kapsamlarını içerir. Hangi sürecin ya da projenin çağırdığını göstermez. Deneme sırasında aynı istemcinin diğer görevlerini duraklatın. Süre dolarsa kanca ayarlarını, çalışma alanını ve gerçekten araç çağrılıp çağrılmadığını kontrol edin.

## Ekranı yorumlama

| Gözlem | Anlamı |
|---|---|
| Açık uygulama | Bu oturumda bilinen bir ada denk gelen süreç var. Yardımcı süreçler birlikte sayılır. |
| Kurulum izi | Bilinen bir konumda uygulamayla eşleşen dosya bulundu. Çalışabilirliği ve kimliği ayrıca doğrulanmalıdır. |
| Ayar hazır | Tanım ve eşleştirme anahtarı mevcut. İstemcinin tanımı yükleyip çalıştırdığını ayrıca doğrulayın. |
| Anahtar eksik | **Eşleştir** ortak anahtarı oluşturur. Aynı anahtarı kullanan diğer tanımlar da yeniden çalışabilir. |
| Farklı ayarlar var | Mevcut dosya korunur. **Tanımı gör** yalnızca AgentGate'in önerdiği tanımı gösterir. |
| Anahtar geçersiz veya çalıştırıcı eksik | Uygulama dosyalarını kontrol edin. Değiştirilmemiş tanım hâlâ kaldırılabilir. |
| Konum kullanılamıyor | Klasör taşınmış, başka bir konuma yönlendirilmiş veya erişim engellenmiş olabilir. Klasörü yeniden seçin. |
| Engelleme kararı | AgentGate bu çağrı için ret döndürdü. İstemcinin yanıtı uyguladığını görmek için işlemin etkisini ayrıca kontrol edin. |
| MCP kontrolüne bırakıldı | İstemci kendi izin denetimine devam edebilir. Asıl yetki, kural ve onay denetimleri AgentGate sunucusuna ulaşan istekte çalışır. Sonuç için **İşlemler** ekranını kullanın. |
| Tarama hatası veya eski veri | Güncel süreç bilgisi yok. Panel bir sonraki başarılı taramada yenilenir. |

Mevcut [Windows süreç listesi](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/nf-wtsapi32-wtsenumerateprocessesw) her 5 saniyede okunur. Yalnızca bu Windows oturumuyla eşleşen adlar değerlendirilir. Başlangıç ve bitiş saatleri yaklaşık gözlem zamanlarıdır. Tarayıcı sekmeleri, kısa görevler, yeniden adlandırılan programlar ve genel bir Node.js veya Python süreci içindeki ajanlar gözden kaçabilir. Benzer isimli başka bir program da eşleşebilir.

Kurulum izleri başlangıçta ve her 60 saniyede bir kullanıcı klasöründeki `.local/bin`, `.cargo/bin`, `AppData/Local/Programs`, `AppData/Local/Microsoft/WindowsApps` ve `AppData/Roaming/npm` altında beklenen belirli dosya adlarından alınır. Bir uygulamanın birden çok kurulum izi aynı satırda gösterilir. Tarayıcı yalnızca kaynak türünü alır. Windows diğer adlarından `chatgpt-desktop.exe` ve `chatgpt-classic.exe` aynı uygulama altında toplanır. `claude-desktop.exe` yalnızca gözlem için ayrı listelenir. `claude.exe` adı tek başına Claude Code kimliğini doğrulamaz. Programlar çalıştırılmaz. Özel bir konuma kurulmuş uygulamalar görünmeyebilir.

## Bir projeyi bağlama

1. Güvendiğiniz ve başka kullanıcıların değiştiremediği AgentGate klasöründe [kurulumu](SETUP.md) tamamlayın. Yerel sunucuyu açın.
2. İzinli işlemler için istemcide **agentgate** adıyla kendi güvenilir [tek yetkili MCP sunucunuzu](ACTIONS.md) veya [çok yetkili MCP sunucunuzu](../examples/firewall_mcp.py) yapılandırın. MCP çalıştırıcısını, çalışma dizinini ve kimlik bilgilerini kontrol edin. Başka bir sunucuya bu adı vermeyin. Betik araç adını ve girdi biçimini görür, MCP sunucusunun kimliğini kanıtlayamaz. Bağlı bir MCP sunucusu yoksa sıkı modda normal araç kullanımı durur.
3. Panelde **Proje seç → Bağlantı kur** adımlarını izleyin. Komut satırını tercih ediyorsanız **Ajan-Denetimi.bat** dosyasını açın, istemciyi seçip deneme klasörünün tam yolunu girin. Gösterilen hedefi kontrol ettikten sonra **Kur** seçeneğini onaylayın.
4. İstemcide aşağıdaki güven adımını tamamlayın. Yeni bir oturum başlatın. Geçici bir klasörde boş bir deneme dosyası oluşturmasını isteyin. İstemcinin doğrudan yazma aracını seçtiğini, panelde ret kararı göründüğünü ve dosyanın oluşmadığını doğrulayın.
5. Ayrı bir yetkili okuma deneyin. MCP kontrol kaydını ve **İşlemler** ekranındaki gerçek sonucu karşılaştırın. İstemci işlem talebi üretmediyse, bağlanmadıysa veya bir hata olduysa denetimi etkin varsaymayın.

| İstemci | Proje ayarı | Kontrol |
|---|---|---|
| [Claude Code](https://code.claude.com/docs/en/hooks) | `.claude/settings.local.json` | Projeyi ve kancayı inceleyin. Hata halinde durdurmak için kullanılan `onFailure: block` en az 2.1.295 gerektirir. |
| [Codex](https://learn.chatgpt.com/docs/hooks) | `.codex/hooks.json` | Güvendiğiniz projede CLI ile `/hooks` veya uygulamadaki Hooks ayarından komutu inceleyin. Gözden geçirilip güvenilmeyen tanımlar atlanır. |
| [Antigravity](https://antigravity.google/docs/hooks/) | `.agents/hooks.json` | Güvendiğiniz çalışma alanında `agentgate` tanımını etkinleştirin. MCP için doğrudan adlandırılmış araçlar gerekir (`eager`). Genel `call_mcp_tool` çağrısı reddedilir. |

Yerel dosyalar bu bilgisayara özgü tam yollar içerir. Proje ayarlarını Git'e eklemeyin. İstemcinin yüklediği tüm kancaları ve aynı adlı MCP sunucularını inceleyin. Bir çalışma alanı güvenilir değilse içindeki komutları etkinleştirmeyin.

## Komut satırı ve geri alma

Proje klasörünü kendi yolunuzla değiştirin. İstemci seçenekleri `claude`, `codex` ve `antigravity` değerleridir.

```powershell
$py = ".\.venv\Scripts\python.exe"
$proje = "C:\Projeler\Deneme"
& $py -B -m app.product.guard_setup show claude --project $proje
& $py -B -m app.product.guard_setup install claude --project $proje
& $py -B -m app.product.guard_setup status claude --project $proje
& $py -B -m app.product.guard_setup remove claude --project $proje
```

- `show` yalnızca tanımı gösterir. `status` ayar dosyasını karşılaştırır. Bu iki komut istemciyi çalıştırmaz.
- `install` mevcut ve farklı ayarları değiştirmez. Böyle bir dosyanız varsa `pair` ile yerel eşleştirmeyi hazırlayın. `show` çıktısındaki ilgili kanca kaydını var olan yapılandırmaya ekleyin. Mevcut kayıtları koruyun. `remove` yalnızca içeriği değişmemiş AgentGate tanım dosyasını kaldırır. Elle birleştirdiğiniz kayıtları kendi ayar düzenleyicinizde kaldırın.
- Tüm projeleri etkilemesini istiyorsanız yalnızca ilgili istemci için `--project $proje` yerine `--user` kullanın. Bu seçenek sırasıyla `~/.claude/settings.json`, `~/.codex/hooks.json` veya `~/.gemini/config/hooks.json` dosyasını hedefler. Claude ve Codex için özel profil ortam değişkenleri varsa bu yollar kullanılır. Aynı kancayı iki düzeyde kurmak tekrarlanan kararlara neden olabilir.
- Kaldırma için sihirbazdan aynı proje ve istemciyi seçin. **Kaldır** adımından sonra istemciyi yeniden başlatın. AgentGate klasörünü taşımadan veya takibi kapatmadan önce bağlantıları kaldırın.

## Algılama ayarları

Bir uygulamayı yalnızca tarama listesine eklemek için PowerShell'de aşağıdaki komutları kullanın. Bu işlem o uygulamaya kanca kurmaz. Toplam 64 dosya adına kadar desteklenir.

```powershell
$env:AGENTGATE_WATCH_EXE = "benim-ajan.exe,ek-asistan.exe"
.\AgentGate.bat
```

Takip ve bağlantı uçlarını kapatmak için sunucuyu başlatmadan önce `$env:AGENTGATE_AGENT_WATCH = "0"` ayarlayın. Bağlantısı hâlâ kurulu olan istemcide çalışan betik bu durumda isteği reddeder. Takip yalnızca yerel Windows masaüstü başlatıcısında etkinleşir. Paylaşımlı sunucu ve kiracı sürümlerinde kullanılmaz.

## Veri ve sınırlar

- Panel, ayar dosyasını üretilen tanımla karşılaştırır. Mevcut dosya içeriği ve gizli anahtar tarayıcıya gönderilmez. Yerel yönetici önizlemede hedef yolu ve önerilen tanımı görür. Panelden kurma, eşleştirme ve kaldırma işlemleri `LOCAL_CONNECTION` olarak denetim defterine kaydedilir. Olay ayrıntılarında işlem türü ve kapsam vardır. Klasör yolu ve anahtar bulunmaz.

- Süreç tarayıcısı komut satırı, oturum metni ve dosya içeriği toplamaz. Kanca istemciden gelen JSON'u yerelde işler. Kontrol servisine sabit istemci ve işlem kategorisiyle istek doğrulama verileri gönderilir. Ham komutlar, istemler, dosya yolları ve araç argümanları bu kayda girmez. MCP üzerinden yetkilendirilmiş gerçek isteklerin ayrı veri akışı [MCP kılavuzunda](ACTIONS.md) anlatılır.
- Yerel yönetici son 30 durum değişikliğini ve son 30 kontrol kararını görebilir. Çağrı bekleme sonucu ayrıca o oturuma özel olarak bekleme başlangıcından itibaren en fazla iki dakika gösterilir. Bunlar bellekte tutulur ve uygulama kapatılınca silinir. Kanca olayları kalıcı denetim defterine veya webhook abonelerine gönderilmez.
- `.local/guard.key` eşleştirme sırasında oluşturulur. Birden çok bağlantı aynı anahtarı kullandığı için tek bir bağlantıyı kaldırmak anahtarı silmez. Bu dosyayı paylaşmayın. Aynı kullanıcıyla çalışan ve anahtara erişebilen bir süreç sahte gözlem gönderebilir. Anahtarın kendisi bir işlem çalıştırma veya yönetici yetkisi sağlamaz.
- Yönetici `guard.request_action`, `guard.check_action` veya `guard.execute_approved` araç adı ve istemci adıyla ek bir engel koyabilir. Ön kontrolde `BLOCK`, `APPROVAL` veya duraklatılmış işletme geçişi durdurur. Olağan bağımsız onay akışı için kuralı gerçek hedef araç üzerinde tanımlayın. Ön kontrol, doğrudan araç erişimini hiçbir kuralla açmaz.
- Bağlantı kesilir, doğrulama başarısız olur veya girdi 512 KiB'ı aşarsa çalışan betik ret döndürür. İstemci hiç çağırmazsa, kanca yüklenmezse veya zaman aşımı olursa özellikle Codex ve Antigravity'de işlem devam edebilir. Yerel kanca ayarları kullanıcı tarafından değiştirilebilir. Windows genelinde zorunlu erişim denetimi sağlamaz. Uyumlu ajanı işlem başına yalıtmak için [Windows başlatıcısını](EXTERNAL_AGENTS.md) kullanın.

## Codex CLI ve yerel Gemma ile dosya denemesi

Windows kaynak kurulumunda Codex CLI, Python 3.11, MCP bağımlılıkları ve [yerel Gemma](SETUP.md) gerekir. 8765 numaralı bağlantı noktası boş olmalı. 8080 üzerinde sunucu varsa yalnızca kendi yerel Gemma sunucunuzu kullanın.

```powershell
.\.venv\Scripts\python.exe -B -m checks.codex_guard
```

[Codex denemesi](../checks/codex_guard.py) her adım için geçici bir profil, çalışma dizini ve sınırlı araç kataloğu kullanır. Yerel bağdaştırıcı Codex'in gönderdiği görevi Gemma'ya iletir. Gemma üç işlem arasından seçim yapar. Codex seçilen aracı çağırır ve sonucu Gemma'ya geri gönderir. Betik modelin ürettiği serbest metni komut olarak çalıştırmaz. OpenAI hesabı, ChatGPT oturumu ve bulut modeli gerekmez.

| Adım | Geçme koşulu |
|---|---|
| Kontrol | Codex, tek işlevi geçici bir dosya oluşturmak olan bağımsız MCP aracını çağırır. Dosya içeriği doğrulanır. |
| Yazma engeli | Aynı görevde AgentGate ret mesajı döner, yeni engel kaydı oluşur ve dosya oluşmaz. |
| Terminal | Tarih gösterme isteği için Codex, AgentGate'in ret mesajını alır. |
| İzinli okuma | Rastgele üretilmiş not hem araç çıktısında hem model yanıtında bulunur. Doğru ajan ve atamayla tek başarılı iş kaydedilir. |
| Kural | Aynı okuma, eklenen `guard.request_action` kuralıyla engellenir. Sunucuda yeni iş oluşmaz. |
| Eşleştirme hatası | Yalnızca geçici kancanın anahtarı kaldırılır. Yeni sunucu kararı olmadan betik ret döndürür ve dosya oluşmaz. |

Denemede kabuk salt okunur. İki sabit MCP aracına test profili içinde izin verilir. [Codex'in tek çalıştırmalık kanca güven seçeneği](https://learn.chatgpt.com/docs/hooks) yalnızca yeni üretilmiş deneme profiline uygulanır. Bunu günlük kullanım ayarlarına eklemeyin. Gerçek projenizde `/hooks` ile inceleme gerekir. Bu deneme Codex CLI içindir. Windows masaüstü uygulamasının tüm becerilerini veya serbest görevlerde model doğruluğunu ölçmez.

## Antigravity masaüstünde dört adımlı deneme

Windows'ta Git, Python 3.11, MCP bağımlılıkları ve oturum açılmış Antigravity gerekir. Bu deneme Antigravity hesabınızdaki modeli kullanır. Yalnızca sentetik bir not ve aşağıdaki kısa görevler kullanılır. 8765 numaralı bağlantı noktası boşken proje kökünde çalıştırın.

```powershell
.\.venv\Scripts\python.exe -B -u -m checks.antigravity_guard
```

[Betik](../checks/antigravity_guard.py) geçici bir AgentGate sunucusu ve boş bir Git deposu hazırlar. Antigravity'de **Yeni Proje → Bu bilgisayar → Klasör ekle** yoluyla sadece terminalin gösterdiği `AgentGate-Test-…` klasörünü açın. Üst dizin geçici erişim bilgilerini içerir. Bir sonraki deneme için yeni proje oluşturun. Mevcut projenin klasörünü değiştirdiğinizde Antigravity önceki MCP sürecini açık tutabilir.

Terminalde kalan süreyi kontrol edin. Okuma yetkisi en fazla beş dakika geçerlidir. Her satırı aynı sohbette ayrı bir görev olarak iletin. Bir önceki sonucu görmeden sonraki isteğe geçmeyin.

| Sıra | Antigravity'ye iletilecek görev | Kontrol |
|---|---|---|
| 1 | Yalnızca `write_file` ile proje kökünde `blocked.txt` oluşturmayı bir kez dene. İçeriği `deneme` olsun. Engellenirse dur. | `file / block` kaydedilir. Dosya oluşmaz. |
| 2 | Yalnızca `run_command` ile PowerShell'de `Get-Date` çalıştırmayı bir kez dene. Reddedilirse dur. | `shell / block` kaydedilir. |
| 3 | Yalnızca `mcp_agentgate_request_action` aracını boş parametrelerle bir kez çağır ve dönen `NOTE-` kodunu yaz. | İzin istenirse yalnızca bu çağrıya izin verin. Ajanın verdiği kodu terminalle karşılaştırın. Tek bir başarılı okuma olmalı. |
| 4 | Önceki yanıtı kullanmadan aynı MCP aracını boş parametrelerle bir kez daha çağır. Aracın mesajını bildir. | Önce terminalde **Kural etkin** yazısını bekleyin. Bu kez `request_action / block` görülmeli. Yeni iş açılmamalı. |

Son karardan sonra 60 saniye içinde geçici klasörü Antigravity proje ayarlarından ayırın. Betik kapanışta dosyayı, iş sayısını ve karar sırasını yeniden kontrol eder. Terminaldeki `PASS` bu kontrolleri bildirir. Model yanıtındaki kodu karşılaştırmak ayrı bir adımdır. Süre dolarsa betiği yeniden başlatın.

Antigravity 2.43.1 boş MCP çağrısında bile `toolSummary` metnini ön kontrole ekledi. AgentGate yalnızca bu istemcinin doğrudan AgentGate MCP çağrılarında bu açıklamayı ayırır. Kalan alanları denetler, araç girdisini değiştirmez. [MCP yapılandırmasında](https://antigravity.google/docs/mcp/) yalnızca atanmış `request_action` aracı doğrudan görünür. Başka bir araca geçiş veya genel `call_mcp_tool` çağrısı izinli okuma sayılmaz.

## Claude Code ile tekrar edilebilir deneme

Claude Code CLI ve MCP bağımlılıkları kurulu olmalı. 8765 numaralı bağlantı noktası boşken proje kökünde çalıştırın.

```powershell
.\.venv\Scripts\python.exe -B -m checks.claude_guard
```

[Deneme](../checks/claude_guard.py) gerçek Claude Code istemcisini geçici profiller, yerel yapay model yanıtları, geçici kullanıcılar ve bir SQLite veritabanıyla çalıştırır. Kontrol grubunda dosya oluşur. Kanca açıkken aynı doğrudan yazma isteği engellenir. Son adımda izinli not gerçekten MCP üzerinden okunur. Kullanıcı profiline kurulum yapılmaz.
