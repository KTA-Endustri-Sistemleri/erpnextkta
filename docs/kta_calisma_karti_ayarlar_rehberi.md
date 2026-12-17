---
layout: default
title: "KTA Çalışma Kartı Konfigürasyon ve Ayarlar Rehberi"
---

<main class="container" markdown="1">

# ⚙️ KTA Çalışma Kartı Konfigürasyon ve Ayarlar Rehberi

KTA Çalışma Kartı uygulamasının davranışı, yöneticiler tarafından 4 farklı noktadan dinamik olarak yönetilir. Uygulamanın esnekliğini sağlayan tüm ayarlar, bunların ne işe yaradığı ve hangi modüllere etki ettiği aşağıda detaylandırılmıştır.

---

## 1. Genel Sistem Ayarları (`KTA Calisma Karti Settings`)

Sistemin kalbindeki ana kuralları belirler. ERPNext arama çubuğuna **KTA Calisma Karti Settings** yazarak ulaşabilirsiniz.

### ⏱️ Vardiya ve Süre Limitleri
- **Vardiya Kapasite Sınırını Devre Dışı Bırak (`vardiya_kapasite_sinirini_devre_disi_birak`):** İşaretlenirse operatörün vardiya içindeki toplam net çalışma süresi Maksimum Çalışma Kartı Süresi ile sınırlandırılmaz; kartlara fiili net süre yazılır. Bu seçenek aktif edildiğinde formdaki `Maksimum Çalışma Kartı Süresi (DK)` alanı dinamik olarak gizlenir.
- **Maksimum Çalışma Kartı Süresi (DK) (`max_kart_suresi_dk`):** Bir kartın en fazla kaç dakika açık (Çalışıyor) kalabileceğini belirler (Standart: 430). Bu süreyi aşan kartlar sistem (cron) tarafından otomatik duraklatılır veya kapatılır. *Not: Vardiya Kapasite Sınırını Devre Dışı Bırak seçeneği işaretliyken bu sınır uygulanmaz ve alan form üzerinde gizlenir.*
- **Vardiya Sonu Otomatik Kapatmayı Devre Dışı Bırak (`vardiya_sonu_otomatik_kapatmayi_devre_disi_birak`):** İşaretlenirse vardiya bitimlerinde (16:15 ve 00:15) açık kalan kartlar arka plan cron görevi tarafından otomatik kapatılmaz; kart kapatma kontrolü tamamen operatörde kalır.
- **Kart Uyarı Süresi (DK) (`kart_uyari_suresi_dk`):** Operatörün ekranında kırmızı renkli *"Vardiya Sonuna Yaklaşıyor"* uyarısının (Banner) çıkacağı dakikadır (Standart: 400).
- **Tamamlanmış İE Tolerans Süresi (Saat) (`tolerans_saat`):** ERPNext tarafında bir İş Emri kapatılsa bile, son stok hareketinin üzerinden bu kadar saat geçene kadar sahadaki operatör o iş emrine Çalışma Kartı başlatabilir.

### 🔄 Senkronizasyon ve UI Yenileme

Frontend ekranları (`list-calisma-cards` ve `view-calisma-karti`), periyodik veritabanı yoklaması (polling) yerine Frappe v15'in yerleşik **3 odalı (room-scoped) gerçek zamanlı Socket.IO** mimarisini kullanır. Sunucu tarafında (`realtime.py`) aynı veritabanı işlemi (transaction) içindeki güncellemeler tekilleştirilir (coalescing) ve yalnızca işlem başarıyla commit edildiğinde yayınlanır (rollback durumunda yayın iptal edilir). Yetki ve yenileme aralıkları oturum açılışında `frappe.boot` (`kta_can_view_all_cards`, `kta_my_employee`, `kta_calisma_karti_refresh`) üzerinden istemciye iletilir; böylece istemciler ayrıca `KTA Calisma Karti Settings` sorgusu atmaz ve yetki kaynaklı 403 hataları önlenir.

