---
layout: default
title: "KTA Stok ve Lojistik Kılavuzu"
---

<main class="container" markdown="1">

# 📦 KTA Stok ve Lojistik Kılavuzu

**KTA Stok Modülü**, ERPNext'in standart depo hareketlerini akıllı parti bölme (Smart Batch Splitting), Zebra (ZPL) entegrasyonu ve sıfır toleranslı Giriş Kalite Kontrol (GKK) kısıtlamalarıyla güçlendiren özel bir altyapıdır.

Bu kılavuz, depo personelinin ve lojistik yöneticilerinin günlük işlemlerde bu sistemi nasıl kullanması gerektiğini özetler.

---

## 📥 1. Mal Kabul (Purchase Receipt) İşlemleri ve KTA Mal Giriş Süreci

Tedarikçilerden gelen hammaddelerin fabrikaya alınması, uluslararası lojistik aşamaları, antrepo bekleme havuzu ve gümrük millileştirme süreçlerinin uçtan uca takip edildiği resmi iş akışıdır (Workflow).

### 🗺️ Lojistik ve İthalat İş Akışı (KTA Mal Giriş Süreci)

`Mal Girişe Hazır` ➔ `🚢 Yolda (ETA Zorunlu)` ➔ `🏛️ Antrepoda (Bekleme Havuzu)` ➔ `⚡ Gümrüklemede (+2 Gün)` ➔ `🏭 Mal Giriş` ➔ `✅ Kabul Edildi (GKK)`  
*(Kapıda Ret Durumunda: `Mal Giriş` ➔ `⚠️ Mal Kabul Uyuşmazlığı`)*

Sistem, malzemenin fiziksel yolculuğunu ve gümrük süreçlerini takip etmeniz için `KTA Mal Giris Sureci` iş akışını sunar. İlgili belge üzerinden rol yetkilerinize göre şu statülerle ilerleyebilirsiniz:
1. **Mal Girişe Hazır:** Satın alma tarafından (`Purchase User`) oluşturulan başlangıç taslak durumudur. Yerli alımlar `Stock User` tarafından doğrudan **Mal Giriş** aşamasına alınabilir. İthalat alımlarında ise `KTA Gümrük Sorumlusu` **İthalat Başlat** aksiyonunu tetiklediğinde açılan pencerede zorunlu **Tahmini Varış Tarihi (ETA)** (ve isteğe bağlı **Yükleme Tarihi**) bilgisi istenir; tarih girilip onaylandıktan sonra belge **Yolda** statüsüne geçer ve **İthalat** sekmesi açılır. (İade belgeleri doğrudan **Kabul Edildi** durumuna onaylanır.)
2. **Yolda:** İthalat sevkiyatı tedarikçiden yola çıktı (`KTA Gümrük Sorumlusu`). **İthalat** sekmesi bu aşamadan itibaren erişilebilir olur ve **Tahmini Varış Tarihi (ETA)** alanı `Yolda` statüsündeki irsaliyeler için zorunludur. Buradan **Antrepoda** aşamasına veya doğrudan **Mal Giriş** aşamasına ilerletilebilir.
3. **Antrepoda:** Ürün gümrük antreposunda bekliyor (`KTA Gümrük Sorumlusu`). Gümrük işlemleri başlatıldığında **Gümrüklemede** statüsüne alınır.
4. **Gümrüklemede:** Antrepodan çıkış için gümrükleme işlemleri yürütülüyor (`KTA Gümrük Sorumlusu`). İşlem tamamlandığında belge **Mal Giriş** aşamasına geçirilir.
5. **Mal Giriş:** Ürün fiziksel olarak depo kapısına yanaştı. Depo personeli (`Stock User`) sayım ve kontrol sonrası belgeyi **Kabul Edildi** durumuna onaylayabilir veya eksik/hatalı teslimatta **Mal Kabul Uyuşmazlığı** bildirebilir.
6. **Mal Kabul Uyuşmazlığı:** Sayım veya teslimat sırasında uyuşmazlık tespit edilen taslak belgelerdir. İthalat kaynaklı uyuşmazlıklar `KTA Gümrük Sorumlusu` tarafından çözülerek **Mal Giriş**, **Gümrüklemede** veya **Yolda** aşamasına döndürülür; yerli uyuşmazlıklar ise `Purchase User` tarafından çözümlenerek **Mal Giriş** aşamasına alınır.
7. **Kabul Edildi (Submit):** Belge resmi olarak onaylanır; sistem stok miktarlarını artırır ve otomatik Zebra barkod etiketlerini basar.

| Aşama (State) | Tetikleyici / Buton | Yetkili Rol | Açıklama, Zorunlu Alanlar ve Planlama Etkisi |
| :--- | :--- | :--- | :--- |
| **Mal Girişe Hazır** | İrsaliye Açılışı | Purchase User | Yurtiçi satınalmalar veya tedarikçiye iade irsaliyeleri (`is_return = 1`) için başlangıç aşamasıdır. |
| **Yolda (In Transit)** | `İthalat Başlat` | **KTA Gümrük Sorumlusu** | Yurtdışından sevk edilen malzemeler içindir. Yalnızca KTA Gümrük Sorumlusu rolüne sahip kullanıcılar tarafından başlatılabilir. **İthalat sekmesindeki `tahmini_varis_tarihi` (ETA) zorunludur.** Ret (`Reject`) halinde `Mal Girişe Hazır`a döner. |
| **Antrepoda** | `Antrepoya Al` | **KTA Gümrük Sorumlusu** | Malzeme gümrük sahasına/antrepoya ulaşmış ve `gumruge_gelis_tarihi` işlenmiştir. Henüz çekim kararı verilmediği için MRP'de takvime yığılmaz, **"Antrepoda Bekliyor"** rezervi olarak izlenir. Ret (`Reject`) halinde `Yolda`ya döner. |
| **Gümrüklemede** | `İşlem Başlat` | **KTA Gümrük Sorumlusu** | Gümrükleme başlatıldığında tetiklenir. `antrepo_clearance_days` (2 gün tampon) eklenerek fabrikaya kesin varış tarihi hesaplanır. Ret (`Reject`) halinde tam bir önceki adım olan `Antrepoda`ya döner. |
| **Mal Giriş** | `Antrepodan Çek` / `İthalatı Gerçekleştir` | **KTA Gümrük Sorumlusu** | İthalat tamamlanmış, kamyon fabrika mal kabul kapısına yanaşmıştır. Depocu fiziki sayım ve kontrolünü yapar. |
| **Mal Kabul Uyuşmazlığı** | `Uyuşmazlık Bildir` | **Stock User** (Depocu) | Sayımda evrak, miktar veya hasar uyuşmazlığı tespit edildiğinde tetiklenir. Açılan diyalogdan **Uyuşmazlık Nedeni** ve **Açıklaması** girilmesi zorunludur. MRP'de arz kesinlikle **0** kabul edilir. |
| **Kabul Edildi (Submit)** | `Onayla (Submit)` | Quality / Stock User | Sayım tamamlanıp onaylandığında stoklar artar, Smart Batch Splitting ile partilenir, Zebra SUT barkodları basılır ve GKK karantinası başlar. |

