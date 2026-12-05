# KTA Çalışma Kartı Resimli Kullanım ve Eğitim Kılavuzu Tasarım Dokümanı

**Tarih:** 2026-12-05
**Durum:** Implemented (Rol Bazlı Kapsam Ayrımı & Sadeleştirme v2.1)
**Dal:** `main`
**Kapsam:**
- **Kart Oluşturma (Son Kullanıcı):** `erpnextkta/www/docs/calisma-karti-olusturma.html` + `KTA-Calisma-Karti-Olusturma-Kilavuzu.pdf`
- **Operatör Kullanımı (Son Kullanıcı):** `erpnextkta/www/docs/calisma-karti.html` + `KTA-Calisma-Karti-Operator-Kilavuzu.pdf`
- **Kalite İşlemleri (Son Kullanıcı):** `erpnextkta/www/docs/calisma-karti-kalite.html` + `KTA-Calisma-Karti-Kalite-Kilavuzu.pdf`
- **Sistem / Environment Ayarları (Yönetici & Teknik):** `erpnextkta/www/docs/calisma-karti-ayarlar.html`
- **Portal Navigasyonu & Görseller:** `erpnextkta/www/docs/kta_docs_base.html`, `erpnextkta/www/docs/index.html`, `erpnextkta/public/docs/calisma-karti/*.png` (12 ekran görüntüsü)

---

## 1. Amaç ve Rol Bazlı Kapsam Ayrımı

KTA üretim sahasında farklı rollerin ihtiyaçlarını net biçimde ayırmak için tek parça karma doküman yerine **3 ayrı sade son kullanıcı kılavuzu** ve **1 yönetici/teknik sistem ayarları rehberi** oluşturulmuştur:

1. **Kart Yaratma Kılavuzu (`/docs/calisma-karti-olusturma`):** Yeni Çalışma Kartı açan operatörler ve hat sorumluları içindir (`5` web slaytı, `4` sayfalık A4 PDF).
2. **Operatör Kullanım Kılavuzu (`/docs/calisma-karti`):** Günlük kart kullanımı (liste, başlatma, duruş, alt işlem, hurda, günlük bakım/arıza, bitir ve vardiya sonu) içindir (`9` web slaytı, `8` sayfalık A4 PDF).
3. **Kalite İşlemleri Kılavuzu (`/docs/calisma-karti-kalite`):** Kalite kontrol teknisyenleri ve sorumluları için kart listesi kalite renkleri, alt operasyon bazlı onay/red, `%100` vs örnekleme kapanışı ve Krimp / IDC / Enjeksiyon / Barkod ölçüm protokolleri içindir (`6` web slaytı, `5` sayfalık A4 PDF).
4. **Sistem Ayarları & Environment Rehberi (`/docs/calisma-karti-ayarlar`):** Yalnızca sistem yöneticileri ve üst düzey yöneticiler için konfigürasyon alanları, arka plan zamanlanmış görevleri (cron), ERPNext çekirdek bağımlılıkları ve teknik davranışları içerir.

### 1.1 Son Kullanıcı Kılavuzlarında Yasaklı Teknik Terimler Politikası

3 son kullanıcı web sayfası (`calisma-karti-olusturma.html`, `calisma-karti.html`, `calisma-karti-kalite.html`) ve bunların 3 A4 PDF kitapçığında **hiçbir teknik/environment/DocType/kod terimi yer almaz** (otomatik doğrulamada **0 / 30 eşleşme**):

`kart_gecis_modu`, `ariza_devam_modu`, `tuketim_limiti_aktif`, `yuzde_yuz_kalite_kontrol`, `alt_operasyon_bazli_kalite`, `max_kart_suresi_dk`, `kart_uyari_suresi_dk`, `auto_pause_durus_nedeni`, `Asset Maintenance Log`, `Scrap for Manufacturing`, `KTA Calisma Karti Settings`, `KTA Calisma Karti Operasyonlari`, `KTA Enjeksiyon Toleranslari`, `Quality Inspection`, `Job Card`, `Stock Entry`, `Cost Center`, `docstatus`, `Socket.IO`, `AutoPausedModal`, `hard`, `soft`, `cron`, `satir_no`, `kalip_no`, `boyut_1_mm`, `BOM`, `Energy Point`, `tolerans_saat`, `job_card_time_log_sync_modu`.

