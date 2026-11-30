# KVKK-Guard: Privacy by Design Tabanlı Veri Saklama ve İmha Yönetim Sistemi

6698 sayılı Kişisel Verilerin Korunması Kanunu (KVKK) kapsamında kişisel verilerin sınıflandırılması, saklama sürelerinin takibi, süresi dolan verilerin otomatik olarak silinmesi/anonimleştirilmesi ve kişisel veri içermeyen denetim kayıtlarının (Audit Log) tutulmasını sağlayan web tabanlı yönetim sistemidir.

## Temel Özellikler
- **Veri Sınıfı ve Politika Yönetimi:** Veri sınıflarına özel saklama süresi ve imha yöntemi (`DELETE` veya `ANONYMIZE`) tanımlama.
- **Privacy by Design (Tasarımdan İtibaren Gizlilik):** Hassas verilerin arayüzde otomatik maskelenmesi, tek yönlü SHA-256 anonimleştirme ve kişisel veri içermeyen denetim kayıtları.
- **Otomatik Saklama ve İmha Motoru:** Saklama süresi dolan kayıtların otomatik tespiti, imhası ve canlı sunum için zaman simülasyonu.
- **KVKK Madde 7 (Unutulma Hakkı):** Veri sahibinin talebi üzerine süresi dolmamış verilerin gerekçeli olarak anında imha edilmesi.
- **Denetim Logları ve CSV Raporlama:** Değiştirilemez silme kayıtlarının görüntülenmesi ve CSV formatında dışa aktarılması.

## Kurulum ve Çalıştırma

### 1. Depoyu Klonlayın
```bash
git clone <repository-url>
cd kvkk_veri_yonetim_sistemi