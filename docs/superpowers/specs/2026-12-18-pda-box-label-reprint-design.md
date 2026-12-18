# KTA PDA Koli Etiketi Basımı (Tekli ve Toplu Etiket Yenileme) Tasarım Dokümanı

**Tarih:** 2026-12-18  
**Durum:** Tasarım Onaylandı — Uygulamaya Hazır  
**Hedef URL:** `/pda` (`Stock › Koli Etiketi Basımı`)  
**Kapsam:** `erpnextkta/kta_stock/services/pda_service.py`, `erpnextkta/public/pda-hub/`, `erpnextkta/kta_stock/tests/test_pda_service.py`, `erpnextkta/www/docs/`, `docs/`, `erpnextkta/translations/`

---

## 1. Amaç ve Gerekçe (Intent & Why)

Depoda mevcut bir lokasyonda fiziksel olarak bulunan, ancak üzerindeki etiketi kaybolmuş, yırtılmış veya okunamaz hale gelmiş kolilerin/ürünlerin sistemdeki güncel stok ve parti bilgileriyle yeniden etiketlenmesi gerekmektedir.

Mevcut PDA uygulamasında etiket basımı yalnızca **Koli Bölme** (`pda_package_split`) ve **Koli Birleştirme** (`pda_package_merge`) işlemlerinin yan ürünü olarak gerçekleşmektedir. **Stok ve Etiket Sorgula** ekranı ise tamamen salt-okunur olup raf taramasında parti/koli kırılımı sunmamakta ve yeniden yazdırma tetiklememektedir.

Bu özellik; stok hareketi (`Stock Entry`) veya yeni parti üretmeden, yalnızca sistemde aktif bakiyesi bulunan kolilerin mevcut etiketini tekli veya checkbox seçimiyle toplu olarak operatörün Zebra yazıcısından yeniden basmasını sağlar.

---

## 2. Hedefler, Kapsam Dışı ve Anti-Hedefler

### Hedefler
- **Ayrı PDA Menü Modülü:** `Stock` menüsü altında `Koli Etiketi Basımı` (`key: "reprint"`, `accent-teal`, `🖨️`) ekranını eklemek.
- **Lokasyon / Ürün / Parti / Ana Lot Üzerinden Listeleme:**
  - Raf / lokasyon barkodu (SAP önekli `110-W1A-01-01` dahil) okutulduğunda o raftaki tüm aktif partili kolileri listelemek.
  - Ürün kodu / ürün barkodu, 7 haneli ana lot veya tekil koli/etiket barkodu ile de doğrudan listeleme yapabilmek.
- **Tekli ve Checkbox ile Toplu Basım:**
  - Çok koli bulunan raflarda ürün/parti/depo filtresi ile hızlı daraltma.
  - Satır bazında doğrudan **Bas** butonu (tekli basım) ve checkbox seçimi + **Tümünü Seç / Seçimi Temizle** ile **Seçili N Koliyi Yazdır** (toplu basım).
  - Her basım öncesi kısa **Basım Onay Modalı** (`<Teleport to="body">`) göstermek.
- **Canlı Bakiye & Depo Senkronizasyonu:**
  - Mevcut `KTA Stock Label` kaydı varsa miktar (`qty`) ve hedef depo (`target_warehouse`) güncel defter bakiyesi ve seçilen lokasyonla senkronize edilir; orijinal `reference_doctype`, `reference_name` ve `quality_ref` korunur.
  - Partiye ait `KTA Stock Label` kaydı hiç yoksa `upsert_box_label(..., fallback_ref="ATLA 5/1")` ile otomatik oluşturulup basılır.
- **Yazıcı Kontrolü:** Operatörün tanımlı aktif Zebra yazıcısı yoksa veri yazmadan uyarmak ve PDA Ayarlar ekranına kısayol sunmak.

### Kapsam Dışı (Non-Goals)
- Yeni stok hareketi (`Stock Entry`), stok düzeltmesi (`Stock Reconciliation`) veya yeni `Batch` numarası üretmek.
- Partisiz (`has_batch_no = 0`) ürünler için koli etiketi üretmek (rafta/üründe bilgi satırı olarak gösterilir ve koli etiketi basılamayacağı belirtilir).
- Stok sayım kilidini (`Stock Reconciliation` lock) etiket yenileme için bloklayıcı hale getirmek (stok hareketi yapılmadığı için kilide takılmaz).

