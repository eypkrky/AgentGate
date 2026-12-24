← [AgentGate](../README.md) &nbsp; / &nbsp; [İstemci sözleşmesi](INTEGRATION.md) &nbsp; / &nbsp; [Doğrulama](VERIFICATION.md)

# Bir ajan isteğinin yaşam döngüsü

Her kurulum kendi kullanıcılarını, ajanlarını, güvenlik duvarı kurallarını ve politikalarını yönetir. Ajan, araç adı ve atama kimliği sunar. Sunucu [araç kaydından](../app/product/tools.py) çalıştırıcıyı, veritabanından yetkili hedefi seçer. [Masaüstü araçları](ACTIONS.md), [MCP proxy](FIREWALL.md) ve sipariş sorgusu aynı güvenlik duvarı karar akışını kullanır.

```mermaid
flowchart TD
    A["Destek paneli · Python istemcisi · MCP"] --> B["POST /v1/requests"]
    B --> C{"Kimlik, atama, kota ve politika"}
    C -->|BLOCK| D["Reddi kaydet ve dur"]
    C -->|Diğer kararlar| E{"Türkçe sipariş sorusu var mı?"}
    E -->|Evet| F["Model önerisini doğrula"]
    E -->|Hayır| G{"Onay gerekiyor mu?"}
    F -->|orders.get_status| G
    F -->|Belirsiz veya desteklenmiyor| H["Açıklama iste veya dur"]
    G -->|APPROVAL| I["Ayrı inceleyici karar verir"]
    I -->|Ret veya süre sonu| J["Talebi kapat"]
    I -->|Onay ve çalışanın yürütme isteği| K["Yetkiyi ve kotayı tekrar kontrol et"]
    G -->|ALLOW veya MONITOR| L["Yetkili aracı sabit hedefte çalıştır"]
    K -->|Geçerli| L
    K -->|Yetki veya kota değişti| J
    L --> M["Yetkiyi tekrar kontrol et, yanıtı ilet ve işlem durumunu kaydet"]
```

## Yönetilen Windows ajanı

[Windows başlatıcısı](ISOLATION.md) yukarıdaki akışın MCP girişini kullanır. Yerel model görevi sınıflandırır. Python istemcisi işlem türünü görevde adı açıkça belirtilen kaynakla eşleştirir. [Windows katmanı](../examples/windows_box.py) ayrı bir düşük ayrıcalıklı AppContainer profili oluşturur. Profil doğrulaması ve dosya ile ağ erişimi kontrolleri geçince [Node çalıştırıcısı](../isolated/worker.cjs) ajan betiğini QuickJS içinde yürütür.

Betik yalnızca bir araç sıra numarası veya vazgeçme kararı döndürür. Python istemcisi seçimi ilk eşleşmeyle ve güncel yetkilerle karşılaştırır. Herhangi bir uyuşmazlıkta araç çağrısı yapılmaz. Sunucu yalnızca kendi aldığı istekleri kaydeder. Windows’un doğrudan reddettiği erişim denemeleri sunucuda işlem kaydı oluşturmaz.

[Harici ajan](EXTERNAL_AGENTS.md) aynı karar ve onay yolunu kullanır. [Başlatıcı](../examples/windows_external.py) aynı profil altında önce güvenilen bir erişim denemesi yürütür, sonra tek dosyalık programı başlatır. İki süreç de ayrı ayrı doğrulanır. Dış program yalnızca görevde eşleşen kaynağa ait araç seçeneklerini görür. Harici program, araç sonucu ile yazılacak metne erişemez.

## Erişime kim karar veriyor?

- **Destek çalışanı** atanmış araç ve kaynak için istek gönderir. Harici ajan ayrıca kendi anahtarını ve çalışan tarafından verilen kısa süreli yetkiyi sunar.
- **Sunucu** araç kaydını, kapsamı, rolü, ajan sahibini, atamanın geçerliliğini ve kotayı kontrol eder. Aynı iş için yinelenen istek anahtarı ikinci teslim oluşturmaz.
- **Sunucudaki yerel planlayıcı** yalnızca Türkçe sipariş komutlarında devreye girer. Öneri `orders.get_status`, `clarify` veya `unsupported` olabilir. Modelin serbest argüman vererek bir sipariş seçebileceği alan yoktur.
- **Onay sorumlusu** gerekçeli karar verir. Onay alan çalışan beş dakikalık işlem süresi içinde isteği yeniden çalıştırır. Oturum, ajan, atama, politika sürümü ve güncel kota tekrar denetlenir.
- **Denetçi** sonuçlanmış işleri etiketleyebilir. Bir işlemi yapan veya onaylayan kişi aynı işlem için bağımsız etiket veremez.