### 🔒 Görevler Ayrılığı ve Adım Adım Geri Dönüş (Rollback) Zinciri
1. **Gümrük Yetkisi İzolasyonu:** Depo personeli (`Stock User`), `Purchase User` rolüne sahip olsa dahi `Yolda`, `Antrepoda` ve `Gümrüklemede` statülerindeki hiçbir butonu göremez ve tetikleyemez.
2. **Sıralı Geri Dönüş Zinciri:**
   - `Gümrüklemede` Reject ➔ `Antrepoda`
   - `Antrepoda` Reject ➔ `Yolda`
   - `Yolda` Reject ➔ `Mal Girişe Hazır`
3. **Uyuşmazlık Çözümü (`Mal Kabul Uyuşmazlığı`):**
   - **İthalat Belgelerinde (`is_import = 1`):** Yalnızca `KTA Gümrük Sorumlusu` çözebilir (`Sorun Çözüldü` ➔ `Mal Giriş`, `Gümrüğe İade` ➔ `Gümrüklemede` / `Yolda`).
   - **Yurtiçi Belgelerinde (`is_import = 0`):** `Purchase User` çözebilir (`Sorun Çözüldü` ➔ `Mal Giriş`).

> **⚠️ Önemli Not:** "Onayla" (Submit) butonuna basılana kadar sistem stokları artırmaz ve etiket basmaz. Ancak onay öncesindeki tüm aşamalar (Yolda, Antrepoda, Gümrüklemede) MRP Malzeme İhtiyaç Raporunda açık teslimat arzı olarak anlık izlenir.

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
- **Kısmi Bölme & FIFO/GKK Mirası (`allocate_next_box_batches`):** Standart bir kutu bölündüğünde aynı 7 haneli lottan sıradaki `000x` kutu üretilir. Kaynak `Batch` üzerindeki `supplier`, `reference_doctype` / `reference_name` (mal kabul ve GKK kilidi izlenebilirliği), `manufacturing_date` (FIFO yaşı) ve `expiry_date` alanları birebir kopyalanır. Hat ikmal FIFO motorunda (`_fifo_candidate_sort_key`: `expiry_date → manufacturing_date → creation`) `manufacturing_date` dikkate alındığından raf transferi, koli bölme/birleştirme ve geçmiş tarihli irsaliyelerde en eski üretim/irsaliye tarihli (`IRS01`) koli ilk sırada kalır.
- **LEGACY ve Partisiz Stok Standardizasyonu (`generate_new_base_lot`):** `LEGACY-...` veya standart dışı partilerde benzersiz yeni 7 haneli kök lot ve `{7Hane}0001..N` kutular oluşturulur.
- **Boş Etiket Temizliği (`clear_empty_labels`):** Yalnızca SABE kaydı hiç olmayanlar değil, hareket görüp tüm depolardaki net `SLE + SBE` bakiyesi `<= 0` seviyesine düşen tüm `Depo Giriş Etiketi` kayıtları da güvenle temizlenir.

### Özel Stock Entry Type Kuralları (`erpnextkta/kta_stock/setup.py`)
`hooks.py:after_migrate` üzerinden idempotent kurulan ve etiket davranışını yöneten tipler:

| Stock Entry Type | Purpose | `custom_etiket_basilabilir` | Şablon | İş Kuralı ve Davranış |
|---|---|---|---|---|
| `Return from Production Supply` | `Material Transfer` | `1` | `Depo Giriş Etiketi` | Üretim hatlarından (`150x`) hammadde raflarına (`110`) **tam kalan** standart kutuların iadesidir. `upsert_box_label` mevcut `Purchase Receipt` referansını silmeden miktar/depo alanlarını günceller ve etiket basar; iptalde etiket defter bakiyesine geri senkronlanır. |
| `Package Split` | `Repack` | `1` | `Depo Giriş Etiketi` | Koli/parti bölme ve `LEGACY` dönüşümleri içindir (`create_package_split_repack`). **Tek belge = tek `item_code` ve tek kaynak kutu** kuralı `KTAStockEntry.validate()` ile korunur (`{0} allows only one item per Stock Entry.`). Yeni `000x` kutulara etiket basılır, kaynak kutu kalan bakiyesi senkronize edilir. |
| `Package Merge` | `Repack` | `1` | `Depo Giriş Etiketi` | Aynı ürüne ait `>= 2` tam kutuyu tek partide birleştirmek içindir (`create_package_merge_repack`). **Tek belge = tek `item_code`** kuralı `KTAStockEntry.validate()` ile korunur; aynı lot kesintisiz birleşir, karma/standart dışı lot `allow_mixed_lots=1` onayıyla yeni `7+4` lot ve `KARMA LOT` etiket referansı alır. İptal/silmede tüketilen kaynak etiketler geri yüklenir. |
| Standart `Material Transfer` & Standart `Repack` | `Material Transfer` / `Repack` | `0` | *Yok* | Normal masaüstü transfer/repack belgeleri ile `110 → 150x` tam koli hat ikmalleri tamamen sessizdir (otomatik etiket basılmaz). |

> **Önemli ERPNext Çekirdek Kuralı (`set_stock_entry_type`):** ERPNext'te `se.set_stock_entry_type()` metodu `stock_entry_type` alanını `is_standard = 1` ile ezer. Bu nedenle `Return from Production Supply`, `Package Split` veya `Package Merge` oluşturan servisler `se.stock_entry_type` atandıktan sonra `set_stock_entry_type()` çağırmamalıdır.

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

## 📱 11. Bağımsız PDA Depo Merkezi (`/pda`)

El terminalleri (Zebra, Honeywell vb.) için Desk yükünden tamamen izole edilmiş, tam kurulabilir HTML5 PWA (`/pda-manifest.webmanifest`, `pda-hub/icons/`, `/pda-sw.js`) + Vue 3 SPA saha operasyon portalıdır.

