← [AgentGate](../README.md) · [Güvenlik duvarı](FIREWALL.md) · [Doğrulama](VERIFICATION.md)

# Yalıtılmış yerel ajan

Bu özellik özellikle AgentGate üzerinden yürütülecek tek bir görevi olan JavaScript ajanları içindir. [Örnek ajan](../isolated/agent.js), kendisine sunulan araçlardan birini seçer veya işlemi reddeder. Dosya ve komut işlemlerini yalnızca AgentGate sunucusu gerçekleştirir.

## Windows’ta deneme

1. Standart kurulumu ve Node.js ile npm kurulumunu tamamlayın. Proje klasöründe ilk kurulum için `npm.cmd ci --ignore-scripts --prefix isolated` komutunu kullanabilirsiniz. [Yalitilmis-Ajan.bat](../Yalitilmis-Ajan.bat) paket eksikse aynı kurulumu yapar.
2. [AgentGate.bat](../AgentGate.bat) ile yerel sunucuyu açın. Yerel modelin `127.0.0.1:8080/v1` adresinde kullanılabildiğini kontrol edin. Model dosyası indirilmez.
3. Yönetici hesabından bir destek çalışanına ait bir ajan seçin. **Ajanlar → API anahtarı** ile oluşturduğunuz anahtarı koruyun. Etkin bir anahtarı yenilemek eski erişimleri iptal eder.
4. **Araç yetkileri** ekranından örneğin `ornek.txt` için `files.read` yetkisi verin. Destek çalışanı oturumunda yetki ayrıntılarından ajan kimliğini alın ve **Geçici erişim ver** seçeneğini kullanın. Destek oturumunu açık tutun.
5. **Yalitilmis-Ajan.bat** dosyasını açın. Kimliği ve iki gizli bilgiyi yalnız yerel terminalde girin. Örnek görev olarak “ornek.txt dosyasını oku.” yazın. Dosya adını tam belirtin. Yazma işlemlerinde yeni metin ayrı sorulur. Görev metnine anahtar, kişisel veri veya dosya içeriği koymayın.
6. Bir inceleme gerekiyorsa yetkili başka bir hesap onay kutusunu kullanır. Çalıştırıcı en fazla 240 saniye bekler. Yetki süresi önce dolabilir. Sonuç belirsizse yeni istek göndermeden önce **İşlemler** ekranını kontrol edin.

Çalıştırıcı tek araç yetkisini ve **Tüm yetkiler (MCP Firewall)** seçeneğini destekler. Araçlar dosya okuma, oluşturma, güncelleme, karantina ve izin verilen Python bilgisi sorgularıyla sınırlıdır. Komut için görevde `python.version` veya `python.platform` kaynak adını kullanın. Uygulama tek görevden sonra kapanır.

## Model, betik ve sunucu arasındaki sınır

- [Ana uygulama](../examples/agent_host.py) yerel modele görev metnini ve sınıflandırma talimatını gönderir. Dönen işlem türü açıkça belirtilen tek bir kaynakla eşleşmelidir. Görevin bu aşaması yerel model üzerinde çalışır. AgentGate denetimi MCP araç isteğine uygulanır.
- [Yalıtılmış çalıştırıcı](../examples/isolated_agent.py) her karar için [QuickJS/Wasm](https://github.com/justjake/quickjs-emscripten) ile yeni bir ortam açar. Betik görev metnini, işlem türünü ve araç adı ile kaynaktan oluşan teklifleri alır. Anahtarlar, geçici kodlar, araç kimlikleri ve araç yanıtları betiğe verilmez.
- [Çalıştırma katmanı](../isolated/worker.cjs) misafir betiğine dosya, ağ, yerel modül yükleyici veya süreç işlevi bağlamaz. Betik boyutu en fazla 64 KiB, bellek sınırı 8 MiB, yığın 256 KiB ve yürütme kesme eşiği 350 ms’dir. Alt süreç için ayrıca altı saniyelik zaman aşımı uygulanır. Betik çalışmazsa görev durur.
- Misafir yalnızca bir teklif sıra numarası veya vazgeçmek için `-1` döndürür. Ana uygulama bu seçimi ve güncel yetkiyi doğrular. Araç anahtarları güvenilen MCP istemcisinde kalır. Sunucu kendi kurallarını ve gerekiyorsa bağımsız onayı uygular.
- İşletim sistemi, Node, Python, yerel model sunucusu ve çalıştırıcı dosyaları güvenilen katmandadır. Bunları misafir betiğinin yazabileceği klasöre koymayın. Bu işlem tüm Windows uygulamalarını kısıtlamaz. Bağımsız terminali, tarayıcısı veya dosya erişimi olan diğer ajanlar için ayrı işletim sistemi yetkileri gerekir.

Özel bir ajan betiği için `decide({task, intent, offers})` fonksiyonunu tanımlayın. Aşağıdaki komutla betiğin yerini yalnız yerel operatör seçer. Misafir kodunu doğrudan Node ile çalıştırmayın.

```powershell
.\.venv\Scripts\python.exe -B -m examples.isolated_agent --agent .\isolated\agent.js
```

## Gerçek modelle geçici prova

8765 portunu kullanan AgentGate penceresini önce kapatın. Aşağıdaki komut geçici sunucu, veritabanı, hesaplar ve dosyalar oluşturur. Model için yerel Gemma gerekir. Testte ayrı bir inceleyici hesabını betik yönetir. Gerçek kullanımda onay kullanıcıya aittir.

```powershell
.\.venv\Scripts\python.exe -B -m checks.agent_live --isolated
```
