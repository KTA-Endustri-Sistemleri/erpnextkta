---
layout: default
title: "KTA Stok ve Lojistik Kılavuzu"
---

<main class="container" markdown="1">

# 📦 KTA Stok ve Lojistik Kılavuzu

**KTA Stok Modülü**, ERPNext'in standart depo hareketlerini akıllı parti bölme (Smart Batch Splitting), Zebra (ZPL) entegrasyonu ve sıfır toleranslı Giriş Kalite Kontrol (GKK) kısıtlamalarıyla güçlendiren özel bir altyapıdır.

Bu kılavuz, depo personelinin ve lojistik yöneticilerinin günlük işlemlerde bu sistemi nasıl kullanması gerektiğini özetler.

---

## 📥 1. Mal Kabul (Purchase Receipt) İşlemleri

Tedarikçilerden gelen hammaddelerin fabrikaya alınması ve sisteme kaydedilmesi sürecidir.

### Lojistik Takip İş Akışı (Workflow)
Sistem, malzemenin fiziksel yolculuğunu ve gümrük süreçlerini takip etmeniz için `KTA Mal Giris Sureci` iş akışını sunar. İlgili belge üzerinden rol yetkilerinize göre şu statülerle ilerleyebilirsiniz:
1. **Mal Girişe Hazır:** Satın alma tarafından (`Purchase User`) oluşturulan başlangıç taslak durumudur. Yerli alımlar `Stock User` tarafından doğrudan **Mal Giriş** aşamasına alınabilir. İthalat alımlarında ise `KTA Gümrük Sorumlusu` **İthalat Başlat** aksiyonunu tetiklediğinde açılan pencerede zorunlu **Tahmini Varış Tarihi (ETA)** (ve isteğe bağlı **Yükleme Tarihi**) bilgisi istenir; tarih girilip onaylandıktan sonra belge **Yolda** statüsüne geçer ve **İthalat** sekmesi açılır. (İade belgeleri doğrudan **Kabul Edildi** durumuna onaylanır.)
2. **Yolda:** İthalat sevkiyatı tedarikçiden yola çıktı (`KTA Gümrük Sorumlusu`). **İthalat** sekmesi bu aşamadan itibaren erişilebilir olur ve **Tahmini Varış Tarihi (ETA)** alanı `Yolda` statüsündeki irsaliyeler için zorunludur. Buradan **Antrepoda** aşamasına veya doğrudan **Mal Giriş** aşamasına ilerletilebilir.
3. **Antrepoda:** Ürün gümrük antreposunda bekliyor (`KTA Gümrük Sorumlusu`). Gümrük işlemleri başlatıldığında **Gümrüklemede** statüsüne alınır.
4. **Gümrüklemede:** Antrepodan çıkış için gümrükleme işlemleri yürütülüyor (`KTA Gümrük Sorumlusu`). İşlem tamamlandığında belge **Mal Giriş** aşamasına geçirilir.
5. **Mal Giriş:** Ürün fiziksel olarak depo kapısına yanaştı. Depo personeli (`Stock User`) sayım ve kontrol sonrası belgeyi **Kabul Edildi** durumuna onaylayabilir veya eksik/hatalı teslimatta **Mal Kabul Uyuşmazlığı** bildirebilir.
6. **Mal Kabul Uyuşmazlığı:** Sayım veya teslimat sırasında uyuşmazlık tespit edilen taslak belgelerdir. İthalat kaynaklı uyuşmazlıklar `KTA Gümrük Sorumlusu` tarafından çözülerek **Mal Giriş**, **Gümrüklemede** veya **Yolda** aşamasına döndürülür; yerli uyuşmazlıklar ise `Purchase User` tarafından çözümlenerek **Mal Giriş** aşamasına alınır.
7. **Kabul Edildi (Submit):** Belge resmi olarak onaylanır; sistem stok miktarlarını artırır ve otomatik Zebra barkod etiketlerini basar.

> **Önemli Not:** Belge **Kabul Edildi** (Submit) aşamasına geçene kadar sistem stokları artırmaz ve etiket basmaz.

---

## 🏷️ 2. Akıllı Parti Bölme ve Etiketleme