### Rol Modeli, Saf `Website User` İzolasyonu ve Cihaz Güvenliği
- **Standalone PWA Kabuğu (`erpnextkta/www/pda.html`, `erpnextkta/www/pda.py`):** `web.html` şablonundan türemez; yalnızca `/pda-manifest.webmanifest`, `pda-hub/icons/` ikon/favicon bağlantıları (`favicon-32.png`, `apple-touch-icon.png` ve `apple-mobile-web-app-*` meta etiketleri), `pda-hub.bundle`, `csrf_token`, `boot_json` (`load_translations`) ve `pda_boot_json` enjekte edilir. Portal giriş kapısı `ALL_PDA_ROLES` kümesini kullanır.
- **Kurulabilir PWA & Service Worker (`/pda-sw.js` ← `erpnextkta/www/pda_sw.py`, `erpnextkta/www/pda-sw.js`):**
  - *Manifest & İkon Seti:* `erpnextkta/public/pda-hub/manifest.webmanifest` (`start_url: "/pda"`, `scope: "/pda"`, `display: "standalone"`) kaynağından okunarak `erpnextkta/www/pda_manifest.py` (`no_cache = 1`, `sitemap = 0`, `context.base_template = None`) ve `erpnextkta/www/pda-manifest.webmanifest` üzerinden `/pda-manifest.webmanifest` rotasında `Content-Type: application/manifest+json` başlığıyla (Guest erişimine açık olarak) servis edilir; `pda-hub/icons/` altındaki KTA logo/ikonları (`favicon-32.png`, `icon-192.png`, `icon-512.png`, `apple-touch-icon.png`) ile el terminali ana ekranına kurulabilir.
  - *Misafir Erişimi & Önbellek Sürümlemesi:* `pda_sw.py` (`no_cache = 1`, `sitemap = 0`, `context.base_template = None`) login yönlendirmesi olmadan `build_version` tabanlı `kta-pda-<build_version>` önbellek adını Jinja ile üretir; `activate` aşamasında eski `kta-pda-*` önbellekleri temizlenir ve `install` aşamasında statik asset hataları kurulumu kırmaz (`cache.add(url).catch(...)`).
  - *Network-First Gezinme & Çevrimdışı Ekran:* Oturum bazlı `csrf_token` ve kilit durumu gömülü olduğu için `/pda` HTML yanıtı **asla önbelleğe alınmaz** (`event.request.mode === "navigate"`). Ağ hatasında HTTP `503` ile *"KTA Depo Terminali — Ağ Bağlantısı Yok"* başlığı ve `window.location.reload()` çağıran `"Tekrar Dene"` butonlu sade offline HTML döner.
  - *Statik Varlık Önbelleği & İstisnalar:* `/assets/erpnextkta/pda-hub/` ve `/assets/erpnextkta/dist/` altındaki `pda-hub.bundle` varlıkları *Stale-While-Revalidate* stratejisiyle sunulur (`200` yanıtları arka planda güncellenir). `GET` dışı istekler, farklı originler ile `/api/`, `/login`, `/logout` yolları yakalanmaz.
  - *El Terminallerinde HTTPS Zorunluluğu:* Service Worker (`/pda-sw.js`) kaydı ve tarayıcı *"Uygulamayı Yükle / Ana Ekrana Ekle"* kurulumu için üretimdeki tüm el terminallerinden `/pda` adresine geçerli sertifikalı **HTTPS** üzerinden erişilmesi zorunludur (`localhost` hariç HTTP kökenlerde Service Worker çalışmaz).
- **Merkezi Rol ve Modül Kayıt Defteri (`PDA_MODULE_REGISTRY` & `ALL_PDA_ROLES`):** Sabit `PDA_DEPARTMENTS` filtresi kaldırılmıştır. Stok modülü yetkisi `PDA_STOCK_ROLES = {"KTA PDA Stock User", "Stock Manager", "System Manager"}` ile tanımlanır; genel ofis `Stock User` rolü `ALL_PDA_ROLES` içinde yer almaz ve `/pda` ile tüm PDA uçlarından `frappe.PermissionError` ile reddedilir.
- **Saf `Website User` Rolü (`KTA PDA Stock User`):** `erpnextkta/kta_stock/setup.py` (`setup_pda_roles_and_permissions()`) üzerinden `desk_access = 0` ve `home_page = "/pda"` ayarlarıyla oluşturulur; doğrudan `/login` sonrası `/me` yerine `/pda` ekranına yönlendirir ve `/app` Desk erişimini engeller. 8 çekirdek belge (`Stock Entry`, `Serial and Batch Bundle`, `Batch`, `Stock Ledger Entry`, `Item` [`read`, `select`], `Warehouse`, `KTA Stock Label`, `KTA Line Replenishment Order`) için `Custom DocPerm` tanımlanır (`Item` `select` izni `get_incoming_rate` ve bağlantı alanı doğrulamalarıyla uyumluluk sağlar).
- **`pda_user_guard.py` (`doc_events`) Koruması:** `override_doctype_class["Employee"]` (`hrms.overrides.employee_master.EmployeeMaster`) ezilmeden `hooks.py` `doc_events` (`Employee.before_save`, `User.before_validate`, `Employee.on_update`) üzerinden çalışır. Yalnızca `KTA PDA *` (`desk_access = 0`) rolüne sahip ve hiç `desk_access = 1` rolü olmayan kullanıcıların `Employee` kaydı güncellendiğinde `Employee.update_user()` tarafından otomatik eklenen `"Employee"` rolünü bellekten çıkarır; Desk rollü kullanıcılara ve `User` formundaki manuel atamalara dokunmaz.
- **30 Günlük Cihaz Çerezi (`kta_pda_device`):** Yetkili bir PDA kullanıcısı `/pda` rotasını açtığında HMAC-SHA256 imzalı HTTP-only çerez set edilir (`set_pda_device_cookie`). Geçerli çerez taşımayan `Guest` istekleri `/login?redirect-to=/pda` yönlendirmesi alır; RPC uçlarında `frappe.PermissionError` fırlatılır.
- **Departmansız PIN Doğrulama & Oturum Geçişi (`verify_pda_pin`):** Departman kısıtı olmaksızın aktif `Employee`, etkin `User` (`enabled = 1`), `ALL_PDA_ROLES` kesişimi ve tanımlı `Employee.custom_pda_pin` kaydına sahip operatörler kilit ekranında listelenir (`get_pda_operators`); henüz PIN'i olmayan kullanıcılar `"Farklı Kullanıcı ile Giriş Yap"` ile oturum açabilir veya yöneticisinden Ayarlar üzerinden başlangıç PIN'i alabilir. 4 haneli `Employee.custom_pda_pin` sabit zamanlı (`hmac.compare_digest`) doğrulanır; `pda_pin_fail:{employee}` cache anahtarı üzerinden 5 hatalı denemede 300 saniye kilit uygulanır. Başarılı girişte `LoginManager.login_as(emp.user_id)` ile gerçek Frappe oturumu açılır.
- **Otomatik Kilit (`300s`) ve Devret (`pda_handover_logout`):** 5 dakika hareketsizlikte (`useInactivityLock`) veya `[Devret ↩]` butonunda Frappe oturumu sonlandırılır, `clearMenuSessionState()` ile menü/kategori/çekmece durumu sıfırlanır, cihaz çerezi korunur, `_build_pda_translations_payload("Guest")` ile varsayılan Türkçe sözlük paketi dönülerek taze `csrf_token` ile PIN ekranına dönülür.
- **Yazıcı Eşleşmesi & `KTA Printer Permission`:** `setup_pda_roles_and_permissions()`, `KTA Printer Permission` (`istable: 0`; `printer`, `role`, `can_print`) üzerinde `role = "Stock User", can_print = 1` kaydı olan kısıtlı Zebra yazıcılara idempotent olarak `role = "KTA PDA Stock User", can_print = 1` belgesi ekler; izin kaydı olmayan herkese açık yazıcılara dokunmaz. Çalışma anında `ZebraPrinterManager.get_printer_for_user()` aktif oturum kullanıcısının `KTA User Zebra Printers` (`printer`, `fallback_printer`) tercihini ve `ZebraPrinterManager._user_can_print(user, printer_name)` yetkisini kullanır.
- **Backfill Migration (`erpnextkta.patches.v4_4.setup_pda_stock_role_and_backfill`):** Rol ve izin kurulumunu çalıştırır; mevcut aktif `AMBAR`/`Sevk` çalışanlarından etkin `Stock User` veya `Stock Manager` hesabına sahip olanlara eski Desk rollerini silmeden tahribatsız biçimde `KTA PDA Stock User` rolünü ekler.