Bu terimlerin tamamı yalnızca yönetici ve geliştirici dokümanlarında (`calisma-karti-ayarlar.html`, `calisma-karti-mimarisi.html`, bu tasarım dokümanı) yer alır.

---

## 2. Kod Doğrulaması ve `calisma-karti-ayarlar.html` Teknik Senkronizasyonu

Kaynak kodlar (`erpnextkta/tasks.py`, `erpnextkta/hooks.py`, `erpnextkta/kta_calisma_karti/api_impl/*.py`, DocType JSON şemaları) incelenerek hem son kullanıcı kılavuzları hem de `calisma-karti-ayarlar.html` aşağıdaki gerçek sistem davranışlarıyla %100 senkronize edilmiştir:

| Alan / Kural | Eski Dokümantasyondaki Eksik / Hatalı İfade | Koddan Doğrulanan Gerçek Davranış |
|---|---|---|
| **Vardiya Kapanış Saatleri (`auto_close_timed_out_cards`)** | `calisma-karti-ayarlar.html` içinde vardiya bitimi `16:15` ve `00:15` olarak geçiyordu. | Cron tetikleyicisi `15 0,16 * * *` (`00:15` ve `16:15`) toleranslı çalışır; ancak hedef vardiya bitiş saati **16:00** ve **00:00**'dır. `Duruşta` kartlar **son duruş başlangıç saatinde**, `Çalışıyor` kartlar **vardiya bitiş saatinde (`16:00` / `00:00`)** kapatılır. |
| **Gece Temizliği & Haftalık Submit Cron'ları** | `calisma-karti-ayarlar.html` içinde yer almıyordu. | Her gece `04:00`'te (`0 4 * * *`) 1 günden eski hiç başlatılmamış (`Hazır`) kartlar `delete_old_unstarted_cards` ile silinir. Her Pazar `01:30`'da (`30 1 * * 0`) bitiş saati dolu taslak (`docstatus=0`) kartlar `submit_draft_calisma_kartlari` ile otomatik `submit` edilir. Sabah `08:30`'da (`30 8 * * *`) günlük hata raporu gönderilir. |
| **`kart_gecis_modu` (Kart Geçiş Modu)** | Sıkı/Esnek tanımı alt işlem veri kontrolünü netleştirmiyordu. | Varsayılan **Sıkı/Katı (`hard`)** modda operatörün başka bir `Çalışıyor` kartında hiç `Alt İşlem` girilmemişse yeni kart başlatması veya başka kartta `Devam Et` yapması **engellenir** ve sistem eksik karta yönlendirir. **Esnek (`soft`)** modda uyarı onaylanırsa diğer aktif kart otomatik duraklatılır ve yeni kart bitirilince `AutoPausedModal` (*Bekleyen Çalışma Kartınız Var*) açılır (başka `Çalışıyor` kart varsa bölünmemesi için açılmaz). |
| **`ariza_devam_modu` (Arıza Devam Kilidi)** | Tek satırlık özet vardı. | Yalnızca `Çalışıyor` veya `Duruşta` kartlarda açılır; aynı kartta ikinci açık arıza engellenir ve kart otomatik `"Arıza"` duruşuna alınır (`DURUŞTA (ARIZA)`). `Katı (Hard)` modda bakım ekibi `Asset Maintenance Log` kaydını kapatmadan operatör `Devam Et` yapamaz. |
| **`KTA Calisma Karti Operasyonlari` Yeni Alanlar** | `has_barkod`, `ekran_tipi` detayı, `KTA Enjeksiyon Toleranslari` ve Enerji Puanı eksikti. | `ekran_tipi` (`Tekli Hammadde` / `Çoklu Hammadde` — maks. `3` hammadde), `has_barkod`, `KTA Enjeksiyon Toleranslari` doğrulaması ve 3 periyot (`Başlangıç / Ara / Bitiş`) tamamlanınca **`Enjeksiyon 3/3 Ölçüm Tamamlama`** (`+3 Energy Point`) kuralı eklendi. |
| **Oluşturma Sihirbazı (`03b-create-operator.png`)** | Operatör seçimi adımı ayrı ekranla belgelenmemişti. | `İş Emri ile` (5 adım) ve `İş Kartı ile` (3 adım, istasyon otomatik). Akıllı ön-ek tamamlama (`2026-04120`, `JOB08415`), müşteriye özel operasyon filtresi, aktif çalışan listesi + departman filtresi (`03b-create-operator.png`), otomatik departman etiketi ve `(İş Kartı, Operasyon, Operatör)` mükerrer aktif kart engeli. |