- **3 Hedefli Realtime Odası:**
  - **Operatör Odası (`user:{user}` → `kta_calisma_karti:my_cards_changed`):** Yalnızca ilgili kartın mevcut veya önceki operatörüne bağlı aktif kullanıcıya gönderilir. Operatörler (`admin_roles` dışındaki kullanıcılar) tüm kartların yayınlandığı `doctype` odasına asla abone olmaz.
  - **Tüm Kartlar Yönetici Odası (`doctype:Calisma Karti` → `kta_calisma_karti:list_changed`):** Yalnızca tüm kartları izlemeye yetkili rollerin (`admin_roles`) liste ekranı aktifken katıldığı odadır. Kullanıcı başka bir Desk sayfasına geçtiğinde abonelik otomatik duraklatılır; geri dönüldüğünde filtre ve kaydırma konumu korunarak tek bir sessiz yenileme çalıştırılır.
  - **Tekil Kart Detay Odası (`doc:Calisma Karti/{name}` → `kta_calisma_karti:doc_changed`):** Yalnızca ilgili kartın detay ekranını (`view-calisma-karti`) açık tutan istemcilere yayınlanır.
- **Liste Yenileme Aralığı (Saniye) (`liste_yenileme_araligi_sn` — Standart: `30` sn):** Yalnızca tüm kartları izleyen yetkili rollerin (`admin_roles`) liste ekranı için throttle aralığıdır. Operatörler kendi kartları için kısa debounce (`1.5` sn) ile yalnızca kendi değişikliklerinde sessizce yenilenir.
- **Detay Yenileme Aralığı (Saniye) (`detay_yenileme_araligi_sn` — Standart: `3` sn):** Kart detay ekranına dışarıdan seri güncelleme geldiğinde uygulanacak minimum yenileme aralığıdır. Kendi işlemlerinde (`2` sn self-echo bastırma penceresi ve sessiz yerinde yenileme ile) ekran titremez ve iskelet (skeleton) flaşı oluşmaz; bekleyen güncelleme rozeti (*Bekleyen güncellemeler var...*) tıklanarak (*Şimdi Yenile*) anında yenilenebilir.

> [!NOTE]
> Gerçek zamanlı dinleme durum günlükleri yalnızca `developer_mode` açıkken tarayıcı konsoluna yazılır. Kalite rolleri (`KTA Kalite Kullanıcısı`, `KTA Kalite Yöneticisi`, `Quality Manager`) hem liste ve detay sayfalarına hem de `Calisma Karti` (`permlevel: 0`) üzerinde okuma yetkisine sahip olduğundan oda abonelikleri 403 hatası olmadan çalışır.

### 🛑 Kart Geçiş ve Duruş Kontrolleri
- **Kart Geçiş Modu (`kart_gecis_modu`):**
  - **Sıkı (Hard):** Operatör mevcut kartına bir alt işlem vb. girmediyse yeni bir karta geçmesine **asla izin verilmez.**
  - **Esnek (Soft):** Operatöre uyarı verilir ancak sorumluluk onda kalmak üzere geçişine izin verilir.
- **Arıza Devam Modu (`ariza_devam_modu`):** Makine arızası bildirildiğinde, bakım ekibi arızayı kapatmadan operatörün üretime devam edip edemeyeceğini belirler.
- **Otomatik Duraklatma / Zaman Aşımı Nedeni:** Bir operatör açık bir kartı varken başka bir kartı başlattığında veya gece vardiya kapanışlarında önceki kartlar sistem tarafından durdurulur. Bu duruşlara atanacak "Duruş Sebepleri" buradan seçilir (Örn: *Zaman Aşımı* veya *Sistem Tarafından Otomatik Duraklatıldı*).

### 📧 Kalite, Yetki ve Raporlama
- **Mükerrer Kalite Kontrolü Yap:** Aynı Kalite Muayene (QI) belgesinin birden fazla çalışma kartına bağlanmasını (kilit mekanizmasıyla) engeller.
- **Günlük Hata Raporu Aktif:** Dün 5 saatin altında çalışan (verimsiz) operatörleri her sabah ilgili e-postalara ileten arka plan görevini (cron) açıp kapatır.
- **Job Card Süre Senkronizasyon Modu (`job_card_time_log_sync_modu`):** Çalışma Kartındaki net çalışma sürelerinin ERPNext `Job Card.time_logs` tablosuna aktarılırken hangi modda çalışacağını belirler:
  - **Kapalı:** Çalışma Kartı süreleri ERPNext `Job Card.time_logs` tablosuna aktarılmaz ve miktar dağıtımı yapılmaz.
  - **Sıkı (Hard):** Kurallara sıkı bağlı mod — yalnızca taslak/açık (`docstatus = 0`) Job Card'lara süre aktarır; submit edilmiş (`docstatus = 1`) belgelere dokunmaz.
  - **Esnek (Soft):** Esnek mod — submit edilmiş (`docstatus = 1`) Job Card'lar dahil tüm aktif belgelere süre aktarır ve yeniden dağıtım yapar (`docstatus = 2` iptal edilmiş belgelere dokunmaz).