### İki Satırlı Üst Bar, Çok-Modüllü Menü (`Stock`), 5 Saha Modülü ve Ayarlar (`PdaSettingsView`)
- **İki Satırlı Üst Bar & Çekmece (`PdaHubApp.vue`, `PdaMenuDrawer.vue`, `LauncherHome.vue`, `types.ts`):** `get_pda_boot_data()` ve `verify_pda_pin()` yanıtlarındaki `menu_categories` ağacını kullanır (`Stock` menüsü altında 5 ekran; `LauncherHome.vue` `accent-purple` kart kenarlığını destekler). Tek yetkili kategoride (`Stock`) doğrudan 5 ekran kartı açılır; çoklu kategoride kategori seçim ekranı, `0` kategoride `"Yetkili Modül Bulunamadı"` ekranı gösterilir. Dar mobil ekranlarda taşmayı önlemek için `.pda-topbar` içinde yalnızca `[data-testid="topbar-menu-btn"]` (`☰ Menü`), statik `[data-testid="topbar-brand"]` (`📱 KTA PDA`) ve sağdaki operatör/sayaç/devret öğeleri bulunur; `activeModule !== "home"` veya çoklu kategoride kategori seçiliyken hemen altında açılan `.pda-subbar` (`[data-testid="pda-subbar"]`) üzerinde `[data-testid="topbar-back-btn"]` (`← Geri`) ve tam esneyen `[data-testid="topbar-breadcrumb"]` (`KTA PDA` / `Ana Modüller › Stock` / `Stock › ...` / `Ayarlar`) render edilir (`<PdaMenuDrawer>` `<Teleport to="body">` içindedir). Çekmecenin altındaki sabit `AYARLAR` (`[data-testid="drawer-settings-group"]` → `[data-testid="drawer-item-settings"]`) tüm PDA rollerine açıktır (`PdaUtilityScreenKey = "settings"`). `activeOperator && !activeOperator.has_pin` durumunda `LauncherHome.vue` içinde `[data-testid="missing-pin-banner"]` ve `[data-testid="missing-pin-cta"]` (`Şimdi Belirle`) banner'ı gösterilir.
- **Self-Servis Ayarlar, PIN Yönetimi, Yazıcı Tercihi ve Canlı Dil/Tema (`PdaSettingsView.vue`, `PdaPinSettingsCard.vue`, `pdaPreferences.ts`, `frappeShim.ts`):**
  1. *Kişisel PIN & Yönetici Sıfırlama:* `PdaPinSettingsCard.vue` `has_employee = false` durumunda bilgi kutusu gösterir; `has_pin = false` ise ilk kurulum (`mode="initial"`), `has_pin = true` ise `Mevcut PIN İle` (`mode="current_pin"`) veya `PIN'imi Unuttum (Şifre İle)` (`mode="account_password"`, cache `pda_pwd_fail:{user}` ile 5 deneme / 300s kilit) modlarını sunar. PIN yazımları `Employee.save()` yan etkilerinden kaçınmak için doğrudan `set_encrypted_password("Employee", emp.name, clean_new, fieldname="custom_pda_pin")` üzerinden yapılır ve ilgili kilit anahtarlarını temizler. `pda_admin_reset_operator_pin` kendi kendine sıfırlamayı reddeder; `_get_manageable_pda_operators(caller_user)` `Stock Manager` için yalnızca yönetici olmayan saf PDA operatörlerini (`not (Stock Manager | System Manager)`), `System Manager` için ise kendisi dışındaki tüm aktif PDA operatörlerini döndürür.
  2. *Zebra Yazıcı Seçimi & Bağlantı Testi:* Yalnızca `ZebraPrinterManager._user_can_print(user, printer_name)` filtresinden geçen yazıcılar listelenir; `printer == fallback_printer` reddedilir ve `KTA User Zebra Printers` kaydı `ignore_permissions=True` ile güncellenir (her iki alan boşaltılırsa `disabled = 1`). `pda_test_printer_connection` çıktı/log üretmeden `ZebraPrinterManager().check_printer_status(clean_name)` ile anlık durum döner.
  3. *Cihaz Tercihleri & Sayfa Yenilemesiz Dil Değişimi:* `pdaPreferences.ts` tema (`kta_pda_theme` → `<html data-theme="dark">`) ve sesli uyarı (`kta_pda_sound`) tercihlerini fiziksel terminale `localStorage` üzerinden kaydeder; `line-replenishment-pda/utils/audio.ts` içindeki `playBeep()` `localStorage.getItem("kta_pda_sound") === "0"` olduğunda sessiz döner. `frappeShim.ts` içindeki reaktif `runtimeLocaleState` ve `setRuntimeTranslations(lang, messages)` yardımcıları `verify_pda_pin`, `pda_handover_logout` ve `pda_update_user_language` dönüşlerindeki `lang` + `messages` sözlüğünü anında Vue arayüzüne yansıtır; ortak `line-replenishment-pda/components/{PickingItemCard,TransferFooter,OrderSelector}.vue` bileşenleri `[data-theme="dark"]` ile uyumludur (`PickingItemCard.vue` sadeleştirilerek 248 satıra indirildi).