Sistem, ürünleri büyük bir "Tek Parti" olarak almak yerine fiziksel kutulara/paketlere bölerek yönetmenizi sağlar.

### Nasıl Çalışır?
- **Purchase Receipt (Mal Kabul):** Satır detayında bulunan `custom_split_qty` alanına kutu içi miktarı (Örn: 20) girdiğinizde, sistem 100 adetlik bir alımı otomatik olarak 5 ayrı partiye böler (`PARTI-0001`, `PARTI-0002` vb.).
- **Stock Entry (Repack/Transfer):** Ürün kartındaki (Item Customer Detail) `musteri_paketleme_miktari` baz alınarak ürünler transfer veya üretimden çıkış anında otomatik olarak yeni partilere bölünür.

### Zebra (SUT) Otomasyonu
Belge onaylandığı (Submit) **milisaniye** içinde parçalara ayrılan her bir kutu için Zebra yazıcılardan (ZPL formatında) SUT barkodları otomatik olarak dökülür. Personelin ekstra bir "Etiket Yazdır" tuşuna basmasına gerek yoktur.

---

## 🚫 3. Karantina ve Transfer Güvenlik Duvarı

Ürünlerin depoya girdikten sonra kalite onayı (GKK) almadan **kesinlikle** hareket ettirilmemesini sağlayan sistemdir.

### Kalite Onayı Öncesi Kısıtlamalar
Ürünler mal kabul ile sisteme girip etiketlendiğinde:
1. Sistem arka planda bu partiler için otomatik bir **"Taslak" Kalite Kontrol (Quality Inspection)** belgesi açar.
2. Kalite ekibi bu belgeyi **Accepted (Kabul Edildi)** statüsüne çekene kadar ürünler Karantinadadır.
3. Bir depo personeli, kalite onayı almamış bir barkodu okutarak `Stock Entry` (Depolar Arası Transfer/Üretime Çıkış) veya `Delivery Note` (İrsaliye) ile çıkarmak isterse:
   * **Sistem Anında Bloklar:** *"HATA: PARTI-XXXX numaralı koli henüz Kalite Kontrol (GKK) onayı almadığı için transfer edilemez!"* uyarısı fırlatır.

### Onay Sonrası Süreç
Kalite birimi "Kabul" butonuna bastığı an, sistem ilgili `PARTI` kodları üzerindeki tüm dijital kilitleri otomatik açar. Artık malzemeler serbestçe tüketilebilir ve transfer edilebilir.

---

## 🔄 4. Eksik Barkod Verisi Kurtarma (Fallback)

Taslak aşamasında olan işlemlerinizde (Henüz parti numarası ERPNext tarafından oluşturulmadığında), sistem etiketlerin boş çıkmasını engeller. Kaynak deponuzdaki veya satırdaki mevcut `Batch` bilgilerini "miras" (Fallback) olarak kullanarak, işlem gerçekleşmeden de doğru etiketi basabilmenizi sağlar.

---

## 🖨️ 5. Zebra Etiket Yazdırma Kuyruk Yönetimi (Print Queue)

Zebra etiket basım işlemlerinde sunucu tıkanıklıklarını önlemek ve yazıcıların stabil çalışmasını sağlamak için kuyruk yönetimi (Print Queue) entegre edilmiştir:
- **Asenkron İşleme**: Yazdırma talepleri doğrudan yazıcıya gönderilip beklemek yerine arka planda kuyruğa atılır.
- **Yazıcı İzleme**: Kuyruktaki etiketlerin yazdırılma durumları (Beklemede, Yazdırılıyor, Tamamlandı, Hatalı) kuyruk paneli üzerinden takip edilebilir ve başarısız gönderimler tek tuşla yeniden denenebilir (Retry).

---

## ⚡ 6. Stok Mutabakatı Toplu Veri Optimizasyonu (Bulk Optimization)

Stock Reconciliation (Stok Mutabakatı) işlemlerinde binlerce satırlık veri güncellemelerinin sebep olduğu veritabanı darboğazları ve timeout sorunları için özel optimizasyon geliştirilmiştir:
- **Toplu Sorgu Yükleme (Bulk Loading)**: Satırlar tek tek sorgulanmak yerine bellek üzerinde gruplanarak toplu şekilde veritabanından çekilir. Bu sayede veritabanı gidiş-dönüş (Round-Trip) maliyeti %90 oranında düşürülmüş ve arka plan işlem yükü minimize edilmiştir.