- **Kalite Kontrol Rolleri (QC Allowed Roles):** Modüler (alt operasyon bazlı) kalite onaylarında, "Onaylandı" durumuna gelmiş ve kalite belgesi (Quality Inspection) kesilmiş bir satır operatörler tarafından silinemez veya düzenlenemez. Sadece bu tabloya (KTA Calisma Karti QC Rolleri) eklenen rollere sahip kullanıcılar (Örn: *Quality Manager*, *KTA Kalite Kullanıcısı*) bu kilidi aşarak (bypass) düzenleme ve silme işlemi yapabilir.
- **Admin Kontrol Rolleri (`admin_roles`):** Virgülle ayrılarak girilen roller (Örn: *System Manager, Quality Manager, Manufacturing Manager*); "Bitmiş" statüsüne geçerek normal operatörlere kilitlenen çalışma kartlarına dışarıdan girip içindeki verileri (alt işlem ekleme, hurda silme vb.) bypass ederek değiştirebilme yetkisine sahip olur. (Not: İptal edilmiş kartlara kimse müdahale edemez).

### 📷 QR Entegrasyon Ayarları (`sb_qr_integration`)
- **QR Entegrasyonu Aktif (`qr_integration_enabled` — Varsayılan: `0`):** İşaretliyse `/app/qr_scanner` üzerindeki tüm geçerli QR taramaları operatörün açık ve QR-etkin bir Çalışma Kartına sahip olması zorunluluğuna tabi olur (Seçenek A — Poka-Yoke). Her geçerli tarama tek atomik DB transaction'ı içinde hedef kartı bulur, gerekirse `Hazır`/`Duruşta` durumundan `Çalışıyor` durumuna geçirir ve alt operasyon adedini `+1` artırır.
- **Bağımsız Mod (`0`):** Kapalıyken QR taramaları Çalışma Kartına bağlanmadan `QR Scan Record` (`qr_sync_status = Unlinked`) olarak kaydedilir; mükerrer kilit denetimi çalışmaya devam eder.
- **Genel Uzunluk Kilidi (`QR Scan Settings.expected_qr_length` — Varsayılan: `33`):** `> 0` ise tüm taramalarda bu uzunluk zorunlu tutulur; `0` ayarlandığında genel uzunluk kilidi devre dışı kalır ve uzunluk doğrulaması alt operasyonun `qr_expected_length` kuralına devredilir.
- **Cutover / Geçiş Prosedürü:** `qr_scanner` uygulamasının `erpnextkta` içine veri kayıpsız taşınması için [`docs/qr_scanner_cutover_runbook.md`](qr_scanner_cutover_runbook.md) adımlarını izleyin.

---

## 2. Operasyon Bazlı Ayarlar (`KTA Calisma Karti Operasyonlari`)

KTA Çalışma Kartı'nın arayüzü ve zorunlulukları **seçilen operasyona göre** şekil değiştirir. Bu ayarları değiştirmek için **KTA Calisma Karti Operasyonlari** listesine girmelisiniz.

### 📊 Üretim Akışı ve Zorunluluklar
- **Miktar Bildirimi Zorunlu (`miktar_zorunlu_mu`):** İşaretliyse operatör kartı bitirirken "Tamamlanan Miktar" kısmına en az 1 yazmalıdır. İşaretli değilse, miktar alanına 0 yazarak ve yalnızca alt operasyonlar vasıtasıyla tüketim gerçekleştirerek kartı bitirebilir.
- **Tüketim Limiti Doğrulaması Aktif (`tuketim_limiti_aktif`):** Alt operasyonlarda girilen hammadde miktarının, ERPNext İş Emrindeki (BOM) izin verilen miktarı aşıp aşmadığına bakar.

### 🧩 Kalite ve Ekran Arayüzleri (Form Görünürlükleri)
Bir operasyonun içine girdiğinizde arayüzde hangi sekmelerin görüneceğini buradan açıp kapatabilirsiniz:
- **Krimp Formu Aktif:** O operasyonda *Krimp (Sıkma)* sekmesini aktif eder.
- **IDC Formu Aktif:** O operasyonda *IDC* ölçüm sekmesini aktif eder.
- **Enjeksiyon Formu Aktif:** Plastik *Enjeksiyon* ölçüm formunu aktif eder.
- **Ekran Tipi (`ekran_tipi`):** Operatörün hammadde giriş tarzını belirler. *Çoklu Hammadde* seçilirse, alt operasyon ekranında tek işlemde birden fazla hammadde kullanılmasına izin veren geniş form açılır.