1. **Hat İkmal Toplama (`PickingModuleView.vue` & legacy `PdaApp.vue`):** `line_replenishment_picking` ve `complete_line_replenishment_picking` uçları `_require_replenishment_picking_access()` (`_PICKING_ALLOWED_ROLES` + `KTA Line Replenishment Order` izni) ile korunur; `Guest` ve yetkisiz kullanıcılar reddedilirken saf `KTA PDA Stock User` sorunsuz toplama yapabilir (`override_item_source` ve `cancel_line_replenishment_order` mevcut Desk akışını korur).
   - **Yaklaşım A Yürüyüş Listesi & Tablet / Fixed Footer UX:** `get_replenishment_order_details()` sunucuda `_natural_shelf_sort_key`, istemcide `compareShelfNames()` (`types.ts`) ile bekleyen kartları doğal raf yürüyüş sırasıyla (`W1A-02-01 → W1A-10-01`) dizer. Ortak `useLineReplenishmentPicking.ts` composable'ı `Bekleyen / Toplanan / Atlanan` sekmelerini yönetir; okutulan ve atlanan kartlar `PickingItemCard.vue` içinde tek satıra katlanır (`↩ Geri Al` destekli). Partili (`1 Kutu = 1 Parti`, `isBatchTrackedRow`) ürünlerde manuel `Toplandı` checkbox'ı, `- / +` stepper, miktar inputu ve `Tümünü Al` düğmesi kaldırılmıştır (yalnızca partisiz `has_batch_no = 0` ürünlerde miktar girişi + `✓ Onayla` istisnası sunulur). Çift okutma koruması (miktar artmaz), partili üründe salt `item_code` reddi ve `resolve_scanned_barcode(barcode, order_name)` üzerinden (`sut_barcode` alanında 11 haneli koli `Batch` kaydını, `batch` alanında ise 7 haneli ana lotu taşıyan `İş Emri Etiketi` okutmalarının canlı koli `Batch` kaydına çözümlenmesi dahil) `already_in_target` / `batch_disabled` / sıfır bakiye korumaları uygulanır. `@media (min-width: 768px)` tablet düzeninde `max-width: 960px` kapsayıcı içinde 2 kolonlu üst kontrol ve 2 kolonlu bekleyen kart gridi, `TransferFooter.vue` içinde ise `position: fixed; bottom: 0; z-index: 38` alt aksiyon çubuğu kullanılır.
   - **Katı FIFO & Tek Tıkla Onaylı FIFO Sapma Denetimi:** Önerilen FIFO partisi (`suggested_batch_no`) okutulduğunda (sırasız çoklu kutu dahil) satır sessizce onaylanır; farklı parti okutulduğunda `<Teleport to="body">` `FifoOverrideModal.vue` açılır (canlı raf + tam koli bakiyesi doğrulamalı). Tek tıkla onaylandığında `KTA Line Replenishment Item` (`is_skipped`, `skipped_by`, `is_fifo_override`) üzerine `is_fifo_override = 1` işlenir; backend `complete_line_replenishment_picking` partili tam koli transferinde `%15` manuel tavan yerine gerçek tam koli bakiyesini (`abs(picked_qty - live_qty) <= 1e-6`) doğrular ve `_build_replenishment_audit_remarks()` ile hem `Stock Entry.remarks` hem `KTA Line Replenishment Order.remarks` içine `[FIFO SAPMASI]` denetim kaydını yazar.
   - **Eksik Ürün Atlama (RBAC) & Otomatik İptal / Yeniden Açığa Düşme:** `_SKIP_ALLOWED_ROLES = {"Stock Manager", "System Manager"}` (`can_skip_items`) yetkisine sahip kullanıcılar bulunmayan kalemleri `SkipItemModal.vue` (`Atla`) ile geçebilir (`PermissionError` korumalı). Kısmi atlamada yalnızca toplanan kalemler için `Stock Entry` oluşur (`Completed`, `[ATLANAN KALEMLER]` notlu); tüm satırlar atlanırsa (`not se_items`) boş `Stock Entry` oluşturmadan `order.stock_entry = None`, `order.status = "Cancelled"` kaydedilir ve `""` döner. Atlanan kalemler `reservation_deficit_service._get_drafts_by_item()` (`docstatus = 0 AND status = 'Draft'`) mekanizmasıyla bir sonraki ikmal taramasında otomatik olarak yeniden açığa (`deficit`) düşer.
   - **FIFO Sıralama Kuralı (`expiry_date → manufacturing_date → creation`):** `line_replenishment_service.py` içinde `_fifo_candidate_sort_key` ile `allocate_fifo_batches()` ve `bulk_allocate_fifo_batches()` raf transferi, koli bölme/birleştirme (`manufacturing_date` mirası) ve geçmiş tarihli irsaliyelerde en eski üretim/irsaliye tarihli (`IRS01`) koliyi ilk sırada tutar.