---

## 3. Ekran Görüntüsü Envanteri (`erpnextkta/public/docs/calisma-karti/`)

Tüm **12** görsel `390×844 (@2x)` (`780×1688 px`) mobil görünüm çözünürlüğünde yakalanmış, kırmızı numaralı (`1–4`) çağrı rozetleriyle işaretlenmiş ve yalnızca anonim demo verileri (`Ahmet Yılmaz`, `Mehmet Demir`, `Ayşe Kaya`, `Grup A`, `Grup B`, `40.07.601`, `10025510`, `10031042`, `MFG-WO-2026-04120`, `PO-JOB-2026-08415`) kullanılarak üretilmiştir. Gerçek firma, çalışan veya ticari fiyat bilgisi içermez.

| Dosya Adı (Portal URL) | Boyut | Kullanıldığı Kılavuz(lar) | Numaralı Kırmızı Rozet Eşleşmeleri |
|---|---|---|---|
| `/assets/erpnextkta/docs/calisma-karti/01-card-list.png` | `780×1688` | Operatör · Bölüm 1 / Kalite · Bölüm 1 | `1` Arama ve Görünüm, `2` Sıralama ve Filtreler, `3` Sol Durum Şeridi & Sağ Kenar Kalite Şeridi, `4` Kart Özeti ve Giriş |
| `/assets/erpnextkta/docs/calisma-karti/02-create-wo.png` | `780×1688` | Kart Oluşturma · Bölüm 1 | `1` Başlatma Yolu (`İş Emri ile` / `İş Kartı ile`), `2` Aşama İlerleme Çubuğu, `3` Akıllı Kısa Barkod Girişi, `4` `İleri →` Butonu |
| `/assets/erpnextkta/docs/calisma-karti/03-create-op.png` | `780×1688` | Kart Oluşturma · Bölüm 1 | `1` Seçim Özeti Kutusu, `2` Müşteriye Özel Operasyon Listesi, `3` `← Geri` / `İleri →` |
| `/assets/erpnextkta/docs/calisma-karti/03b-create-operator.png` | `780×1688` | Kart Oluşturma · Bölüm 2 | `1` Son Aşama Göstergesi (`3/3` veya `5/5`), `2` Departman Filtreleri ve Çalışan Kartı, `3` `Çalışma Kartını Oluştur` Onayı |
| `/assets/erpnextkta/docs/calisma-karti/04-view-info.png` | `780×1688` | Operatör · Bölüm 2 | `1` Canlı Durum ve Kalite Çipi, `2` Aksiyon Çubuğu, `3` 6 Sekmeli Gezinti Çubuğu, `4` `Bilgiler` Sekmesi & Kesim Formu PDF |
| `/assets/erpnextkta/docs/calisma-karti/05-view-durus.png` | `780×1688` | Operatör · Bölüm 3 | `1` `Duruş Geçmişi` Sekmesi, `2` Duruş Kartı Detayları (`Başlangıç → Bitiş`, Süre, Açıklama) |
| `/assets/erpnextkta/docs/calisma-karti/06-view-alt-op.png` | `780×1688` | Operatör · Bölüm 4 | `1` `Alt İşlem Ekle`, `2` Sıra/Kalıp Düzeni ve Tüketim Bilgisi, `3` `Düzenle` / `Sil` ve Kilitlenme |
| `/assets/erpnextkta/docs/calisma-karti/07-view-hurda.png` | `780×1688` | Operatör · Bölüm 5 | `1` `Hurda Ekle`, `2` Bağlı Stok Belgesi (`MAT-STE-...`), `3` Hurda Nedeni, Miktarı ve Açıklama |
| `/assets/erpnextkta/docs/calisma-karti/08-view-kalite-subop.png` | `780×1688` | Kalite · Bölüm 2 | `1` `Alt Operasyon Kalite Onayları`, `2` Bekleyen Satır (`ONAY BEKLİYOR`) & Onay/Red, `3` Onaylı Satır (`ONAYLANDI`) & `Görüntüle ↗` |
| `/assets/erpnextkta/docs/calisma-karti/09-view-kalite-krimp.png` | `780×1688` | Kalite · Bölüm 3 | `1` `Krimp Ölçümleri` & `Protokol`, `2` Kablo, Terminal ve Makine/Kalıp Bilgisi, `3` Canlı Tolerans Çubuğu |
| `/assets/erpnextkta/docs/calisma-karti/10-view-bakim.png` | `780×1688` | Operatör · Bölüm 6 | `1` `Makine Günlük Bakım` (`PTR.BT.049`, `+ Ekle`), `2` `Makine Arıza Bildirimi` (`+ Arıza Bildir`) |
| `/assets/erpnextkta/docs/calisma-karti/11-auto-paused-modal.png` | `780×1688` | Operatör · Bölüm 2 | `1` `Bekleyen Çalışma Kartınız Var` Penceresi, `2` Bekleyen Kart Seçimi, `3` `Seçili Karta Devam Et` / `Kartı Görüntüle` |

