← [AgentGate](../README.md) &nbsp; / &nbsp; [Kurulum](SETUP.md) &nbsp; / &nbsp; [Karar akışı](ARCHITECTURE.md)

# Bir siparişin yolculuğu

Tüm ekranlar yerel uygulamadan, geçici bir mağaza ve test hesaplarıyla alındı. Bu akışı kendiniz denemek için `Magaza.bat` dosyasını açın.

## 1 · Sipariş oluşturun

Kıyı Kahve’de altı kahveyi kavurma derecesine göre filtreleyebilirsiniz. Bir ürünü sepete ekleyin ve **Siparişi onayla** düğmesine basın. Özel takip kodunu saklayın. Siparişe atanacak çalışanın bu koda ihtiyacı yoktur.

![Kıyı Kahve vitrini, kavurma derecesi filtreleri ve kahveler](assets/store.png)

## 2 · Destek çalışanına görev verin

Yönetici hesabında **Kullanıcılar** bölümünden bir destek çalışanı davet edin. **Ajanlar** bölümünde bu çalışana bir ajan bağlayın. **Mağaza** sayfasında ilgili siparişin yanındaki **Destek ata** düğmesiyle çalışanı ve görev süresini seçin. **Yönet** düğmesi ise siparişin hazırlık ve teslim aşamalarını değiştiren ayrı bir işlemdir.

![Yönetici hesabında açık siparişler, tutarlar ve destek atama seçenekleri](assets/orders.png)

## 3 · Aynı siparişi sorgulayın

Destek çalışanı ayrı bir tarayıcı oturumunda daveti etkinleştirir. Atanan siparişi ve ajanını seçer. **Durumu doğrula** düğmesi boş komutla doğrudan sorgu çalıştırır. [Model yapılandırıldığında](SETUP.md#model) çalışan *“Bu sipariş hangi aşamada?”* yazabilir.

Aşağıdaki panel [otomatik prova](VERIFICATION.md) sonunda 120 istek gösteriyor. Tamamlanan 80 sorgunun 68’i onay gerektirdi. **Onay gerekli** ilk kararı, **Tamamlandı** ise sonraki işlem sonucunu gösterir.

![Toplam 120 talep, 80 tamamlanan, 40 engellenen işlem bulunan panel](assets/home.png)

## 4 · Onayın nedenini inceleyin

**İşlemler → İncele** ekranında bu çalışan son on dakikada dördüncü farklı siparişini sorguluyor. Prova için belirlenen onay sınırı dört. İkinci bir hesap görevi doğruluyor. Çalışan isteği yürüttüğünde sunucu yetkiyi tekrar kontrol edip sipariş durumunu getiriyor. Denetçi daha sonra işleme bir etiket veriyor.

<p align="center">
  <img src="assets/decision.png" alt="Risk puanı 75, politika sürümü 2 ve onaydan etiketlemeye kadar altı olay" width="840">
</p>

Bu örnekteki **75/100** kuralın verdiği risk puanıdır. Yüzde 75 kötüye kullanım olasılığı anlamına gelmez. [Varsayılan eşikler ve karar mantığı →](ARCHITECTURE.md)
