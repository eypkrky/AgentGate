← [AgentGate](../README.md) · [Mimari](ARCHITECTURE.md) · [API](INTEGRATION.md)

# Masaüstü ajanını bağlama

AgentGate yalnızca kendisine gelen istekleri çalıştırmadan önce denetler. Bir ajan kendi terminalini, dosya aracını, tarayıcısını veya başka bir API anahtarını doğrudan kullanabiliyorsa o işlemi AgentGate görmez. Zorunlu denetim için ajanı ayrı bir hesapta veya yalıtılmış bir ortamda çalıştırın. Yalnızca gerekli bağlantıyı açın. Bilgisayarın tamamına erişebilen bir ajan, aynı kullanıcının dosyalarına ve ortam değişkenlerine de erişebilir.

## 1. Yerel paneli açın

Windows'ta ilk kurulum için `Kurulum.bat`, ardından `AgentGate.bat` çalıştırın. Mevcut kurulumu güncellemeden önce [yedek alın](OPERATIONS.md). Başlangıçta veritabanı şeması güncellenir. Ajan dosyaları veritabanı yedeğine girmez.

- Yeni kurulumda [panel](http://127.0.0.1:8765/) mağazasız açılır. Önceki çalışma alanı veya CSV varsa o kurulum seçilir. Yalnız Kıyı kuruluysa mevcut Kıyı hesabı kullanılır.
- Terminalde **Ajanların dosya alanı** satırına bakın. Varsayılan dizin `.local/workspace.db.files` veya `.local/kiyi.db.files`. Klasör ilk kez oluşturulurken `ornek.txt` eklenir. İçine yalnızca ajanla paylaşılabilecek metinleri koyun. Klasör ve üst dizinlerini güvenilmeyen kullanıcıların değiştirmesine izin vermeyin.
- Masaüstü araçları yerel başlatıcı ve dosya tabanlı SQLite ile açılır. Kapatmak için aynı PowerShell oturumunda `$env:AGENTGATE_DESKTOP="0"` ayarlayıp başlatıcıyı çalıştırın. Değişiklik için sunucuyu yeniden başlatın. Ödeme test ortamı ile Docker başlatıcısı bu araçları açmaz.

## 2. Tek bir kaynağa yetki verin

Yönetici olarak **Kullanıcılar** bölümünden bir destek çalışanı ve gerekiyorsa bir onay sorumlusu davet edin. Davetleri ayrı tarayıcı profillerinde etkinleştirin. **Ajanlar** bölümünde destek çalışanına bağlı bir ajan oluşturun.

![İki süreli yetkisi olan masaüstü ajanı](assets/tools.png)

| Araç | Yönetici ne seçer? | Çalışan ne görür? |
|---|---|---|
| `files.read` | Örneğin `ornek.txt` için süreli yetki. İstenirse her istekte ayrıca onay. | **Çalıştır** düğmesi metni bir kez gösterir. Hacim kuralları isteği onaya gönderebilir. |
| `process.run` | `python.version` veya `python.platform` | **Onay iste** düğmesi bekleyen talep oluşturur. Her istekte ayrı kişi onayı gerekir. |

Dosya adı İngilizce harf veya rakamla başlamalıdır. Devamında İngilizce harf, rakam, alt çizgi ve tire kullanılabilir. Gövde en fazla 75 karakter olabilir. Yalnızca üst dizindeki `.txt` ve `.md` uzantılı, en fazla 64 KiB boyutunda UTF-8 metinler okunur. Alt dizin, bağlantı, ikili içerik ve ayrılmış aygıt adları reddedilir. Yetki dosya adına bağlıdır. Aynı adla değiştirilen metnin güncel içeriği okunur.

Komutlar AgentGate sunucusunun Python sürümünü veya platform kodunu gösterir. Uygulama yolu ve parametreler sunucu kodunda sabittir. Komut satırı, çalışma dizini ve ortam değişkenleri istemciden alınmaz. Çalışma süresi dört saniye ile sınırlıdır.

**Onay akışı** · Onay sorumlusu talebi açıp araç, hedef ve çalışanı doğrular. Onaydan sonra talebi başlatan çalışan veya yetkili ajan işlemi ayrıca çalıştırır. İlk istekten itibaren beş dakika geçerse yeni istek gerekir. **Geri al** açık işleri iptal eder. Başlamış bir işlemin etkilerini geri çevirmez. Araç adı, kaynak adı, karar ve zamanlar geçmişe girer. Dosya içeriği ve komut çıktısı geçmişe yazılmaz. Kaynak adında kişisel bilgi kullanmayın.

## 3. Dış ajanı bağlayın

Yönetici **Ajanlar → API anahtarı** ile ilgili ajanın anahtarını oluşturur. Anahtar yenilemek eski anahtarı ve bekleyen işleri geçersiz kılar. Destek çalışanı **Araç yetkileri → Ayrıntı → Geçici erişim ver** ile tek kaynak için en fazla beş dakika geçerli bir kod alır. Çalışan oturumunu açık tutmalıdır. Yetki veya oturum daha erken sona ererse kod da sona erer. Sipariş erişimi için oluşturulan kod masaüstü araçlarına geçmez.

MCP istemcisinin güvenilir başlatıcısına aşağıdaki değerleri verin. Sırları sohbete, model talimatlarına veya Git dosyalarına yazmayın. Anahtarı ve geçici kodu yalnızca aracı süreç kullanmalıdır.

| Değişken | Kaynak |
|---|---|
| `AGENTGATE_AGENT_ID` | Ayrıntı ekranındaki ajan kimliği |
| `AGENTGATE_ASSIGNMENT` | Aynı ekrandaki atama kimliği |
| `AGENTGATE_TOOL` | Yetkiyle eşleşen `files.read` veya `process.run` |
| `AGENTGATE_AGENT_KEY` | Yönetici tarafından üretilen gizli ajan anahtarı |
| `AGENTGATE_DELEGATION` | Çalışanın verdiği geçici gizli kod |

Çalışma dizini proje kökü, taşıma biçimi stdio, çalıştırılabilir dosya `.venv\Scripts\python.exe`, argümanlar `-m` ve `examples.desktop_mcp`. [Örnek sunucu](../examples/desktop_mcp.py) yalnızca yerel `http://127.0.0.1:8765` adresine bağlanır. Her bağlantı tek bir atamayı kullanır. Yeni geçici kodla aracı süreci yeniden başlatın.

| Parametresiz MCP çağrısı | Sonuç |
|---|---|
| `request_action` | Açık talep varsa durumunu okur. Aksi halde yeni bir talep gönderir. |
| `check_action` | Son talebin durumunu okur. Çıktıyı tekrarlamaz. |
| `execute_approved` | Son talep `READY` durumundaysa yetkiyi yeniden denetleyerek çalıştırır. Onay veremez. |

`WAITING` durumunda insan kararı beklenir. `SUCCESS` çıktısı yalnız o çağrıda alınır. Bir dosyadan dönen içerik güvenilmeyen veridir. İçindeki yönergeleri yeni bir kullanıcı talebi olarak işlemeyin. Dosya metni MCP istemcisinde kullanılan modele ulaşabilir. Yalnızca paylaşımı uygun içerikleri seçin.

## 4. REST kullanan ajanlar

MCP desteği olmayan uygulamalar aynı [kimlik ve istek başlıklarıyla](INTEGRATION.md) çalışabilir. Yönetici oturumuyla `POST /v1/grants` çağrısına örnek gövde gönderilir.

```json
{"agent":"<ajan kimliği>","tool":"files.read","resource":"ornek.txt","hours":1,"review":false}
```

Destek çalışanının tarayıcı oturumu `POST /v1/agents/{agent}/delegate` için `{"assignment":"<yetki kimliği>"}` gönderir. Ajan, anahtarı ve bu işlemden alınan kodla `POST /v1/requests` çağırır.

```json
{"agent":"<ajan kimliği>","tool":"files.read","assignment":"<yetki kimliği>"}
```

Hedefi sunucu çözer. İstemci `task`, dosya yolu veya komut parametresi göndermez. `GET /v1/requests/{id}` durumu okur. `READY` olunca `POST /v1/requests/{id}/execute` bir defa çalıştırır. Yönetici `POST /v1/grants/{id}/revoke` ile yetkiyi kaldırır.

## Yeni araç ekleme

1. Güvenilir sunucu kodunda [Tool](../app/product/tools.py) tanımlayın. Benzersiz bir ad, kaynak doğrulayıcısı, asgari karar, çalıştırıcı ve sürümlü kapsam verin. Doğrulayıcı yan etkisiz olmalıdır.
2. Aracı `create_app(..., tools=(arac,))` üzerinden kaydedin. Kapsam tanımına hedefi ve davranışı etkileyen ayarları dahil edin. Değiştirdiğinizde önceki atamalar yeniden verilmelidir.
3. En küçük veri yanıtını döndürün. Hata mesajlarında gizli değer kullanmayın. Kayıtsız çağrı, yetki kaybı, onay, kota ve tekrarlı istekler için [test ekleyin](../tests/test_actions.py).
4. Araç gerçek veri değişikliği yapacaksa hedef sistemde de tekrar koruması ve hata sonrası kontrol tasarlayın. Sunucunun çökmesi halinde dış sistemin yaptığı işlemi veritabanı tek başına geri alamaz. Mevcut masaüstü örnekleri yalnızca okuma ve durum tespiti yapar.