## Araçların sınırları

`Registry` kayıtlı araçlardan birini bulur ve çalıştırmadan hedefi doğrular. Eski sipariş atamaları `assignments` içinde kalır. Diğer yetkiler `tool_grants` içinde ajana, çalışana, kaynağa ve süreye bağlıdır. Hedef veya araç kapsamı değişirse eski yetki ile işlem çalışmaz. `Action.floor` kota, araç ve yönetici şartlarından en sıkı olanı seçer. Yetki eksikliği, tanımsız araç ve serbest argümanlar çalıştırma aşamasına geçemez.

`logins.grant_id` dış masaüstü oturumunu tek bir atamayla sınırlar. Önceki dış oturumların erişimi siparişlerle sınırlı kalır. Yönetici ve onay işlemleri insan oturumu gerektirir. Sunucunun dışından açılan terminaller ve doğrudan API bağlantıları bu mimarinin dışında kalır.

### İçerik onayı

`files.create` ve `files.update` yalnız `arguments.text` alanını kabul eder. `Tool.prepare` kapsam ve kota kontrollerinden sonra değiştirilemeyen bir [taslak](../app/product/proposals.py) üretir. Yazma araçlarının asgari kararı `APPROVAL` olmalıdır. Her onay belirli bir işin taslak kimliğine bağlanır. Onaylama ve çalıştırma ayrı işlemlerdir. İçerik veritabanına yazılmaz. Tek yerel süreç en fazla 128 etkin taslak tutar. Onay süresi beş dakikadır.