### Anti-Hedefler
- Stok hareketi yokken yanlışlıkla `Stock Entry` veya çift etiket kaydı üretmek.
- Yazıcı tanımlı değilken `KTA Stock Label` üzerinde yan etki bırakıp sessizce başarısız olmak.

---

## 3. Değerlendirilen Yaklaşımlar ve Seçilen Yol

| Yaklaşım | Açıklama | Değerlendirme | Karar |
|---|---|---|---|
| **1. Ayrı Menü Modülü (`Koli Etiketi Basımı`)** | `Stock` menüsüne 6. kart ve çekmece öğesi olarak ayrı, odaklı ekran eklenmesi. | Operatör doğrudan amacına göre modüle girer; checkbox toplu seçim, filtre ve basım akışı salt-okunur sorgulama ekranını karmaşıklaştırmaz. | **Seçildi** |
| **2. Sadece `Stok ve Etiket Sorgula` İçine Gömme** | Mevcut sorgu ekranına basım butonları eklemek. | Menüde keşfedilebilirliği düşük; raf sorgusu şu an `Bin` toplamı döndürdüğü için sorgu UX'i ile toplu etiket basım UX'i çakışır. | Reddedildi |

---

## 4. Teknik Sözleşme ve Mimari Özeti

### Backend (`erpnextkta/kta_stock/services/pda_service.py`)
- `PDA_MODULE_REGISTRY[0]["items"]` içine `"reprint"` ekranı eklenir (`allowed_roles: PDA_STOCK_ROLES`).
- **`pda_list_printable_boxes(barcode: str)` (`GET`):**
  - `_require_pda_screen_access("reprint")` ile korunur.
  - Sırasıyla koli/etiket → raf/depo (`_lookup_warehouse_record`) → ürün/barkod → etiket ID → 7 haneli ana lot çözümler.
  - Pasif/grup depoları ve 0 bakiyeli partileri `ValidationError` ile reddeder.
  - `printer_configured`, `printer_name`, `boxes` (`item_code`, `item_name`, `stock_uom`, `batch_no`, `base_lot`, `is_standard_batch`, `warehouse`, `qty`, `expiry_date`, `label_name`, `label_type`, `quality_ref`, `print_count`, `last_printed_at`, `has_label_record`) ve `non_batch_items` döner.
- **`pda_reprint_box_labels(boxes: list[dict] | str)` (`POST`):**
  - `_require_pda_screen_access("reprint")` ile korunur.
  - En az 1 kutu kabul eder; yinelenen `batch_no` ve `(batch_no, warehouse)` çiftlerini reddeder (Zebra gönderimi `kta_system_utils` `ZebraPrinter.send_batch` içindeki `BATCH_CHUNK_SIZE = 10` ile parçalı yürütülür).
  - Herhangi bir DB güncellemesi yapmadan önce `ZebraPrinterManager.get_printer_for_user(user=user)` varlığını zorunlu kılar.
  - Tüm satırlar için aktif yaprak depo, `Batch.item` eşleşmesi ve canlı `get_batch_ledger_balances` pozitif stok kontrolü yapar.
  - Mevcut etiketleri günceller veya eksikse `upsert_box_label` ile oluşturur, ardından tüm `label_names` listesini tek seferde `enqueue_print_labels_by_names(label_names, user=user)` ile kuyruğa ekler.

### Frontend (`erpnextkta/public/pda-hub/`)
- `types.ts`: `PdaScreenKey` içine `"reprint"` ve ilgili arayüzler eklenir.
- `LauncherHome.vue`: `.module-card.accent-teal` stili eklenir.
- `views/LabelReprintView.vue` (`<= 500` satır): `BarcodeScannerBar` (manuel arama ve tarayıcı destekli), hızlı filtre, tekli **Bas** butonu, checkbox ile toplu seçim, onay modalı (`<Teleport to="body">`), yazıcı uyarı bandı ve partisiz ürün bilgilendirmesi.
- `PdaHubApp.vue`: `reprint` modülü ve `Koli Etiketi Basımı` başlığı bağlanır.