2. **Koli Bölme ve Etiketleme (`PackageSplitView.vue` → `pda_package_split`):** `_require_pda_screen_access("split")` ile korunur; tek kısmi ayırma veya çoklu kutu kırılımı destekler (`create_package_split_repack`). Hedef kutular `KTAStockEntry.on_submit()` ile tek sefer basılır; kalan bakiye `> 0` ve `reprint_source_label = 1` ise yalnız kaynak etiket yeniden kuyruğa eklenir.
3. **Koli Birleştirme (`PackageMergeView.vue` → `pda_package_merge` & `create_package_merge_repack`):** `PDA_MODULE_REGISTRY` içinde `"split"` ardından `"merge"` anahtarıyla (`accent-purple`) tanımlıdır ve `_require_pda_screen_access("merge")` ile korunur (`setup.py` `STOCK_ENTRY_TYPES` içinde `Package Merge` / `purpose="Repack"`). Aynı `item_code` için `>= 2` benzersiz `(batch_no, warehouse)` kutusunun kaynak deposundaki tam pozitif defter bakiyesi birleştirilir (`1 Kutu = 1 Parti`); aktif yaprak depo, aynı `company`, `resolve_warehouse_barcode` (hedef raf barkodu için), `validate_stock_entry_warehouse_lock` ve `validate_batch_qi_on_transfer` tam uygulanır, opsiyonel `target_warehouse_barcode` verilmezse ilk kutunun deposu kullanılır. Tüm standart `7+4` kutular aynı 7 haneli lot ön ekindeyse uyarı olmadan sıradaki kutu partisi ve PR/WO/GKK + `min(expiry_date)` meta verisi devralınır; farklı lot veya standart dışı partide (`is_mixed_lot = True`) frontend `<Teleport to="body">` Karma Lot Onay Modalı (`[data-testid="mixed-lot-confirm-modal"]`) açılır ve backend `allow_mixed_lots=1` olmadan işlemi reddeder. Onaylı karma lotlarda ağırlıklı ortalama değerleme uygulanır, yeni `7+4` karma lot üretilip `Batch.reference_doctype = "Stock Entry"` / `Batch.reference_name = se.name` bağlanır, `resolve_batch_label_metadata()` `"KARMA LOT"` dalıyla hedef etikete `quality_ref = "KARMA LOT"` basılır ve 3 katmanlı denetim izi (`Stock Entry Type`, `Stock Entry.remarks`, `Batch.description`) kaydedilir. `KTAStockEntry` tek ürün koruması (`_validate_single_item_package_split`) `"Package Merge"` belgesine de uygulanır; `on_cancel` / `on_trash` sırasında `_clear_batch_reference_links()` ile `LinkExistsError` önlenir ve `_sync_relabeling_on_cleanup()` bakiye dönen tüketilmiş kaynak kutuların `KTA Stock Label` kayıtlarını `upsert_box_label` ile geri yükler.
4. **Depo Raf Transferi (`MaterialTransferView.vue` → `pda_material_transfer`):** `_require_pda_screen_access("transfer")` ile korunur; operatör farklı ürün, parti veya kaynak raflardan gelen bir ya da birden fazla koliyi üstteki `BarcodeScannerBar` üzerinden art arda sepete okutup (yanlış satırı `✕` ile çıkarabilir, çoklu bakiyeli partide kaynak depo seçebilir; hata durumunda sepet ve `#transfer-target-input` odağı korunur) sepet üstündeki `Adım 2: Hedef Raf Barkodu` (`#transfer-target-input`) alanıyla tek bir atomik `Material Transfer` `Stock Entry` belgesi oluşturur (karma kaynaklı kolilerde üst `from_warehouse` boş bırakılarak satır bazlı `s_warehouse` yazılır). `1 Kutu = 1 Parti` tam kutu transferi zorunludur; `(batch_no, source_warehouse)` mükerrerlik, tek şirket, `resolve_warehouse_barcode` (şirket soneksiz/ekli ve SAP önekli raf barkodları), taslak sayım kilidi ve GKK kalite onayı atomik doğrulanır ve aktarılan tüm koliler için `sync_batch_label_to_ledger_balance` + `KTA Stock Label` (`source_warehouse`, `target_warehouse`) alanları (`batch` veya `sut_barcode` eşleşmesiyle `İş Emri Etiketi` kayıtları dahil) senkronlanır.
5. **Stok ve Etiket Sorgula (`StockLookupView.vue` → `pda_stock_lookup`):** `_require_pda_screen_access("lookup")` ile korunur; kutu/parti (`KTA Stock Label` / `Batch`), 7 haneli ana lot, raf (`Bin`, `resolve_warehouse_barcode` üzerinden) veya malzeme (`Item` / `Item Barcode`) barkodları için anlık bakiye özetini döner (`pda_scan_box` ve `pda_stock_lookup` ekran izinlerini denetler, `base_lot` alanını döner ve `sut_barcode` alanında gerçek 11 haneli koli `Batch` kaydını, `batch` alanında ise 7 haneli ana lotu taşıyan `İş Emri Etiketi` kayıtlarını otomatik olarak canlı 11 haneli koli `Batch` kaydına çözümler; klasik `Depo Giriş Etiketi` kayıtlarında `batch` alanı korunur).
   - **Sadeleştirilmiş Tekil Koli Kartı (`!is_base_lot`):** `StockLookupView.vue` üzerinde tekil koli/parti kartı (`!is_base_lot`) açıldığında yalnızca ürün/parti özeti, varsa `Son Kullanma` (`expiry_date`) ve `Bulunduğu Depolar` listesi gösterilir (`Etiket No`, `SUT Barkodu` ve `Etiket Tipi` alanları gösterilmez).
   - **Standart Depo & Doğal Alfanümerik Sıralama:** Tüm `Stok ve Etiket Sorgula` modlarında (`batch` tekil koli, `is_base_lot = True` ana lot depo özeti + `child_boxes`, `item` depo bakiyeleri + `batches`, `warehouse` raf içeriği) standart depo sıralaması uygulanır: önce `110 HAMMADDE` depoları, ardından `150 ÜRETİM` (`1501, 1502, ...`), `170 BİTMİŞ ÜRÜN`, `175` ve `190` grupları; her grup içinde doğal alfanümerik küçükten büyüğe (`W1A-02-01 < W1A-10-01`, `1501 < 1502 < 1510`), raftaki ürünlerde ise `item_code` değerine göre doğal artan sıralama uygulanır.
   - **7 Haneli Ana Lot Genişletmesi (`is_base_lot = True`):** 7 haneli bir ana lot barkodu aratıldığında (ana lot kaydı pasif veya `0` stoklu olsa bile) yalnızca aktif (`> 0`) bakiyeli `7+4` alt koliler toplanır; yanıt `is_base_lot = True`, depo bazlı özet ve koli sayısı (`balances[].box_count`) ile tıklanabilir `child_boxes` (`Alt Koliler`) listesini içerir (`StockLookupView.vue` üzerinde satıra dokunulduğunda `onScanLookup(child.batch_no)` ile sadeleştirilmiş tekil koli kartına geçilir).
   - **Sıfır Bakiye Reddi (`ValidationError`):** Aktif stok bakiyesi bulunmayan (`0` bakiyeli) tekil parti veya ana lot aramalarında boş `0` kartı döndürülmez; `Bu parti için aktif stok bakiyesi bulunmamaktadır: {0}` mesajıyla `frappe.ValidationError` fırlatılır.
   - **Operasyon Ekranları Ayrımı (`pda_scan_box`):** `Depo Raf Transferi`, `Koli Bölme` ve `Koli Birleştirme` ekranlarının kullandığı `pda_scan_box` ucu `1 Kutu = 1 Parti` kuralıyla somut koli barkodu istemeye devam eder (ana lot genişletmesi yalnızca salt-okunur `pda_stock_lookup` ucunda geçerlidir).
- **SAP Önekli Raf Barkodu Çözümleme (`resolve_warehouse_barcode` — `pda_material_transfer`, `pda_package_merge`, `pda_stock_lookup`):**
  - *Birebir Eşleşme Önceliği:* Önce `Warehouse.name` ve `warehouse_name` üzerinden tam eşleşme aranır; böylece adı zaten önekli olan mamul rafları (örn. `170-W1F-12-01`) doğrudan kendi adıyla korunur.
  - *NestedSet (`lft`/`rgt`) Üst Depo Doğrulaması:* Doğrudan eşleşme yoksa `<depo_kodu>-<raf_kodu>` biçimindeki eski SAP künye barkodları (örn. `110-W1A-01-01` → `W1A-01-01`, `110-W1F-01-01` → `W1F-01-01`) ayrıştırılır ve `Warehouse` NestedSet (`lft`/`rgt`) ağacında ilgili `<depo_kodu>` önekli üst depo altında yer aldığı doğrulanarak çözümlenir.
  - *Yanlış Önek & Devredilip Pasife Alınmış Raf Koruması:* Yanlış depo öneki taşıyan künyeler (örn. `170-W1F-01-01`) üst depo doğrulamasından geçemeyerek reddedilir. `110` altında yer alıp `170`'e devredilerek pasife alınmış rafların eski künyesi (`110-W1F-12-01`) okutulduğunda ise `170-W1F-12-01` rafına kayma olmadan net `"Depo pasif durumda"` uyarısı üretilir.

### Whitelisted PDA API Uçları (`erpnextkta/kta_stock/services/pda_service.py`)

