← [AgentGate](../README.md) &nbsp; / &nbsp; [Güvenlik duvarı](FIREWALL.md) &nbsp; / &nbsp; [Kurulum](SETUP.md) &nbsp; / &nbsp; [Karar akışı](ARCHITECTURE.md)

# Bir isteğin güvenlik duvarından yolculuğu

Bu akışı kendiniz denemek için `AgentGate.bat` dosyasını açın veya `Pilot-Kontrol.bat` ile 120 istekli otomatik provayı çalıştırın.

## 1 · Panelde güvenlik duvarı ve yetkileri hazırlayın

Yönetici hesabında **Güvenlik duvarı** sekmesinden özel glob kuralları ekleyebilir, canlı DLP/injection simülatörünü deneyebilir ve kirli oturumları izleyebilirsiniz. **Kullanıcılar** bölümünden bir destek çalışanı davet edip **Ajanlar** bölümünden ona bir ajan bağlayın.

## 2 · Aynı görevi sorgulayın

Destek çalışanı ayrı bir tarayıcı oturumunda daveti etkinleştirir. Atanan siparişi veya araç yetkisini seçip isteği gönderir.

Aşağıdaki panel [otomatik prova](VERIFICATION.md) sonunda 120 istek gösteriyor. Tamamlanan 80 sorgunun 68’i onay gerektirdi.

![Toplam 120 talep, 80 tamamlanan, 40 engellenen işlem bulunan panel](assets/home.png)

## 3 · Onayın nedenini inceleyin

**İşlemler → İncele** ekranında karar gerekçesi, risk puanı, eşleşen güvenlik duvarı kuralı, DLP bulgu türleri ve oturum taint uyarısı görünür. İkinci bir hesap görevi doğrular.

<p align="center">
  <img src="assets/decision.png" alt="Risk puanı 75, politika sürümü 2 ve onaydan etiketlemeye kadar altı olay" width="840">
</p>

Bu örnekteki **75/100** kuralın verdiği risk puanıdır. Yüzde 75 kötüye kullanım olasılığı anlamına gelmez. [Varsayılan eşikler ve karar mantığı →](ARCHITECTURE.md)