---

## 4. Üç Ayrı A4 PDF Kitapçığı Yapısı

PDF'ler `WeasyPrint` ile A4 dikey (`595.276 × 841.89 pts`) formatında ayrı ayrı üretilir ve her birinde dinamik `target-counter` İçindekiler, telefon çerçeveli ekranlar, sorun çözüm tablosu ve tek sayfalık Hızlı Referans Kartı bulunur:

1. **`KTA-Calisma-Karti-Olusturma-Kilavuzu.pdf` (`4` sayfa):** Kapak & 2 Başlatma Yolu & 3 Altın Kural → Bölüm 1 (`02-create-wo.png`, `03-create-op.png`) → Bölüm 2 (`03b-create-operator.png` + Sık Karşılaşılan Durumlar Tablosu) → Ek Kart (Kart Oluşturma Hızlı Referans Kartı).
2. **`KTA-Calisma-Karti-Operator-Kilavuzu.pdf` (`8` sayfa):** Kapak & 3 Altın Kural → Bölüm 1 (`01-card-list.png` + Durum/Kalite renkleri) → Bölüm 2 (`04-view-info.png`, `11-auto-paused-modal.png`) → Bölüm 3 (`05-view-durus.png`) → Bölüm 4 & 5 (`06-view-alt-op.png`, `07-view-hurda.png`) → Bölüm 6 (`10-view-bakim.png`) → Bölüm 7 (`Bitir`, Vardiya Sonu `16:00/00:00` ve Operatör Hata Çözümleri) → Ek Kart (Üretim Operatörü Hızlı Referans Kartı).
3. **`KTA-Calisma-Karti-Kalite-Kilavuzu.pdf` (`5` sayfa):** Kapak & 3 Kalite Altın Kuralı → Bölüm 1 (`01-card-list.png` + Sağ Kenar Renk Kodları Tablosu) → Bölüm 2 (`08-view-kalite-subop.png` + Genel vs Alt Op Onayı + `%100` vs Örnekleme) → Bölüm 3 (`09-view-kalite-krimp.png` + IDC/Enjeksiyon/Barkod + Kalite Hata Çözüm Tablosu) → Ek Kart (Kalite Kontrol Hızlı Referans Kartı).

