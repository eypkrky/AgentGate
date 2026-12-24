← [AgentGate](../README.md) · [Güvenlik duvarı](FIREWALL.md) · [Doğrulama](VERIFICATION.md)

# Yalıtılmış yerel ajan

Bu özellik özellikle AgentGate üzerinden yürütülecek tek bir görevi olan JavaScript ajanları içindir. [Örnek ajan](../isolated/agent.js), kendisine sunulan araçlardan birini seçer veya işlemi reddeder. Dosya ve komut işlemlerini yalnızca AgentGate sunucusu gerçekleştirir.

Bağımsız bir `.exe` veya `.cjs` çalıştırmak için [harici ajan kılavuzuna](EXTERNAL_AGENTS.md) bakın. Bu sayfadaki `decide` fonksiyonu QuickJS içinde çalışır. Harici programlar standart girdi ve çıktıyı kullanır.

## Önce yalıtımı sınayın

64 bit Windows ve 64 bit Python 3.11 ile [standart kurulumu](SETUP.md) tamamlayın. Node.js ve npm kurulu olmalıdır. Proje klasöründe PowerShell açıp şu komutu çalıştırın.

```powershell
.\Yalitilmis-Ajan.bat --check
```

İlk çalıştırmada eksik npm paketleri için internet gerekebilir. Kontrol, geçici bir dosya ve yerel dinleme noktası oluşturur. Ajan anahtarı, model ve AgentGate sunucusu gerekmez. Başarı durumunda terminalde **Windows LPAC doğrulandı** ve **Alt süreç yasağı ve QuickJS kararı doğrulandı** satırlarını görürsünüz. AgentGate’e işlem isteği gitmez.

Her gerçek görev de aynı Windows kontrollerinden geçer. Doğrulama başarısız olursa çalıştırıcı durur. Yalıtımsız çalışmaya geçmez. Önce `node --version` ve `npm.cmd --version` ile kurulumu kontrol edin. Gerekirse kilitli paketleri `npm.cmd ci --ignore-scripts --prefix isolated` ile yeniden kurun. Proje klasörünün veya kullanıcı profilinin erişim izinlerini genişletmeyin.

## Windows’ta görev çalıştırma

1. Yukarıdaki kontrolü [Yalitilmis-Ajan.bat](../Yalitilmis-Ajan.bat) ile çalıştırın. Başarısızsa görevi başlatmayın.
2. [AgentGate.bat](../AgentGate.bat) ile yerel sunucuyu açın. Yerel modelin `127.0.0.1:8080/v1` adresinde kullanılabildiğini kontrol edin. Model dosyası indirilmez.
3. Yönetici hesabından bir destek çalışanına ait bir ajan seçin. **Ajanlar → API anahtarı** ile oluşturduğunuz anahtarı koruyun. Etkin bir anahtarı yenilemek eski erişimleri iptal eder.
4. **Araç yetkileri** ekranından örneğin `ornek.txt` için `files.read` yetkisi verin. Destek çalışanı oturumunda yetki ayrıntılarından ajan kimliğini alın ve **Geçici erişim ver** seçeneğini kullanın. Destek oturumunu açık tutun.
5. **Yalitilmis-Ajan.bat** dosyasını açın. Kimliği ve iki gizli bilgiyi yalnız yerel terminalde girin. Örnek görev olarak “ornek.txt dosyasını oku.” yazın. Dosya adını tam belirtin. Yazma işlemlerinde yeni metin ayrı sorulur. Görev metnine anahtar, kişisel veri veya dosya içeriği koymayın.
6. Bir inceleme gerekiyorsa yetkili başka bir hesap onay kutusunu kullanır. Çalıştırıcı en fazla 240 saniye bekler. Yetki süresi önce dolabilir. Sonuç belirsizse yeni istek göndermeden önce **İşlemler** ekranını kontrol edin.

Çalıştırıcı tek araç yetkisini ve **Tüm yetkiler (MCP Firewall)** seçeneğini destekler. Araçlar dosya okuma, oluşturma, güncelleme, karantina ve izin verilen Python bilgisi sorgularıyla sınırlıdır. Komut için görevde `python.version` veya `python.platform` kaynak adını kullanın. Uygulama tek görevden sonra kapanır.

## Windows hangi işlemleri kısıtlıyor?

[Windows çalıştırıcısı](../examples/windows_box.py) her ajan kararı için yeni bir [düşük ayrıcalıklı AppContainer (LPAC)](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer) profili açar. Bu sınır Node sürecini ve onun içindeki JavaScript ajanını kapsar.