---

## 🔄 7. Otomatik Malzeme Talebi (Re-Order) ve Görev Atama Sistemi

Sistemdeki MRP ve stok seviyesi (Re-Order) kurallarına göre otomatik olarak açılan Üretim (`Manufacture`) tipi Malzeme Taleplerinin hesaplanması, onaylanması ve temizlenmesi için KTA'ya özgü bir iş akışı ve hesaplama kuralı uygulanır:

### Üretim (`Manufacture`) Tipi Otomatik Hesaplama Kuralı
- **Hariç Tutulan Miktarlar ve Depolar:** `Manufacture` tipi otomatik malzeme taleplerinde Satış Siparişi rezervleri (`reserved_qty`) ve red depoları projeksiyon hesabından hariç tutulur.
- **Tetikleme Koşulu ve Talep Miktarı:** Projeksiyon miktarı `reorder_level` değerinin kesin olarak altına (`<`) düştüğünde (eşitlik durumunda talep oluşturulmaz), en az `reorder_qty` olmak üzere oluşan açık miktar (`reorder_level - projected_qty`) kadar üretim talebi açılır.
- **Çekirdek Sürüm Bağımsızlığı:** Bu hesaplama mantığı ERPNext çekirdek sürüm değişikliklerinden bağımsız olarak KTA kuralına göre çalışır; `Purchase`, `Material Transfer` gibi diğer talep tipleri standart kurallarla işlenmeye devam eder.

### Taslak Oluşumu ve Dinamik Görev Aktarımı
- **Otomatik Taslak (Draft) Oluşumu:** Sistem tarafından yaratılan üretim malzeme talepleri otomatik onaylanmak yerine "Taslak" (`Draft`) olarak bırakılır ve ilgili planlama personeline incelemesi için bir **ToDo (Görev)** atanır.
- **Dinamik Görev Aktarımı:** Personel talebi inceleyip "Onayla (Submit)" dediğinde, üzerindeki görev otomatik olarak kapanır ve üretim yöneticilerine "İş Emri Oluşturma" görevi açılır (görevli listesi *Assignment Rule* ekranından yönetilir).
- **Otomatik Kapanış:** Üretim yöneticileri bu talep üzerinden **İş Emri (Work Order)** oluşturup %100 oranında onayladıklarında, üzerlerindeki görev arka planda otomatik olarak "Tamamlandı" statüsüne geçerek kapanır.

### Onaylanmamış Eski Otomatik Taslakların Temizlenmesi
- **Günlük Otomatik Temizlik:** Önceki günlerden onaylanmadan taslakta (`Draft`) kalan otomatik üretim malzeme talepleri ve bunlara bağlı görevler (`ToDo`), bir sonraki günün otomatik hesaplaması çalışırken sistem tarafından otomatik olarak temizlenir.
- **Kapsam Dışı Kayıtlar:** Kullanıcıların manuel olarak açtığı taslaklara veya `Purchase`, `Material Transfer` gibi diğer talep tiplerine dokunulmaz.

---

## 📐 8. 7+4 Kutu Barkod Standardı, LEGACY Dönüşümü ve Özel Stock Entry Tipleri

Fiziksel kutu izlenebilirliğinin mal kabul, sayım ve üretim iade döngüleri boyunca bozulmadan sürmesi için **7 Hane Lot + 4 Hane Kutu No** standardı ile özel `Stock Entry Type` ayrımı uygulanır:

### 7+4 Standart Kutu Formatı ve LEGACY Dönüşümü
- **Format Kuralı (`is_standard_kta_box_batch`):** `^[A-Z0-9]{7}(?!0000)[0-9]{4}$` (tam 7 haneli büyük harf/rakam Lot kökü + `0001..9999` 4 haneli Kutu soneki, ör. `6640A670001`). Sistemde `Batch == sut_barcode` birebir eşleşmesi korunur.
- **Kısmi Bölme & FIFO/GKK Mirası (`allocate_next_box_batches`):** Standart bir kutu bölündüğünde aynı 7 haneli lottan sıradaki `000x` kutu üretilir. Kaynak `Batch` üzerindeki `supplier`, `reference_doctype` / `reference_name` (mal kabul ve GKK kilidi izlenebilirliği), `manufacturing_date` (FIFO yaşı) ve `expiry_date` alanları birebir kopyalanır.
- **LEGACY ve Partisiz Stok Standardizasyonu (`generate_new_base_lot`):** `LEGACY-...` veya standart dışı partilerde benzersiz yeni 7 haneli kök lot ve `{7Hane}0001..N` kutular oluşturulur.
- **Boş Etiket Temizliği (`clear_empty_labels`):** Yalnızca SABE kaydı hiç olmayanlar değil, hareket görüp tüm depolardaki net `SLE + SBE` bakiyesi `<= 0` seviyesine düşen tüm `Depo Giriş Etiketi` kayıtları da güvenle temizlenir.

### Özel Stock Entry Type Kuralları (`erpnextkta/kta_stock/setup.py`)
`hooks.py:after_migrate` üzerinden idempotent kurulan ve etiket davranışını yöneten tipler:

| Stock Entry Type | Purpose | `custom_etiket_basilabilir` | Şablon | İş Kuralı ve Davranış |
|---|---|---|---|---|
| `Return from Production Supply` | `Material Transfer` | `1` | `Depo Giriş Etiketi` | Üretim hatlarından (`150x`) hammadde raflarına (`110`) **tam kalan** standart kutuların iadesidir. `upsert_box_label` mevcut `Purchase Receipt` referansını silmeden miktar/depo alanlarını günceller ve etiket basar; iptalde etiket defter bakiyesine geri senkronlanır. |
| `Package Split` | `Repack` | `1` | `Depo Giriş Etiketi` | Koli/parti bölme ve `LEGACY` dönüşümleri içindir (`create_package_split_repack`). **Tek belge = tek `item_code` ve tek kaynak kutu** kuralı `KTAStockEntry.validate()` ile korunur (`Package Split allows only one item per Stock Entry.`). Yeni `000x` kutulara etiket basılır, kaynak kutu kalan bakiyesi senkronize edilir. |
| Standart `Material Transfer` & Standart `Repack` | `Material Transfer` / `Repack` | `0` | *Yok* | Normal masaüstü transfer/repack belgeleri ile `110 → 150x` tam koli hat ikmalleri tamamen sessizdir (otomatik etiket basılmaz). |

> **Önemli ERPNext Çekirdek Kuralı (`set_stock_entry_type`):** ERPNext'te `se.set_stock_entry_type()` metodu `stock_entry_type` alanını `is_standard = 1` ile ezer. Bu nedenle `Return from Production Supply` veya `Package Split` oluşturan servisler `se.stock_entry_type` atandıktan sonra `set_stock_entry_type()` çağırmamalıdır.

---

## 📊 9. Sayım ve Etiket Merkezi (`/app/stock-reco-dashboard`)

