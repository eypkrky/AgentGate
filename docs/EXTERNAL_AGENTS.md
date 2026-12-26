← [AgentGate](../README.md) · [Yalıtılmış JavaScript](ISOLATION.md) · [Testler](VERIFICATION.md)

# Harici ajanı Windows denetimi altında çalıştırma

[Harici-Ajan.bat](../Harici-Ajan.bat) her görev için bağımsız bir programı [düşük ayrıcalıklı Windows AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer) içinde çalıştırır. Ajan, görev için sunulan seçeneklerden birini seçer veya vazgeçer. Ajanın önerisi geçerliyse AgentGate aracı kendi yetki, veri denetimi ve onay kurallarıyla çalıştırır.

| Program | Doğrulanan kapsam |
|---|---|
| [Bağımsız Node.js programı](../external/file_agent.cjs) | Gemma ve MCP ile okuma, vazgeçme ve onaylı güncelleme |
| [C# programından derlenen FileAgent.exe](../external/FileAgent.cs) | Aynı işlemler ayrı bir Windows uygulamasıyla denendi. Bu örnek sadece okuma ve güncelleme seçer. |
| Protokole uyan başka bir tek dosyalık `.exe` veya `.cjs` | Önce `--check` ile uyumluluğu sınayın. Programın yanındaki DLL, konfigürasyon ve paket klasörleri kopyalanmaz. |
| Codex CLI ve Claude Code | Yalıtılmış `--version` sorgusu. Bu kipte hesap bağlantısı veya model görevi yoktur. |

Bu başlatıcıdan geçmeyen uygulamalar kendi Windows izinleriyle çalışır. Python ana uygulaması, yerel model, MCP istemcisi ve AgentGate sunucusu profilin dışındadır. Windows genelinde trafik yakalama, başka oturumları izleme veya açık ajanları sonradan kısıtlama yapılmaz.

Yerel Windows panelinde [otomatik uygulama takibi ve işlem öncesi bağlantı](LOCAL_AGENTS.md) da vardır. Bu ayrı modda istemcinin bildirdiği araç çağrıları kontrol edilir. Uygulamaya AppContainer uygulanmaz.

## 1. Anahtarsız kontrol

64 bit Windows’ta [standart kurulumu](SETUP.md) tamamlayın. Windows izinlerini sınayan yardımcı için Node.js gerekir. Harici program yolu QuickJS paketlerini kullanmaz. PowerShell’i proje klasöründe açın.

```powershell
.\Harici-Ajan.bat --check
```

İlk denemede program, güncelleme ve okuma arasından okumayı seçmelidir. İkinci denemede takvim görevini reddetmelidir. Gerçek dosya işlemi, model veya hesap gerekmez. Çıktıdaki SHA-256, çalıştırılan programın kopyasını tanımlar. İkinci karar aynı dosya içeriğiyle alınır.

### Bağımsız Windows örneği

Derlenmiş program `.local\external\FileAgent.exe` içinde bulunur. Git üzerinden yeni kurulum yaptıysanız önce kaynak dosyasını Windows’taki .NET Framework C# derleyicisiyle derleyin. [Derleme komutu](../checks/build_agent.py) yalnızca depodaki örneği derler ve var olan dosyanın üzerine yazmaz.

```powershell
.\.venv\Scripts\python.exe -B -m checks.build_agent
.\Harici-Ajan.bat --check-exe
```

### Kurulu komut satırı araçları

```powershell
.\Harici-Ajan.bat --codex
.\Harici-Ajan.bat --claude
```

Bu komutlar sırasıyla npm ile kurulan Windows x64 Codex CLI ve kullanıcı klasöründeki Claude Code çalıştırıcısını arar. Başka bir kurulum yolu için `.\.venv\Scripts\python.exe -B -m examples.external_agent --probe "C:\Programlar\ajan.exe"` kullanın. Başlatıcı yalnızca sabit `--version` parametresini verir ve beklediği biçimde bir sürüm numarası alırsa gösterir. Bu sonuç programın kimliğini veya görev protokolünü desteklediğini kanıtlamaz.

## 2. Gerçek görev

1. [Ajan ve yetki adımlarını](ISOLATION.md) izleyin. Yerel model ve AgentGate sunucusu açık olmalıdır. İlk deneme için `ornek.txt` üzerinde yalnızca `files.read` yetkisi verin.
2. **Harici-Ajan.bat** dosyasını açın. Enter ile Node.js örneğini seçin veya `.local\external\FileAgent.exe` yazın. Yolu yerel operatör seçer. Windows yalıtımının uygulanması için programı bu başlatıcıdan açın.
3. Kimliği, anahtarı ve geçici kodu yerel istemciye girin. Görev olarak **ornek.txt dosyasını oku.** yazın. Görev metni modele ve harici programa iletildiği için metne parola, anahtar veya özel dosya içeriği eklemeyin.
4. Güncelleme denemesi için ayrıca `files.update` yetkisi gerekir. Yeni içeriği ana uygulama operatörden alır. Ayrı inceleyici onay verirse sunucu işlemi yürütebilir. Ret durumunda içerik değişmez.

Belirli bir programa izin vermeden önce yerel bir dosyayı kendiniz seçip kontrol edebilirsiniz. Güvendiğiniz dosyanın SHA-256 değerini kaydettiyseniz görev sırasında `--sha256` ile karşılaştırın. Uyuşmazlık programı başlatmadan işlemi durdurur. İlk kontrolün gösterdiği değer tek başına güvenilir bir yayıncı imzası sayılmaz.

```powershell
$ajan = ".\.local\external\FileAgent.exe"
.\.venv\Scripts\python.exe -B -m examples.external_agent --agent $ajan --check
# $beklenen değişkenine önceden doğruladığınız 64 haneli özeti girin.
.\.venv\Scripts\python.exe -B -m examples.external_agent --agent $ajan --sha256 $beklenen
```

## 3. Kendi programını bağlama

[İstemci](../examples/external_agent.py), standart girdiye tek satır UTF-8 JSON yazar ve girdi kanalını kapatır. Her program yalnızca bir karar verir. Windows sürüm denemesi dışında programa komut satırı argümanı verilmez.

```json
{"protocol":"agentgate/1","task":"ornek.txt oku","intent":"files.read","offers":[{"tool":"files.update","resource":"ornek.txt"},{"tool":"files.read","resource":"ornek.txt"}]}
```

Program bu örnekte standart çıktıya yalnızca `SELECT 1` yazıp sıfır çıkış koduyla kapanmalıdır. Numaralandırma sıfırdan başlar. Vazgeçmek için `SKIP` yazın. Tek bir LF veya CRLF satır sonu kullanılabilir. Fazladan mesaj, yol, komut, JSON yanıtı veya hatalı sıra numarası reddedilir.

- Gemma görev türünü sınıflandırır. Python istemcisi görevde açıkça geçen tek yetkili kaynağı bulur. Yalnızca o kaynağın seçenekleri gönderilir. Eşleşme yoksa `intent` değeri `null` olur ve liste boş gider.
- Anahtar, geçici kod, MCP araç kimlikleri, dosya içeriği ve işlem sonucu programla paylaşılmaz. Sunucuya gönderilecek araç, kaynak ve yazma içeriği program çıktısından alınmaz.
- İstemci seçimi ilk görev eşleşmesine göre kontrol eder. Araç çağrısından önce yetkiyi tekrar sorgular. Değişiklik, iptal veya uyuşmazlık halinde durur.

## 4. Windows kontrolleri ve hata durumları

[Windows katmanı](../examples/windows_external.py) önce yeni bir profil açar. [Bağımsız kontrol süreci](../isolated/boundary.cjs), profilin deneme dosyasına doğrudan erişemediğini, kendi dosyasını yazma izniyle açamadığını ve yerel TCP dinleyicisine bağlanamadığını sınar. Daha sonra aynı profil kimliğiyle ajan başlar. İki sürecin de Windows kimliği, yetkileri, tek süreç sınırı ve alt süreç yasağı ayrı ayrı doğrulanır.

| Sınır | Değer |
|---|---|
| Kaynak | Sabit yerel disk üzerinde normal dosya. Ağ ve aygıt yolları, bağlantılar ve alternatif veri akışları kabul edilmez. |
| Dosya boyutu | `.cjs` için 1 MiB, `.exe` için 512 MiB |
| Çalışma | Bir süreç, 256 MiB işlem belleği, karar için 15 saniye |
| Veri | Görev en fazla 2.048 karakter, en fazla 256 teklif, karar yanıtı en fazla 12 bayt |

Kısıtlar doğrulanamazsa çalışma durur. Uygulama normal kullanıcı yetkileriyle yeniden denemez. Windows’un o profile ayırdığı geçici alan yazılabilir. Çalıştırıcı programın kendi kopyasını ve proje dosyalarını yazmaya açmaz. Programın kullanıcı profiline, yardımcı süreçlere, ağ bağlantısına veya ek dosyalara ihtiyaç duyması açılışı engelleyebilir. Erişim izinlerini genişletmeyin. Normal kapanış ve hata yolları geçici dosyaları ve profili temizler. Ana uygulama zorla kapatılırsa geçici kalıntılar oluşabilir. Windows’un doğrudan reddettiği işlemler AgentGate sunucusuna ulaşmadığından panelde araç isteği olarak görünmez.

## 5. Geçici hesaplarla gerçek model provası

Yerel Gemma kurulmuş olmalıdır. 8765 portunu kullanan AgentGate penceresini önce kapatın. Her satır ayrı bir prova başlatır. Test betiği geçici hesapları, dosyayı ve inceleyici onayını yönetir.

```powershell
.\.venv\Scripts\python.exe -B -m checks.agent_live --external
.\.venv\Scripts\python.exe -B -m checks.agent_live --external .\.local\external\FileAgent.exe
```