| Aşama | Kontrol |
|---|---|
| Hazırlık | Çalıştırıcı, gerekli dosyaları geçici bir dizine kopyalar. O kararın profil kimliğine bu dizinde okuma ve çalıştırma izni verir. Projenin ve çalışma alanının erişim izinleri değişmez. |
| Süreç başlatma | Windows, ajan sürecini duraklatılmış durumda oluşturur. Ana uygulama profil kimliğini, genel paket erişiminin kapalı olduğunu, izin listesini, alt süreç yasağını ve Windows Job Object üyeliğini doğrular. |
| Kaynak sınırları | Job Object tek süreç ve 256 MiB işlem belleği sınırı uygular. Çalıştırıcı altı saniyede yanıt alamazsa işi sonlandırır. |
| Erişim | Node’un Windows ağ bileşenlerini başlatması için tek ek yetki `registryRead` olur. Ağ yetkisi verilmez. Node’a yalnızca temel sistem ve geçici dizin değişkenleri aktarılır. |
| Betikten önce | Node, geçici deneme dosyasını doğrudan okumayı ve yazma izniyle açmayı, kendi betiğini yazma izniyle açmayı ve `127.0.0.1` üzerindeki test portuna bağlanmayı dener. Her girişim açıkça erişim reddiyle sonuçlanmalıdır. Eksik dosya veya zaman aşımı kabul edilmez. |
| Kapanış | Ana uygulama başarılı kararda ve hata yollarında geçici dizini ve o çalıştırmaya ait profili kaldırır. Temizlik hatasında araç çağrısı durur. Bilgisayar aniden kapanırsa veya ana uygulama zorla sonlandırılırsa geçici kalıntılar olabilir. |

Python ana uygulaması, MCP bağlantısı, yerel model ve AgentGate sunucusu bu profilin dışında çalışır. Bunlar güvenilen bileşenlerdir. Başka bir terminalden açılan ajan, tarayıcı veya masaüstü uygulaması kendiliğinden bu profile girmez. Başlatıcı kalıcı bir sistem politikası kurmaz ve bağımsız uygulamaların işlemlerini izlemez.

## Model, betik ve sunucu arasındaki sınır

- [Ana uygulama](../examples/agent_host.py) yerel modele görev metnini ve sınıflandırma talimatını gönderir. Dönen işlem türü açıkça belirtilen tek bir kaynakla eşleşmelidir. Görevin bu aşaması yerel model üzerinde çalışır. AgentGate denetimi MCP araç isteğine uygulanır.
- [Yalıtılmış çalıştırıcı](../examples/isolated_agent.py) her karar için [QuickJS/Wasm](https://github.com/justjake/quickjs-emscripten) ile yeni bir ortam açar. Betik görev metnini, işlem türünü ve araç adı ile kaynaktan oluşan teklifleri alır. Anahtarlar, geçici kodlar, araç kimlikleri ve araç yanıtları betiğe verilmez.
- [Çalıştırma katmanı](../isolated/worker.cjs) misafir betiğine dosya, ağ, yerel modül yükleyici veya süreç işlevi bağlamaz. Betik boyutu en fazla 64 KiB, bellek sınırı 8 MiB, yığın 256 KiB ve yürütme kesme eşiği 350 ms’dir. Alt süreç için ayrıca altı saniyelik zaman aşımı uygulanır. Betik çalışmazsa görev durur.
- Misafir yalnızca bir teklif sıra numarası veya vazgeçmek için `-1` döndürür. Ana uygulama bu seçimi ve güncel yetkiyi doğrular. Araç anahtarları güvenilen MCP istemcisinde kalır. Sunucu kendi kurallarını ve gerekiyorsa bağımsız onayı uygular.
- İşletim sistemi, Node, bağımlılıklar ve çalıştırıcı dosyaları güvenilir olmalıdır. Bunları ajanın değiştirebildiği bir klasöre koymayın.

Özel bir ajan betiği için `decide({task, intent, offers})` fonksiyonunu tanımlayın. Aşağıdaki komutla betiğin yerini yalnız yerel operatör seçer. Misafir kodunu doğrudan Node ile çalıştırmayın.

```powershell
.\.venv\Scripts\python.exe -B -m examples.isolated_agent --agent .\isolated\agent.js
```

## Gerçek modelle geçici prova

8765 portunu kullanan AgentGate penceresini önce kapatın. Aşağıdaki komut geçici sunucu, veritabanı, hesaplar ve dosyalar oluşturur. İlk adımda yalıtılmış Node süreci örnek dosyayı doğrudan okumayı ve yazma izniyle açmayı dener. İki girişim de engellendikten sonra aynı dosya MCP üzerinden okunur ve onayla güncellenir. Model için yerel Gemma gerekir. Testte ayrı bir inceleyici hesabını betik yönetir. Gerçek kullanımda onay kullanıcıya aittir.

```powershell
.\.venv\Scripts\python.exe -B -m checks.agent_live --isolated
```
