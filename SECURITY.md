# Güvenlik bildirimleri · Security policy

Güvenlik açığı bildirmek için [GitHub üzerinden özel rapor gönderin](https://github.com/eypkrky/AgentGate/security/advisories/new). Hassas ayrıntıları herkese açık bir issue veya pull request içinde paylaşmayın. Özel rapor bağlantısına erişemiyorsanız yalnızca güvenli bir iletişim kanalı isteyin.

- Kullandığınız commit kimliğini, işletim sistemini ve çalışma biçimini belirtin.
- Etkilenen yetki sınırını, beklenen sonucu ve gözlediğiniz davranışı anlatın.
- Yalnızca kendi geçici ortamınızda, örnek verilerle çalışın. Anahtarları, oturum bilgilerini, kullanıcı dosyalarını ve ham günlükleri çıkartın.

Değerlendirme için güncel `main` dalını esas alıyoruz. İşlem öncesi denetimin [kapsamını](docs/LOCAL_AGENTS.md) ve [yalıtım sınırlarını](docs/ISOLATION.md) inceleyin. Bir uygulamanın keşfedilmesi, tüm araç çağrılarının denetlendiğini göstermez.

## Reporting in English

Use [GitHub private vulnerability reporting](https://github.com/eypkrky/AgentGate/security/advisories/new). If you cannot open the form, ask for a private channel without disclosing the issue. Include the affected commit, operating system, deployment mode, expected permission boundary and observed behavior. Reproduce only in an environment you control with synthetic data. Remove credentials, session identifiers, private files and raw logs.

Please check the latest `main` branch when reporting. Discovery alone does not establish enforcement. Review the [scope of client hooks](docs/LOCAL_AGENTS.md) and [Windows isolation](docs/ISOLATION.md).