---

## 5. Portal Mimarisi ve Navigasyon

### 5.1 Ortak Son Kullanıcı Web Özellikleri (`calisma-karti-olusturma.html`, `calisma-karti.html`, `calisma-karti-kalite.html`)
- **Şablon Mirası:** `{% extends "erpnextkta/www/docs/kta_docs_base.html" %}` ve kendi `active_page` anahtarları (`calisma-karti-olusturma`, `calisma-karti`, `calisma-karti-kalite`).
- **CSS İzolasyonu:** Tüm stil sınıfları `.ck-guide-root` ve `.ck-*` ön-ekleriyle izole edilmiştir.
- **Yapışkan Üst Araç Çubuğu (`.ck-toolbar`):**
  - `📽️ Projeksiyon (Sunum) Modu`: `.ck-present-mode` ile tam ekran `16:9` slayt gezintisi (`←` / `→` / `PageUp` / `PageDown` / `Esc`).
  - `📥 A4 PDF İndir`: Her kılavuzun kendi rolüne ait PDF dosyasına doğrudan indirme bağlantısı.
  - `🖨️ Yazdır`: `window.print()` ve temiz `@media print` sayfa kırılımları.
- **Hızlı Bölüm Atlama Çubuğu (`.ck-jumpbar`)** ve **Lightbox Modal (`.ck-lightbox`)**.

### 5.2 `erpnextkta/www/docs/kta_docs_base.html` & `index.html`
- `kta_docs_base.html` içindeki `work_pages` listesi `['calisma-karti-olusturma', 'calisma-karti', 'calisma-karti-kalite', 'shopfloor-hub', 'calisma-karti-ayarlar', 'calisma-karti-mimarisi']` olarak güncellenmiş ve `Üretim Yönetimi` grubu `Kart Oluşturma → Operatör Kullanımı → Kalite İşlemleri (Kart) → Shopfloor Hub (Teyit) → Sistem Ayarları (Yönetici) → Mimari & Algoritma Akışı` sırasına alınmıştır.
- `index.html` ana sayfasında `Kart Açma & Başlatma` (`/docs/calisma-karti-olusturma`), `Üretim Operatörüyüm` (`/docs/calisma-karti`) ve `Çalışma Kartı Kalite İşlemleri` (`/docs/calisma-karti-kalite`) için ayrı rol kartları sunulmuştur.

---

## 6. Doğrulama Kriterleri

- Python `html.parser` ile tüm değiştirilen/oluşturulan HTML dosyalarında (`calisma-karti-olusturma.html`, `calisma-karti.html`, `calisma-karti-kalite.html`, `calisma-karti-ayarlar.html`, `kta_docs_base.html`, `index.html`) etiket dengesi ve Jinja blok (`{% extends`, `{% set`, `{% block`, `{% endblock %}`) tutarlılığı doğrulanır.
- 3 son kullanıcı HTML sayfası ve 3 A4 PDF kitapçığında 30 yasaklı terimin **0 eşleşme** verdiği doğrulanır.
- Referans verilen tüm `12` `.png` ve `3` `.pdf` asset yolunun `erpnextkta/public/docs/calisma-karti/` altındaki gerçek dosyalarla eşleştiği, tüm dahili `/docs/*` bağlantılarının hedef dosyalarının bulunduğu doğrulanır.
- Hiçbir dokümanda gerçek çalışan, müşteri, tedarikçi firma adı veya ticari birim fiyat bilgisi bulunmadığı teyit edilir.