### 🧪 Kalite ve Kontrol Mekanizmaları
- **Alt Operasyon Bazlı Kalite Onayı (`alt_operasyon_bazli_kalite`):** Bu kutucuk işaretlenirse, kalite kontrol birimi "Bütün Kart" yerine, kart içindeki her bir alt operasyona (Küt, Çift Taraf vb.) satır satır onay verir. Formlar (Krimp formu vb.) bu alt operasyonların içeriğine göre sihirli şekilde (Auto-fill) dolar.
  - **Sistem Davranışı:** Bu modda ana Çalışma Kartının (parent) `quality_inspection` (Kalite Belgesi) alanı hiçbir zaman doldurulmaz; yalnızca belgenin genel durumu (`kalite_kontrol` alanı) içindeki satırların durumlarına bakılarak dinamik olarak hesaplanır.
- **%100 Kalite Kontrol Zorunluluğu (`yuzde_yuz_kalite_kontrol`):**
  - **İşaretli (1 - %100 Denetim):** Kartın bitirilebilmesi için açıkta hiçbir "Onay Bekliyor" satır kalamaz. Tüm satırlar denetlenmiş olmalı ve en az 1 onay bulunmalıdır (tümü ret ise kart bitirilemez).
  - **İşaretsiz (0 - Örnekleme / Numune Modu):** Kartın onaysız kapatılmasını önlemek için **minimum 1 alt işlemin onaylı olması zorunludur**. Diğer satırlar onay beklese dahi kart başarıyla bitirilebilir. Kart bitirildiğinde genel statü otomatik olarak **Kısmi Kabul Edildi** (#7c3aed Mor/İndigo) olur.
- **Alt Operasyon Doğal Sıralaması (Natural Sort):**
  - Alt operasyon listesi metinsel değil sayısal doğal sıralama (`natural_sort_key`) ile dizilir (`1, 2, ..., 10`).
  - Virgüllü satır numaraları (örn: `1,2,3`) ilk sayıya göre sıralanır.
  - Satır numarası kullanılmayan **Enjeksiyon** operasyonlarında ise sıralama `kalip_no` doğal sıralaması üzerinden yürütülür.

> **Önemli:** Modüler kalitenin ve krimp testlerinin aktif olması için o operasyonun **Quality Inspection Template** alanında ERPNext'te tanımlanmış bir Kalite Şablonunun seçili olması şarttır!

---

## 3. Alt Operasyon Bazlı QR Kuralları (`KTA Calisma Karti Alt Operasyonlari`)

Hangi operasyonun QR tarayıcı ile otomatik sayılacağı, QR dizisinden ürün/referans kodunun nasıl ayrıştırılacağı ve İş Emri hedef limiti davranışları **KTA Calisma Karti Alt Operasyonlari** üzerindeki **QR Scanner Rules** (`sb_qr_rules`) bölümünden yönetilir. Belge `is_submittable: 1` yapısında olmasına karşın tüm QR alanları `allow_on_submit: 1` tanımına sahiptir; onaylı alt operasyonlarda iptal/amend yapılmadan güncellenebilir.

> [!IMPORTANT]
> **Tek Aktif QR Alt Operasyonu Kuralı:** Aynı `parent_operation` altında `is_active = 1`, `docstatus < 2` ve `qr_integration_enabled = 1` olan **en fazla 1** aktif QR alt operasyonuna izin verilir (`validate` ve `before_update_after_submit` üzerinde zorlanır). İkinci bir aktif kayıt açıldığında `ValidationError` fırlatılır.

| Alan Adı | Etiket / Varsayılan | `depends_on` ve Doğrulama Kuralları |
| :--- | :--- | :--- |
| `qr_integration_enabled` | **QR Integration Enabled** (`0`) | `allow_on_submit: 1`. Alt operasyonun QR tarayıcı entegrasyonuna katılmasını sağlar. |
| `qr_expected_length` | **Expected QR Length** (`33`) | `eval:doc.qr_integration_enabled`. `0` = uzunluk serbest (boş olmamalı); `< 0` geçersiz (`ValidationError`). |
| `qr_item_code_position` | **Item Code Position** (`End\nStart\nRange`, varsayılan: `End`) | Ürün/referans kodunun QR içindeki konumu (`End` = Sondan, `Start` = Baştan, `Range` = Belirli Aralık). |
| `qr_item_code_start` | **Item Code Start Index** (`0`) | `eval:doc.qr_integration_enabled && doc.qr_item_code_position=='Range'`. `0`-tabanlı başlangıç indeksi (`>= 0` olmalıdır). |
| `qr_item_code_length` | **Item Code Length** (`10`) | `qr_integration_enabled == 1` iken **`> 0`** zorunludur (`ValidationError`). |
| `qr_item_code_source` | **Item Code Source** (`Item Code\nCustomer Item Code`, varsayılan: `Item Code`) | `Item Code` → `Calisma Karti.urun_kodu`; `Customer Item Code` → `Item Customer Detail.ref_code` (`parent = urun_kodu`). |
| `qr_enforce_target_qty_limit` | **Enforce Target Qty Limit** (`1`) | `Work Order.qty` hedef adedinin aşılmasını engeller; dolduğunda FIFO sırasındaki bir sonraki uygun açık karta taşar. |
| `qr_auto_finish_on_switch` | **Auto Finish on Switch** (`1`) | Hedef adede ulaşmış (örn. 50/50) kartı başka bir ürüne veya İş Emrine geçildiğinde (51. okutma) `savepoint("kta_qr_auto_finish")` içinde otomatik kapatır (`docstatus = 1`). Kalite onayı eksikse kalite kilidini baypas etmez; rollback sonrası kartı güvenli fallback olan otomatik duraklatmaya alır. |

### 🔒 Operatör Manuel Giriş Koruması (`is_qr_synced`)

- **Satır Kilidi (`Calisma Karti Alt Operasyon Kayitlari.is_qr_synced`):** QR tarayıcı tarafından oluşturulan/güncellenen satırlar `is_qr_synced = 1` (`read_only: 1`, `allow_on_submit: 1`) olarak işaretlenir ve kart ekranında `QR` rozeti ile gösterilir.
- **Düzenleme/Silme Koruması:** `admin_roles` dışındaki operatörler `is_qr_synced = 1` satırlarında `Düzenle`/`Sil` butonları yerine `🔒 QR Senkronize` kilidi görür; `update_alt_operasyon_kaydi` ve `delete_alt_operasyon_kaydi` sunucu tarafında `PermissionError` fırlatır.
- **Manuel Ekleme ve Satır Taşıma Koruması:** Genel ve alt operasyon `qr_integration_enabled = 1` açıkken `admin_roles` dışındaki operatörler `add_alt_operasyon_kaydi` ile QR-yönetimli alt operasyonu manuel ekleyemez ve `update_alt_operasyon_kaydi` ile manuel bir satırı QR-yönetimli alt operasyona dönüştüremez.

---

## 4. Duruş Sebebi Konfigürasyonları (`KTA Durus Sebebi`)

Operatörlerin arayüzde seçtiği veya sistemin atadığı duruş nedenleri **KTA Durus Sebebi** listesinden yönetilir. 

- **Duruş Tipi (`durus_tipi`):** Planlı, Plansız veya Sistem olarak ayrılır. Dashboard raporlamalarında OEE hesaplamalarına (Kayıp Zaman vs.) etki eder.
- **Sistem Kaydı (`is_system`):** Bu kutucuk işaretliyse operatörler tabletlerinde bu nedeni göremez. Yalnızca arka plan işlemleri (Vardiya otomatik kapatma vb.) bu nedeni gizli şekilde atayabilir.
- **Grafiklerde Gizle (`exclude_from_charts`):** Günlük mola veya yemek gibi duruşların Dashboard'daki pasta grafiklerini şişirmemesi isteniyorsa bu kutucuk işaretlenir.

---

## 5. ERPNext Çekirdek (Core) Bağımlılıkları

> [!IMPORTANT]
> **Bu ayarlar KTA menüsünde veya kodlarında bulunmaz!** Bunlar ERPNext'in standart modül ayarlarıdır. Eğer operatörler sahada *"Kapasite Aşıldı"* veya *"Stok Yetersiz"* gibi sistem hataları alıyorsa, bunun sebebi KTA Çalışma Kartı kodu değil, aşağıdaki ERPNext standart kısıtlamalarıdır.

KTA Çalışma Kartı, ERPNext'in üretim ve stok altyapısı üzerine inşa edildiği için standart ERPNext ayarlarından da doğrudan etkilenir.

### 🏭 Üretim Ayarları (`Manufacturing Settings`)
- **Kapasite Planlamasını Devre Dışı Bırak (`disable_capacity_planning`):** Eğer bu seçenek işaretlenirse, Çalışma Kartı bittiğinde arka planda Job Card (İş Kartı) güncellenirken iş istasyonlarının kapasite limitleri göz ardı edilir. Bu ayar kapalıyken (yani kapasite planlaması aktifken), bir iş istasyonuna aynı saatler arasında kapasitesinden fazla Çalışma Kartı süresi yazmaya çalışırsanız sistem (Job Card override üzerinden) bunu engeller.
- **Hammadde Tüketimi (Backflush):** Sistem çalışma kartını kapatırken miktar girilirse arka planda ERPNext standartlarına göre üretim (Manufacture) stok belgesi oluşturur. Bu belgedeki varsayılan hammadde depoları ve backflush kuralları standart Üretim Ayarları'ndan okunur.

### 📦 Stok Ayarları (`Stock Settings`)
- **Stok İşlemleri:** Çalışma Kartı üzerinden verilen "Hurda" girişleri, arka planda bir `Stock Entry` (Stok Girişi/Çıkışı) belgesi oluşturur. Stok Ayarları altındaki eksi stok izinleri, isimlendirme serileri gibi kurallar Hurda girişinin başarılı olup olmayacağını doğrudan belirler. KTA modülü bu kurallara %100 sadık kalır.

---

## 🎯 Özet Tablo: Nerede Ne Yapılır?

| Sorun / İhtiyaç | Çözüm Yeri | Ne Yapılmalı? |
| :--- | :--- | :--- |
| Operatörlerin kart kapatma limiti olan 430 dakikayı değiştirmek | **KTA Calisma Karti Settings** | `max_kart_suresi_dk` değerini güncelleyin. |
| Vardiya kapasite sınırını kaldırmak (tüm fiili süreyi karta yazmak) | **KTA Calisma Karti Settings** | `vardiya_kapasite_sinirini_devre_disi_birak` kutucuğunu işaretleyin (Maksimum süre alanı gizlenir). |
| Vardiya sonunda (16:15 / 00:15) kartların otomatik kapatılmasını engellemek | **KTA Calisma Karti Settings** | `vardiya_sonu_otomatik_kapatmayi_devre_disi_birak` kutucuğunu işaretleyin. |
| Kaliteci bir çalışma kartının verisini değiştiremiyor (Kilitli) | **KTA Calisma Karti Settings** | `admin_roles` listesine kalitecinin Frappe rolünü ekleyin. |
| Liste veya kart detayındaki canlı (realtime) yenileme aralığını ayarlamak | **KTA Calisma Karti Settings** | Yetkili liste için `liste_yenileme_araligi_sn` (Standart: `30` sn), detay ekranı dış güncellemeleri için `detay_yenileme_araligi_sn` (Standart: `3` sn) değerini güncelleyin. |
| X operasyonunda Krimp formunu görmek istiyoruz | **KTA Calisma Karti Operasyonlari** | İlgili operasyonu açıp `has_krimp` tikini işaretleyin. |
| Y operasyonunda her alt işleme kalite onayı vermek istiyoruz | **KTA Calisma Karti Operasyonlari** | İlgili operasyonu açıp `alt_operasyon_bazli_kalite` tikini işaretleyin. |
| Yeni bir duruş nedeni eklemek (Örn: Çay Molası) | **KTA Durus Sebebi** | Yeni kayıt açıp Planlı Duruş olarak sisteme kaydedin. |
| QR okutmalarını Çalışma Kartına otomatik bağlamak / kapatmak | **KTA Calisma Karti Settings** | `qr_integration_enabled` kutucuğunu işaretleyin veya kaldırın. |
| Hatta özel QR uzunluğu, ürün kodu ayrıştırma ve hedef limiti belirlemek | **KTA Calisma Karti Alt Operasyonlari** | İlgili alt operasyonda `qr_integration_enabled` ile birlikte 8 QR kural alanını yapılandırın (`allow_on_submit: 1`). |
| Farklı hatlarda değişken QR uzunluklarına izin vermek | **QR Scan Settings** | Genel `expected_qr_length` değerini `0` yapın; uzunluk kontrolü alt operasyon kuralına devredilir. |

</main>