### Kullanım Akışı ve Desk Kısayolu
- **Form Kısayolu (`erpnextkta/public/js/stock_reconciliation.js`):** `Stock Reconciliation` formu üzerindeki **Sayım ve Etiket Merkezinde Aç** butonu `frappe.route_options = { doc, tab: "operations" }` ile ilgili belgeyi doğrudan merkezin operasyon sekmesinde açar.
- **Toplu Sayım Oluşturma (`BulkCreateRecoModal.vue`):** Depo grubu (`is_group = 1`), tarih/saat ve `Boş Stokları Yoksay` seçimiyle tüm alt yaprak depolar için `create_stock_reco_docs_for_warehouse_group` arka plan görevini başlatır.
- **Etiket Sağlık Durumları (`get_stock_reconciliation_label_preview`):** ERPNext v15 `serial_and_batch_bundle` / `batch_no` satırlarını okuyarak her pozitif kalemi `valid` (`Uyumlu`), `qty_changed` (`Miktar Değişti`), `missing_label` (`Etiket Eksik`) veya `legacy_batch` (`LEGACY / Partisiz`) olarak sınıflar.
- **Dinamik Etiket Tipi Çözümlemesi (`Depo Giriş Etiketi` vs. `İş Emri Etiketi`):**
  - **Malzeme Kökenine Göre Otomatik Eşleşme:** Hammaddeler (`Purchase Receipt` kökenli veya satın alma kalemleri) için varsayılan olarak **Depo Giriş Etiketi**, mamul ve yarı mamuller (`Work Order` / `Stock Entry` kökenli veya BOM'lu / `ÜRÜNLER` grubu kalemleri) için otomatik olarak **İş Emri Etiketi** şablonu çözümlenir (`resolve_item_default_label_type`).
  - **Etiket Eşleşme Bütünlüğü:** Mamul partiler daha önce yalnızca mal kabul etiketleri sorgulandığı için hatalı olarak `missing_label` ("Etiket Eksik") durumuna düşebilmekteydi. Yapılan dinamik çözümleme sayesinde mamul partiler sistemdeki mevcut `İş Emri Etiketi` kayıtlarıyla eksiksiz eşleşir.
  - **Dashboard Görsel Rozetleri:** Sayım ve Etiketleme tablosunda her parti kodunun yanında ürünün kökenine uygun olarak `🏭 İş Emri` veya `📦 Depo` rozeti gösterilir; böylece operatör hangi etiket şablonunun basılacağını önizleme ekranında anında doğrular.
- **Mod 1 (Fiziksel Kutu Esas) vs. Mod 2 (Sistem Partisi Esas):** Mod 1 yalnızca `qty_changed`, `missing_label` ve `legacy_batch` satırlarını seçerken, Mod 2 belgedeki tüm pozitif stok satırlarını kapsar.
- **Belge Durumuna Göre İşlem Akışı:**
  - **Taslak (`Draft / docstatus = 0`) Belgede Kullanıcı Seçenekleri (`submit_and_print_stock_reconciliation`):**
    - **Taslakta Kaydet & Etiket Bas (`submit_doc=0`):** Sayım belgesini kapatmadan/onaylamadan (`docstatus = 0` kalarak), yalnızca seçili satırlar için standart `7+4` parti atamasını / kutu bölmesini taslak belgeye kaydeder ve Zebra yazıcıdan etiketleri basar. Sayım devam ederken kutuları hemen etiketlemek için kullanılır. Taslak aşamasındaki partiler defter bakiyesi henüz oluşmadığı için `clear_empty_labels` koruması altındadır.
    - **Sayımı Onayla ve Tamamla (`submit_doc=1`):** Sayım operasyonunun tamamı bittiğinde `LEGACY` sıfırlama ve yeni kutu kırılımlarını kesinleştirir, belgeyi `docstatus = 1` ile resmi olarak stok defterine (`Stock Ledger`) işler ve etiketleri Zebra yazıcı kuyruğuna gönderir.
  - **Onaylı (`Submitted / docstatus = 1`) Belgede (`relabel_submitted_stock_reconciliation`):**
    - Tekil standart kutular `upsert_box_label` ile güncellenir; bölme veya `LEGACY` dönüşümlerinde `create_package_split_repack(..., ignore_reco_lock=is_reco_manager)` ile `Stock Entry (Package Split)` kesilir. `ignore_reco_lock=True`, yalnızca sistem kaynaklı sayım düzeltmelerinde geçici `frappe.flags.kta_ignore_reco_lock` bayrağıyla `stock_reconciliation_lock` engelini güvenli biçimde aşar.
- **Sayım Belgesi İptali ve Silinmesinde Etiket/Parti Otomatik Temizliği (Rollback):**
  - **Otomatik Etiket ve Yazdırma Günlüğü Temizliği (`delete_labels_with_print_logs`):** `Stock Reconciliation` belgesi iptal edildiğinde (`Cancel / docstatus = 2`) veya silindiğinde (`Delete / Trash`), bu belgeye bağlı olarak oluşturulmuş tüm `KTA Stock Label` ve `KTA Print Log` kayıtları sistem tarafından otomatik olarak silinir.
  - **Bağlantı Hatasının (`LinkExistsError`) Önlenmesi:** Kullanıcılar daha önce sayım belgesini iptal ederken veya silerken karşılaştıkları `LinkExistsError` (*"Cannot delete or cancel because linked with KTA Stock Label"*) hatasıyla artık karşılaşmaz. Sistemin tüm geri alma (rollback) sürecini otomatik ve güvenli biçimde yönetmesi sağlanmıştır.
  - **Sıfır Bakiyeli Partilerin Pasife Alınması veya Silinmesi:** Sayım esnasında üretilmiş olup defter bakiyesi sıfıra düşen (`Stock Ledger Entry` net bakiyesi `0` olan) bölünmüş partiler, belge silindiğinde (`on_trash`) sistemden tamamen silinir; belge iptal edildiğinde (`on_cancel`) ise stok defteri tarihsel hareket izlenebilirliğini korumak amacıyla pasife alınarak miktarı sıfırlanır (`disabled = 1, batch_qty = 0`). Ayrıca `LabelPrinter.clear_empty_labels()` çağrılarak yetim kalan etiketler de sistemden ayıklanır.
- **Fark & Anomali Analizi (`RecoAnalyticsTab.vue` + `RecoItemDrawer.vue`):** Yıl/tarih/eşik/yön filtreleri, 7 KPI kartı, Taslak/Onaylı ilerleme barı, kural tabanlı anomali tespiti, risk puanlaması, CSV dışa aktarma ve Socket.IO (`stock_reco_dashboard_update`) canlı yenileme içerir.

---

## 🔢 10. Dinamik Ürün Kodu Üretimi (`KTAItem` Otomatik İsimlendirme)

Yeni stok kartı (`Item`) oluşturulurken ürün grubu hiyerarşisine göre otomatik ve çakışmasız ürün kodu (`Item Code`) üreten `KTAItem` isimlendirme motorudur:

### Kapsam Tablosu

| Ürün Grubu Kapsamı | Kod Formatı | Sayaç Anahtarı | Davranış |
|---|---|---|---|
| `HAMMADDELER` ve altındaki tüm yaprak gruplar (`is_group = 0`; örn. `150-Terminals`, `110-Connector`, `100-Wires & Cables` ve iç içe alt yapraklar) | Önek `100` + 5 hane (`100xxxxx`) | Ortak sayaç: `KTA-ITEM-100` | Otomatik Üretim |
| `DİĞER MALZEMELER` → `930-Tools` altındaki sayısal önekli tüm yaprak gruplar (`^(\d+)-`; örn. `931-Hand Crimping Tools`, `932-Insertion & Extraction Tools` ve ileride eklenecek `933-...`) | Grup başındaki sayı + 5 hane (`93100001`, `93200001`, `93300001`...) | Gruba özel: `KTA-ITEM-{önek}` | Dinamik Grup Sayacı |
| `ÜRÜNLER`, `930-Tools` üst grubu (`is_group = 1`), sayısal öneksiz yapraklar ve diğer ürün grupları | Kullanıcı girişi | *Yok* | Standart Manuel `Item Code` |

### Temel İşleyiş ve Güvenlik Kuralları
- **Açıklama Koruma:** Kullanıcı yeni kart açarken `Item Code` alanına ürün açıklaması veya rastgele bir metin yazıp kaydettiğinde, `Item Name` alanı boşsa bu metin otomatik olarak `Item Name` alanına kopyalanır; `Item Code` ve belge adı üretilen yeni koda dönüşür.
- **Toplu Veri İçe Aktarma (`Data Import`):** Geçerli `^{önek}[0-9]{5}$` formatındaki mevcut kodlar içe aktarma sırasında korunur ve ilgili sayaç otomatik olarak yukarı senkronize edilir.
- **Sayaç Güvenliği (`bench migrate` Koruması):** Eski statik `Document Naming Rule` fixture yapısı kaldırılmıştır (eski kurallar `v4_7` yamasıyla pasife alınmıştır). `KTAItem.autoname()` metodu `tabSeries` satır kilidi (`FOR UPDATE`) ve `tabItem` tablosundaki mevcut en yüksek numarayla mutabakat yaparak çalışır; böylece `bench migrate` sayacı asla geri almaz; ayrıca henüz işlem görmemiş **en son açılan kart silindiğinde** (`after_delete`), numarasının boşa gitmemesi için sayaç kalan en yüksek koda geri çekilir (aradaki eski bir kart silinirse boşluk doldurulmaz, en yüksek mevcut numaradan devam eder).

---

## 🧱 11. Teknik Mimari, Servis Katmanı ve Dosya Yapısı

Eski `erpnextkta/rest-api/` klasörü kaldırılarak tüm stok ve sayım servisleri modül içi `erpnextkta/kta_stock/services/` altında birleştirilmiştir:

- **Backend Servisleri (`erpnextkta/kta_stock/` ve `overrides/`):**
  - `erpnextkta/overrides/item.py`: `KTAItem` DocType sınıf geçersiz kılması (override); `autoname()` ve `after_delete()` ile dinamik ürün kodu üretimi, açıklama koruma ve `tabSeries` `FOR UPDATE` sayaç mutabakatı/geri çekme mantığı.
  - `erpnextkta/patches/v4_7/disable_legacy_item_naming_rules.py`: Eski statik `Document Naming Rule` kayıtlarını pasife alan migrasyon yaması.
  - `erpnextkta/overrides/stock_reconciliation.py`: `StockReconciliation` DocType sınıf geçersiz kılması (override); `remove_items_with_no_change` ile sıfır fark satır koruması, `on_cancel` ve `on_trash` kancalarıyla `_cleanup_associated_labels_and_batches` ve `delete_labels_with_print_logs` rollback otomasyonu.
  - `erpnextkta/kta_stock/setup.py`: `after_migrate` hook'u ile özel `Stock Entry Type` kayıtlarını güvenceye alır.
  - `erpnextkta/kta_stock/services/relabeling_service.py`: `is_standard_kta_box_batch`, `extract_base_lot`, `generate_new_base_lot`, `allocate_next_box_batches`, `resolve_item_default_label_type`, `resolve_batch_label_metadata`, `get_batch_ledger_balances`, `delete_labels_with_print_logs`, `upsert_box_label`, `sync_batch_label_to_ledger_balance`, `create_package_split_repack`.
  - `erpnextkta/kta_stock/services/stock_reconciliation_service.py`: `get_items_static`, `create_stock_reco_docs_for_warehouse_group`, `list_stock_reconciliations`, `get_stock_reconciliation_label_preview`, `submit_and_print_stock_reconciliation`, `relabel_submitted_stock_reconciliation`.
  - `erpnextkta/kta_stock/services/stock_reconciliation_dashboard_service.py`: `get_years`, `get_dashboard`, `get_item_details`.
  - `erpnextkta/kta_stock/services/stock_reconciliation_lock.py`: `validate_unique_draft_stock_reco_per_set_warehouse` ve `validate_stock_entry_warehouse_lock`.
  - `erpnextkta/kta_stock/label_manager.py` & `erpnextkta/overrides/KTAStockEntry.py`: v15 `serial_and_batch_bundle` kaynak depo çözümü, `enqueue_print_labels_by_names`, `Package Split` tek ürün validasyonu ve iptalde PR etiketlerinin defter bakiyesine geri senkronizasyonu (`erpnextkta/overrides/serial_batch_bundle_doc.py` `autoname()` genişletmesi dahil).
- **Frontend SPA (`erpnextkta/public/stock-reco-dashboard/`):**
  - `App.vue`, `types.ts`, `utils/analyticsHelpers.ts`, `components/BulkCreateRecoModal.vue`, `components/RecoDocumentsList.vue`, `components/RecoLabelingWorkspace.vue`, `components/RecoAnalyticsTab.vue`, `components/RecoItemDrawer.vue` (`erpnextkta/kta_stock/page/stock_reco_dashboard/`).
- **Otomatik Testler:**
  - `erpnextkta/tests/test_item_auto_naming.py`
  - `erpnextkta/kta_stock/tests/test_relabeling_service.py`
  - `erpnextkta/kta_stock/tests/test_label_manager.py`
  - `erpnextkta/kta_stock/tests/test_stock_reconciliation_relabeling.py`
  - `erpnextkta/tests/test_stock_reconciliation_override.py`
  - `erpnextkta/tests/test_stock_entry_labeling.py`

</main>

