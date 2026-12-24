← [AgentGate](../README.md) &nbsp; / &nbsp; [İstemci sözleşmesi](INTEGRATION.md) &nbsp; / &nbsp; [Doğrulama](VERIFICATION.md)

# Bir ajan isteğinin yaşam döngüsü

Uygulama tek mağaza için çalışır. Geçerli araç `orders.get_status`. İstemci bir ajan ve atama seçer. Sipariş kimliğini sunucu, oturum sahibinin geçerli atamasından alır.

```mermaid
flowchart TD
    A["Destek paneli · Python istemcisi · MCP"] --> B["POST /v1/requests"]
    B --> C{"Kimlik, atama, kota ve politika"}
    C -->|BLOCK| D["Reddi kaydet ve dur"]
    C -->|Diğer kararlar| E{"Türkçe komut var mı?"}
    E -->|Evet| F["Model önerisini doğrula"]
    E -->|Hayır| G{"Onay gerekiyor mu?"}
    F -->|orders.get_status| G
    F -->|Belirsiz veya desteklenmiyor| H["Açıklama iste veya dur"]
    G -->|APPROVAL| I["Ayrı inceleyici karar verir"]
    I -->|Ret veya süre sonu| J["Talebi kapat"]
    I -->|Onay ve çalışanın yürütme isteği| K["Yetkiyi ve kotayı tekrar kontrol et"]
    G -->|ALLOW veya MONITOR| L["Atanmış siparişi oku"]
    K -->|Geçerli| L
    K -->|Yetki veya kota değişti| J
    L --> M["Durumu çalışana ilet ve sonucu kaydet"]
```

## Erişime kim karar veriyor?

- **Destek çalışanı** kendisine atanmış sipariş için sorgu yapar. Harici ajan ayrıca kendi anahtarını ve çalışan tarafından verilen kısa süreli yetkiyi sunar.
- **Sunucu** mağazayı, rolü, ajan sahibini, atamanın geçerliliğini ve kotayı kontrol eder. Aynı iş için yinelenen istek anahtarı ikinci teslim oluşturmaz.
- **Model** yalnızca komut varsa devreye girer. Öneri `orders.get_status`, `clarify` veya `unsupported` olabilir. Modelin serbest argüman vererek bir sipariş seçebileceği alan yoktur.
- **Onay sorumlusu** gerekçeli karar verir. Onay alan çalışan beş dakikalık işlem süresi içinde isteği yeniden çalıştırır. Oturum, ajan, atama, politika sürümü ve güncel kota tekrar denetlenir.
- **Denetçi** sonuçlanmış işleri etiketleyebilir. Bir işlemi yapan veya onaylayan kişi aynı işlem için bağımsız etiket veremez.

## Politika ve ölçüm

İlk kurulumda on dakikalık pencerede 12. farklı sipariş izlemeye, 18. farklı sipariş onaya gider. 20 farklı siparişin üzeri veya 60 çağrıdan sonraki yeni istek engellenir. Yetki eksikliği tek başına engel oluşturur. Ek risk kuralları daha sıkı bir karar üretebilir.

[Otomatik prova](../checks/pilot.py) bu eşikleri daha az siparişle sınamak için ayrı veritabanında 2, 4, 6 ve 60 değerlerini kullanır. [Makine öğrenmesi deneyi](../app/product/experiment.py) çevrimdışı karşılaştırma yapar. Deneyin çıktıları politika kararını değiştirmez.

## Kod haritası

| Bölüm | Başlangıç dosyaları |
|---|---|
| Uygulama ve yerel kurulum | [main.py](../app/product/main.py) · [manage.py](../app/product/manage.py) |
| Oturum, davet ve kurumsal kimlik | [auth.py](../app/product/auth.py) · [oidc.py](../app/product/oidc.py) |
| Karar, davranış ve onay | [gateway.py](../app/product/gateway.py) · [behavior.py](../app/product/behavior.py) · [decisions.py](../app/services/decisions.py) |
| Model ve harici istemci | [planner.py](../app/product/planner.py) · [Python örneği](../examples/request_status.py) · [MCP aracı](../examples/agentgate_mcp.py) |
| Sipariş ve ödeme | [shop.py](../app/product/shop.py) · [source.py](../app/product/source.py) · [payments.py](../app/product/payments.py) |
| Kayıt ve kurtarma | [store.py](../app/product/store.py) · [şema geçişleri](../app/product/migrations/versions/) · [backup.py](../app/product/backup.py) |
| Tarayıcı arayüzleri | [Yönetim](../app/product/web/) · [Mağaza](../app/product/storefront/) |

## Verinin sınırı

Sipariş kaynağı Kıyı Kahve, iki sütunlu CSV veya yapılandırılmış WooCommerce olabilir. Mağaza kendi siparişlerini, ürünlerini ve durum geçmişini saklar. AgentGate işlem geçmişinde karar, gerekçe ve olaylar görünür. Siparişin anlık durumunu yeniden görmek için yeni bir yetkili sorgu gerekir.

Bir işlem yarım kaldığında sunucu uzaktaki çağrıyı otomatik tekrarlamaz. Bilinmeyen sonuçları [işletim kılavuzuyla](OPERATIONS.md) inceleyin. Başka kanallardan doğrudan mağazaya bağlanabilen istemciler bu denetimin dışında kalır.