`execute_write` önce kalıcı `RUNNING` kaydını alır. Son yetki kontrolü ve dosyayı yazma işlemi aynı veritabanı kilidi altında yapılır. Güncelleme sırasında eski sürüm, dosya kimliği ve tam içerik kontrol edilir. İki AgentGate işlemi aynı eski sürümün üzerine yazamaz. Dosya sistemi ile veritabanı ayrı çalışır. Sunucu yazma sırasında kesilirse işlemi otomatik olarak yinelemez. [İşletim sınırları](ACTIONS.md#dosya-yazma-denemesi) özellikle aynı dizinde dışarıdan düzenleme yapılırken önemlidir.

### Dosya sürümleri

[Sürüm arşivi](../app/product/versions.py) işlemle birlikte `PENDING` kayıtlarını ayırır. `file_versions` tablosunda çalışma alanı, dosya adı, sürüm dizisi, sıra numarası, içerik özeti ve işlem kimliği bulunur. Metinler rastgele kimlikli dosyalarda saklanır. Yazılacak sürüm diske kaydedilip okunarak doğrulanır. Eski içerik için doğrulanmış bir kopya gerekir. İlk düzenleme bu kopyayı oluşturur. Hedefteki sonuç doğrulanınca kayıtlar `READY` olur. Başarısız girişimler sürüm listesine girmez.

[Yönetici API’si](../app/product/version_api.py) güncel kimliği, dosya özelliklerini, içeriğin SHA-256 özetini ve iki kaydın aynı dosya geçmişinden geldiğini denetler. `ROLLBACK` kaydı kaynak sürümün kimliğini taşır. Kalıcı işlem kaydı, dosyanın yayımlanmasıyla eski ajan yetkilerinin kapatılması arasında bir kesinti olsa bile erişimi durdurur. Başlangıçta bekleyen kayıtlar diskteki sonuçla karşılaştırılır. Kurtarma sırasında tekrar yazma yapılmaz.

### Karantina kaydı

[Dosya karantinası](../app/product/quarantine.py) ayrı bir `files.delete` yetkisi kullanır. İnceleme için anlık sürüm bellekte tutulur. Onay ve çalıştırma sırasında dosyanın kimliği ve baytları tekrar karşılaştırılır. Her sürüme rastgele bir kayıt kimliği ayrılır. `quarantine_items` tablosunda dosya adı, SHA-256 özeti, boyut, zaman, çalışma alanı ve işlem kimliği saklanır. İçerik ayrılmış alt klasörde kalır.

| Durum | Anlamı |
|---|---|
| `MOVING` | Kurtarma kaydı kalıcı hâle geldi. Taşıma sonlandırılamadıysa kayıt doğrulanarak kurtarılabilir. |
| `HELD` | Onaylanan dosya çalışma alanından kaldırıldı. |
| `RESTORING` | Yönetici geri yüklemeyi başlattı. Aynı ada yönelik ajan istekleri engellenir. |
| `RESTORED` | Dosya özgün adına döndü ve eski yetkiler kapatıldı. |
| `CHECK` | Kesinti sonrasında otomatik doğrulama yapılamadı. Yönetici incelemesi gerekir. |
| `FAILED` | Karantinaya taşıma başarısız oldu. |

Yeniden başlatmada [kurtarma kodu](../app/product/recovery.py) yarım kalan geri yüklemeleri inceler. Disk işlemini tekrar etmez. [Yönetici uçları](../app/product/admin.py) dosyayı yalnızca kayıtlı ada ve kayıtlı çalışma alanına geri taşır. Karantina kaydı normal işlem geçmişinden bağımsızdır.

## Politika ve ölçüm

İlk kurulumda on dakikalık pencerede 12. farklı kaynak izlemeye, 18. farklı kaynak onaya gider. 20 farklı kaynağın üzeri veya 60 çağrıdan sonraki yeni istek engellenir. Yetki eksikliği tek başına engel oluşturur. Ek risk kuralları daha sıkı bir karar üretebilir.

[Otomatik prova](../checks/pilot.py) bu eşikleri daha az siparişle sınamak için ayrı veritabanında 2, 4, 6 ve 60 değerlerini kullanır. [Makine öğrenmesi deneyi](../app/product/experiment.py) çevrimdışı karşılaştırma yapar. Deneyin çıktıları politika kararını değiştirmez.

## Kod haritası

| Bölüm | Başlangıç dosyaları |
|---|---|
| Uygulama ve yerel kurulum | [main.py](../app/product/main.py) · [manage.py](../app/product/manage.py) |
| Oturum, davet ve kurumsal kimlik | [auth.py](../app/product/auth.py) · [oidc.py](../app/product/oidc.py) |
| Araç kaydı ve masaüstü | [proposals.py](../app/product/proposals.py) · [tools.py](../app/product/tools.py) · [desktop.py](../app/product/desktop.py) · [MCP bağlantısı](../examples/desktop_mcp.py) |
| Güvenlik duvarı, DLP ve proxy | [firewall.py](../app/product/firewall.py) · [inspector.py](../app/product/inspector.py) · [mcp_proxy.py](../app/product/mcp_proxy.py) · [Çoklu yetkili MCP](../examples/firewall_mcp.py) |
| Karar, davranış ve onay | [gateway.py](../app/product/gateway.py) · [behavior.py](../app/product/behavior.py) · [decisions.py](../app/product/decisions.py) |
| Model ve harici istemci | [planner.py](../app/product/planner.py) · [Python örneği](../examples/request_status.py) · [MCP aracı](../examples/agentgate_mcp.py) |
| Sipariş kaynağı | [source.py](../app/product/source.py) |
| Kayıt ve kurtarma | [store.py](../app/product/store.py) · [şema geçişleri](../app/product/migrations/versions/) · [backup.py](../app/product/backup.py) |
| Tarayıcı arayüzü | [Yönetim paneli](../app/product/web/) |

## Verinin sınırı

Sipariş kaynağı iki sütunlu CSV veya yapılandırılmış WooCommerce olabilir. AgentGate işlem geçmişinde karar, gerekçe ve olaylar görünür. Siparişin anlık durumunu yeniden görmek için yeni bir yetkili sorgu gerekir.

Bir işlem yarım kaldığında sunucu uzaktaki çağrıyı otomatik tekrarlamaz. Bilinmeyen sonuçları [işletim kılavuzuyla](OPERATIONS.md) inceleyin. Başka kanallardan doğrudan mağazaya bağlanabilen istemciler bu denetimin dışında kalır.