| Metot | Parametreler | Açıklama |
|---|---|---|
| `get_pda_boot_data` | *(Yok)* | Yetkili cihaz/kullanıcı doğrulaması sonrası kilit durumu, operatör listesi, yetkili `menu_categories` ağacı ve `open_picking_count` döner (`allow_guest=True`). |
| `verify_pda_pin` | `employee`, `pin` | 5 deneme / 300s korumalı 4 haneli PIN doğrular, `login_as` ile oturumu geçirip taze `csrf_token`, `menu_categories`, `open_picking_count` ve `_build_pda_translations_payload(emp.user_id)` (`lang`, `messages`) döner (`POST`, `allow_guest=True`). |
| `pda_handover_logout` | *(Yok)* | Operatör oturumunu kapatır, `kta_pda_device` çerezini korur, yeni `csrf_token` ve `_build_pda_translations_payload("Guest")` (`lang`, `messages`) döner (`POST`, `allow_guest=True`). |
| `pda_get_settings_data` | *(Yok)* | Operatör `Employee`/PIN durumunu (`has_employee`, `has_pin`), RBAC filtreli `manageable_operators` listesini, `ZebraPrinterManager._user_can_print` filtreli `authorized_printers` listesini, `KTA User Zebra Printers` tercihlerini ve `user_language` değerini döner (`GET`). |
| `pda_update_own_pin` | `new_pin`, `confirm_pin`, `mode="initial"`, `current_pin=None`, `account_password=None` | İlk PIN kurulumu, mevcut PIN ile değişim (`_verify_pin_with_rate_limit`) veya hesap şifresiyle sıfırlama (`_verify_account_password_with_rate_limit`, `pda_pwd_fail:{user}`) işlemlerini `Employee.save()` çağırmadan `set_encrypted_password` ile kaydeder (`POST`). |
| `pda_admin_reset_operator_pin` | `target_employee`, `new_pin`, `confirm_pin` | Sıkı RBAC hiyerarşisi altında (kendi kendine sıfırlama yasak; `Stock Manager` yalnız yönetici olmayan saf PDA operatörlerini, `System Manager` kendisi dışındaki tüm aktif operatörleri sıfırlar) hedef PIN'i günceller ve `pda_pin_fail` + `pda_pwd_fail` kilitlerini temizler (`POST`). |
| `pda_save_printer_preferences` | `printer=None`, `fallback_printer=None` | Varsayılan ve yedek yazıcı ayrılığını (`printer != fallback_printer`) ve `_user_can_print` iznini doğrulayarak `KTA User Zebra Printers` kaydını günceller/oluşturur (`POST`). |
| `pda_test_printer_connection` | `printer_name` | Yazıcı varlığı ve `_user_can_print` kontrolünden sonra etiket/log oluşturmadan `ZebraPrinterManager().check_printer_status()` durumunu döner (`POST`). |
| `pda_update_user_language` | `language` | Desteklenen diller (`tr`, `en`, `de`) içinde `User.language` alanını kalıcı günceller, önbelleği temizler ve `_build_pda_translations_payload(clean_lang)` (`lang`, `messages`) döner (`POST`). |
| `pda_scan_box` | `barcode` | `_require_pda_screen_access(("split", "merge", "transfer", "lookup"))` sonrası `sut_barcode`, `Batch` veya etiket numarası üzerinden (`İş Emri Etiketi` kayıtlarında `sut_barcode` içindeki 11 haneli canlı koli `Batch` kaydına çözümleyerek) ürün, `base_lot`, standart parti bilgisi ve depo bakiyelerini döner. |
| `pda_package_split` | `item_code`, `source_warehouse`, `source_batch`, `split_qtys`, `reprint_source_label=1` | `_require_pda_screen_access("split")` sonrası `Package Split` keser ve kalan kaynak kutu varsa isteğe bağlı kaynak etiketi yeniden basar (`POST`). |
| `pda_package_merge` | `source_boxes`, `target_warehouse_barcode=None`, `allow_mixed_lots=0` | `_require_pda_screen_access("merge")` sonrası `resolve_warehouse_barcode` ile hedef rafı çözer ve `>= 2` aynı ürünlü tam kutuyu `create_package_merge_repack` ile tek partide birleştirir (`POST`). |
| `pda_material_transfer` | `item_code=None`, `batch_no=None`, `source_warehouse=None`, `target_warehouse_barcode=None`, `qty=None`, `boxes=None` | `_require_pda_screen_access("transfer")` sonrası `boxes` listesi (veya geriye dönük tekil parametreler) ile 1+ tam kutuyu atomik doğrular, `resolve_warehouse_barcode` ile hedef rafı çözer, tek `Material Transfer` belgesini submit eder (`transferred_count`, `total_qty`, `items`) ve tüm aktarılan kolilerin etiket depo alanlarını (`batch` veya `sut_barcode` eşleşmesiyle `İş Emri Etiketi` dahil) senkronlar (`POST`). |
| `pda_stock_lookup` | `barcode` | `_require_pda_screen_access("lookup")` sonrası kutu/parti (`İş Emri Etiketi` kayıtlarında `sut_barcode` içindeki canlı 11 haneli koli `Batch` çözümlemesi dahil; `StockLookupView.vue` tekil koli kartında `!is_base_lot` yalnız ürün/parti özeti, varsa `Son Kullanma` ve depolar gösterilir, `Etiket No` / `SUT Barkodu` / `Etiket Tipi` gösterilmez), 7 haneli ana lot (`is_base_lot=True`, aktif `> 0` bakiyeli `7+4` alt koliler için `child_boxes` ve `balances[].box_count` özeti), raf (`resolve_warehouse_barcode`) veya malzeme barkoduna göre `kind` (`batch`/`warehouse`/`item`) stok özeti döner; tüm modlarda standart depo sıralaması (`110 HAMMADDE` → `150 ÜRETİM` [`1501, 1502, ...`] → `170 BİTMİŞ ÜRÜN` → `175` → `190`, grup içi doğal alfanümerik `W1A-02-01 < W1A-10-01`, `1501 < 1502 < 1510`; raftaki ürünlerde `item_code` doğal artan) uygular ve aktif bakiyesi `0` olan parti/ana lot aramalarını `ValidationError` ile reddeder (`GET`). |

---

## 🧱 12. Teknik Mimari, Servis Katmanı ve Dosya Yapısı

Eski `erpnextkta/rest-api/` klasörü kaldırılarak tüm stok ve sayım servisleri modül içi `erpnextkta/kta_stock/services/` altında birleştirilmiştir:

- **Backend Servisleri (`erpnextkta/kta_stock/`, `overrides/` & PDA Portal):**
  - `erpnextkta/overrides/item.py`: `KTAItem` DocType sınıf geçersiz kılması (override); `autoname()` ve `after_delete()` ile dinamik ürün kodu üretimi, açıklama koruma ve `tabSeries` `FOR UPDATE` sayaç mutabakatı/geri çekme mantığı.
  - `erpnextkta/patches/v4_7/disable_legacy_item_naming_rules.py`: Eski statik `Document Naming Rule` kayıtlarını pasife alan migrasyon yaması.
  - `erpnextkta/overrides/stock_reconciliation.py`: `StockReconciliation` DocType sınıf geçersiz kılması (override); `remove_items_with_no_change` ile sıfır fark satır koruması, `on_cancel` ve `on_trash` kancalarıyla `_cleanup_associated_labels_and_batches` ve `delete_labels_with_print_logs` rollback otomasyonu.
  - `erpnextkta/kta_stock/setup.py`: `after_migrate` hook'u ile özel `Stock Entry Type` kayıtlarını, `Employee.custom_pda_pin` özel alanını (`setup_pda_custom_fields`) ve `setup_pda_roles_and_permissions()` (`KTA PDA Stock User`, `Custom DocPerm`, `KTA Printer Permission`) kurulumunu güvenceye alır.
  - `erpnextkta/kta_stock/pda_user_guard.py` & `erpnextkta/hooks.py`: `Employee.before_save`, `User.before_validate` ve `Employee.on_update` `doc_events` kancalarıyla saf `Website User` (`KTA PDA *`) hesaplarında otomatik `"Employee"` rolü eklenmesini engeller (`EmployeeMaster` ezilmeden).
  - `erpnextkta/patches/v4_4/add_employee_pda_pin_field.py` & `setup_pda_stock_role_and_backfill.py`: `Employee.custom_pda_pin` alanını ekleyen ve `KTA PDA Stock User` kurulumunu / aktif depo operatör backfill'ini çalıştıran veritabanı migration yamaları.
  - `erpnextkta/kta_stock/services/pda_service.py` & `erpnextkta/www/{pda.py, pda.html, pda_manifest.py, pda-manifest.webmanifest, pda_sw.py, pda-sw.js}`: Bağımsız `/pda` portalı, `/pda-manifest.webmanifest` (`erpnextkta/public/pda-hub/manifest.webmanifest` kaynağından `Content-Type: application/manifest+json` ve `no_cache = 1` ile servis edilen web manifest rotası), `/pda-sw.js` PWA Service Worker, `PDA_MODULE_REGISTRY`, `ALL_PDA_ROLES`, 30 günlük HMAC cihaz çerezi, PIN/şifre rate-limit / `login_as` oturum yönetimi, `set_encrypted_password` ile doğrudan PIN güncelleme, RBAC filtreli yönetici PIN sıfırlama (`_get_manageable_pda_operators`), `KTA User Zebra Printers` tercih/test servisleri, `_build_pda_translations_payload` canlı çeviri üreteci ve saha operasyon servisleri.
  - `erpnextkta/kta_stock/page/line_replenishment_picking/line_replenishment_picking.py` & `erpnextkta/kta_stock/line_replenishment_service.py`: Hat ikmal toplama (`_natural_shelf_sort_key`, `resolve_scanned_barcode` canlı raf/bakiye doğrulaması ve `İş Emri Etiketi` için `sut_barcode` 11 haneli koli `Batch` çözümlemesi, `_fifo_candidate_sort_key` `expiry_date → manufacturing_date → creation` FIFO sıralaması, `_SKIP_ALLOWED_ROLES` RBAC, `[FIFO SAPMASI]` / `[ATLANAN KALEMLER]` audit remarks ve all-skipped `Cancelled` kapanışı) ve `_require_replenishment_picking_access()` yetki doğrulaması. (`KTA Line Replenishment Item`: `is_skipped`, `skipped_by`, `is_fifo_override` alanları.)
  - `erpnextkta/kta_stock/services/relabeling_service.py`: `is_standard_kta_box_batch`, `extract_base_lot`, `generate_new_base_lot`, `allocate_next_box_batches`, `resolve_item_default_label_type`, `resolve_batch_label_metadata` (`KARMA LOT` dahil), `get_batch_ledger_balances`, `delete_labels_with_print_logs`, `upsert_box_label`, `sync_batch_label_to_ledger_balance`, `create_package_split_repack`, `create_package_merge_repack`.
  - `erpnextkta/kta_stock/services/stock_reconciliation_service.py`: `get_items_static`, `create_stock_reco_docs_for_warehouse_group`, `list_stock_reconciliations`, `get_stock_reconciliation_label_preview`, `submit_and_print_stock_reconciliation`, `relabel_submitted_stock_reconciliation`.
  - `erpnextkta/kta_stock/services/stock_reconciliation_dashboard_service.py`: `get_years`, `get_dashboard`, `get_item_details`.
  - `erpnextkta/kta_stock/services/stock_reconciliation_lock.py`: `validate_unique_draft_stock_reco_per_set_warehouse` ve `validate_stock_entry_warehouse_lock`.
  - `erpnextkta/kta_stock/label_manager.py` & `erpnextkta/overrides/KTAStockEntry.py`: v15 `serial_and_batch_bundle` kaynak depo çözümü, `enqueue_print_labels_by_names`, `Package Split` / `Package Merge` tek ürün validasyonu (`_validate_single_item_package_split`), iptal/silmede `_clear_batch_reference_links` (`LinkExistsError` koruması) ve `_sync_relabeling_on_cleanup` (tüketilen kaynak kutu etiketlerinin geri yüklenmesi + PR etiketlerinin defter bakiyesine geri senkronizasyonu; `erpnextkta/overrides/serial_batch_bundle_doc.py` `autoname()` genişletmesi dahil).
- **Frontend SPA (`erpnextkta/public/stock-reco-dashboard/`, `erpnextkta/public/pda-hub/` & Paylaşılan Hat İkmal Bileşenleri):**
  - `stock-reco-dashboard/`: `App.vue`, `types.ts`, `utils/analyticsHelpers.ts`, `components/BulkCreateRecoModal.vue`, `components/RecoDocumentsList.vue`, `components/RecoLabelingWorkspace.vue`, `components/RecoAnalyticsTab.vue`, `components/RecoItemDrawer.vue` (`erpnextkta/kta_stock/page/stock_reco_dashboard/`).
  - `pda-hub/`: `manifest.webmanifest`, `types.ts`, `pda-hub.bundle.js`, `pda-hub.bundle.css`, `PdaHubApp.vue` (iki satırlı `.pda-topbar` + `.pda-subbar`), `utils/{frappeShim.ts, pdaPreferences.ts}` (`runtimeLocaleState`, `setRuntimeTranslations`, `kta_pda_theme`, `kta_pda_sound`), `composables/useInactivityLock.ts`, `components/{PinLockScreen.vue, LauncherHome.vue, PdaMenuDrawer.vue, PdaPinSettingsCard.vue, PdaOverlays.vue}`, `views/{PickingModuleView.vue, PackageSplitView.vue, PackageMergeView.vue, MaterialTransferView.vue, StockLookupView.vue, PdaSettingsView.vue}`.
  - `line-replenishment-pda/`: `types.ts` (`compareShelfNames`), `composables/useLineReplenishmentPicking.ts` (`PickingModuleView.vue` ve `PdaApp.vue` ortak iş mantığı), `utils/audio.ts` (`kta_pda_sound` sessize alma koruması) ve `[data-theme="dark"]` ile tablet (`>= 768px`) uyumlu paylaşılan bileşenler (`components/{PickingItemCard.vue, FifoOverrideModal.vue, SkipItemModal.vue, TransferFooter.vue, OrderSelector.vue, BarcodeScannerBar.vue}`).
- **Otomatik Testler:**
  - `erpnextkta/tests/test_item_auto_naming.py`
  - `erpnextkta/kta_stock/tests/{test_pda_role_setup.py, test_pda_service.py, test_pda_portal.py, test_pda_settings.py}`
  - `erpnextkta/kta_stock/tests/{test_line_replenishment_picking_page.py, test_line_replenishment_service.py, test_line_replenishment_transfer.py, test_line_replenishment_doctypes.py}`
  - `erpnextkta/public/pda-hub/__tests__/{frappeShim.spec.ts, PdaHubApp.spec.ts, PinLockAndLauncher.spec.ts, WarehouseModules.spec.ts, PdaSettingsView.spec.ts, PickingModuleView.spec.ts}` (Vitest)
  - `erpnextkta/kta_stock/tests/test_relabeling_service.py`
  - `erpnextkta/kta_stock/tests/test_label_manager.py`
  - `erpnextkta/kta_stock/tests/test_stock_reconciliation_relabeling.py`
  - `erpnextkta/tests/test_stock_reconciliation_override.py`
  - `erpnextkta/tests/test_stock_entry_labeling.py`

</main>

