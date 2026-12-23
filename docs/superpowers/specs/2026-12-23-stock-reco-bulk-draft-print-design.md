# Sayım ve Etiket Merkezi — Çoklu Taslak Kaydet & Etiket Bas Tasarım Dokümanı

**Tarih:** 2026-12-23  
**Durum:** Uygulamaya Alındı  
**Hedef URL:** `/app/stock-reco-dashboard` (`Sayım Operasyonları & Etiketleme`) ve `/app/stock-reconciliation` (Liste Görünümü `Actions`)  
**Kapsam:** `erpnextkta/kta_stock/label_manager.py`, `erpnextkta/kta_stock/services/stock_reconciliation_service.py`, `erpnextkta/public/stock-reco-dashboard/`, `erpnextkta/public/js/stock_reconciliation_list.js`, `erpnextkta/hooks.py`, `erpnextkta/www/docs/`, `docs/`, `erpnextkta/translations/`

---

## 1. Amaç ve Gerekçe (Intent & Why)

Sayım operasyonlarında birden fazla Taslak (`docstatus = 0`) `Stock Reconciliation` belgesinin pozitif partili kalemleri için etiketlerin tek tek belge açarak basılması zaman kaybına ve fiziksel raf/sıra uyumsuzluklarına yol açmaktaydı.

Bu geliştirme ile operatörlerin `stock-reco-dashboard` üzerinden birden fazla Taslak sayım belgesini seçip:
- Belgeleri **onaylamadan** (`docstatus = 0` ve depo kilidi aktif kalarak) taslakta kaydetmesi,
- Standart dışı / `LEGACY` partileri standart `7+4` koli formatına çevirerek etiketlerin belgeyle birebir uyumlu olmasını sağlaması,
- Tüm pozitif partili kalemlerin Zebra etiketlerini **seçilen belge sırası → belge satır (`idx`) sırası** korunarak yazdırması
amaçlanmaktadır.

---

## 2. Değerlendirilen Yaklaşımlar ve Seçilen Yol

| Yaklaşım | Açıklama | Değerlendirme | Karar |
|---|---|---|---|
| **1. `stock-reco-dashboard` İçinde Çoklu Seçim** | Mevcut operasyon ekranındaki belge listesine checkbox, `Tüm Taslakları Seç` ve sabit aksiyon çubuğu eklemek. | Operatörlerin zaten çalıştığı ekranla uyumlu; her belgedeki pozitif kalem sayısını (`positive_item_count`) anında gösterir ve sonuç özetini aynı ekranda sunar. | **Seçildi** |
| **2. Standart `Stock Reconciliation` Liste Görünümü (`Actions` Menüsü)** | Frappe Desk liste görünümünden toplu aksiyon tetiklemek. | Operatörleri Sayım ve Etiket Merkezi akışından çıkarır; önizleme, kalem sayısı ve taslak doğrulama görünürlüğünü azaltır. | Reddedildi (Birincil) |
| **3. Her İki Yöntem Birlikte** | Hem dashboard hem standart liste görünümünde paralel aksiyon sunmak. | İlk aşamada ertelendikten sonra, aynı `bulk_print_draft_stock_reconciliations` ucunu paylaşacak şekilde standart `Stock Reconciliation` liste görünümüne ikincil giriş noktası olarak eklendi. | **Eklendi (Ek Giriş)** |

---

## 3. Teknik Sözleşme ve Mimari Özeti

### 3.1 Backend Sıra Koruması ve Tek Sıralı Kuyruk (`erpnextkta/kta_stock/label_manager.py`)
- `_print_pr_labels_by_names()` içindeki `frappe.get_all("KTA Stock Label", ..., order_by="creation asc")` sıralaması kaldırılır.
- Çekilen `KTA Stock Label` kayıtları `name` üzerinden sözlüğe alınır ve çağıranın ilettiği `label_names` listesinin tekilleştirilmiş sırası (`dict.fromkeys`) korunarak yeniden dizilir.
- Toplu taslak baskıda birden fazla `"short"` RQ işinin iki paralel worker (`short,default` ve `long,default,short`) tarafından eşzamanlı tüketilip Zebra port `9100` üzerinde belgeleri birbirine karıştırmasını önlemek için `enqueue_ordered_print_batches()` → `_print_ordered_label_batches()` eklenmiştir:
  - `<= 50` etiket için `"short"` kuyruğu (`timeout=240`).
  - `> 50` etiket için `"long"` kuyruğu (`timeout = min(1800, max(240, total_labels * 6))`).
  - Her belgenin kendi `source_doctype` / `source_name` üst verisi korunur ve tüm etiketler tek sıralı `send_batch()` akışında (10'ar etiketlik paketlerle) yazıcıya gönderilir.
- Böylece Zebra yazıcı çıktısı `creation` zamanına veya worker yarışına göre değil, doğrudan **seçilen belge sırası → belge satır (`idx`) sırasına** göre üretilir.

### 3.2 Toplu Taslak Yazdırma API Sözleşmesi (`erpnextkta/kta_stock/services/stock_reconciliation_service.py`)
- **Uç Nokta:** `bulk_print_draft_stock_reconciliations(stock_reconciliations: list[str] | str) -> dict`
- **HTTP & Yetki:** `POST`, `frappe.has_permission("Stock Reconciliation", "write", throw=True)`.
- **Girdi Doğrulama:** `_parse_stock_reconciliation_names()` JSON string veya liste girdisini normalize eder, boş/geçersiz girdileri `ValidationError` ile reddeder ve çağıran sırasını tekilleştirerek korur.
- **Yazıcı Ön Kontrolü:** Herhangi bir belge mutasyonu yapılmadan önce `ZebraPrinterManager.get_printer_for_user(user=frappe.session.user)` ile aktif Zebra yazıcı kontrol edilir.
- **Belge Bazlı İş Akışı & Hata İzolasyonu:**
  - Her belge ayrı `try/except` bloğunda işlenir; bir belgedeki hata diğer belgeleri durdurmaz ve `frappe.log_error` ile kayıt altına alınır.
  - `get_stock_reconciliation_label_preview()` çıktısından yalnızca `qty > 0` ve `has_batch_no = 1` satırlar `_build_bulk_draft_selected_items()` ile hazırlanır; standart dışı / `LEGACY` partiler `convert_legacy = 1` işaretlenir.
  - Seçili kalemi olan Taslak belgeler `submit_and_print_stock_reconciliation(..., print_labels=0, submit_doc=0)` ile taslakta kaydedilip (`docstatus = 0` korunur) etiket listeleri belge ve satır sırasıyla toplanır.
  - Tüm belgeler işlendikten sonra toplanan etiket grupları `enqueue_ordered_print_batches()` ile tek bir sıralı arka plan işine (`<= 50`: `"short"` / `timeout=240`, `> 50`: `"long"` / `min(1800, max(240, total_labels * 6))`) aktarılır.
- **Dönüş Sözleşmesi (`StockRecoBulkDraftPrintResult`):**
  - `processed_docs`: `[{ name, label_count, queued_print_count, skipped_non_batch_count }]`
  - `skipped_docs`: `[{ name, reason, skipped_non_batch_count }]`
  - `failed_docs`: `[{ name, error }]`
  - `total_docs`, `total_labels`, `total_queued`, `skipped_non_batch_count`

### 3.3 Frontend Sözleşmesi (`erpnextkta/public/stock-reco-dashboard/`)
- **`types.ts`:** `StockRecoBulkDraftPrintDocResult`, `StockRecoBulkDraftPrintSkippedDoc`, `StockRecoBulkDraftPrintFailedDoc` ve `StockRecoBulkDraftPrintResult` tipleri eklenir.
- **`components/RecoDocumentsList.vue`:**
  - Yeni prop'lar: `bulkSelectedNames: string[]`, `bulkPrinting: boolean`.
  - Yeni emit'ler: `toggle-bulk-select`, `toggle-bulk-select-all`, `clear-bulk-selection`, `bulk-print-drafts`.
  - Checkbox yalnızca `docstatus === 0` (Taslak) satırlarda gösterilir.
  - Liste üstünde `Tüm Taslakları Seç ({0})` kontrolü kısmi seçimde `indeterminate` durumuyla çalışır.
  - Seçim olduğunda altta yapışkan (`position: sticky; bottom: 0`) aksiyon çubuğunda seçili taslak/kalem özeti, `Temizle` ve `Seçili {0} Taslağı Kaydet & Bas` butonları yer alır (`bulkPrinting` sırasında devre dışı kalır ve `İşleniyor...` yazar).
- **`App.vue`:**
  - Görünür liste filtresi yenilendiğinde `bulkSelectedDocNames` yalnızca görünür Taslak belgelerle sınırlandırılır.
  - Gönderim sırası `docs.value` görünür sırasına göre oluşturulur.
  - İşlem öncesinde `frappe.confirm` onay penceresinde ilk 5 belgeyi `depo (belge)` biçiminde `→` ile (fazlası varsa `... (+N)`) listeleyen baskı sırası önizlemesi (`"Baskı sırası: {0}"`) gösterilir; tamamlandığında işlenen, atlanan (`skipped_docs`), partisiz atlanan kalem (`skipped_non_batch_count`) ve hatalı (`failed_docs`) detaylarını içeren sonuç banner'ı ve uyarı mesajı (`frappe.show_alert`) gösterilir.

### 3.4 Standart Liste Görünümü Giriş Noktası (`erpnextkta/public/js/stock_reconciliation_list.js`)
- `erpnextkta/hooks.py` içinde `doctype_list_js["Stock Reconciliation"]` olarak kayıtlıdır; `add_fields` ile `set_warehouse` alanı liste verisine eklenir.
- `Stock Reconciliation` liste görünümüne **Actions → Taslak Etiketlerini Toplu Bas** aksiyonunu ekler ve mevcut `bulk_print_draft_stock_reconciliations` uç noktasını birebir yeniden kullanır.
- Seçili belgeler görünür liste sırasına (`listview.data`) göre sıralanır ve onay penceresinde ilk 5 belgeyi `depo (belge)` biçiminde `→` ile gösteren baskı sırası önizlemesi (`"Baskı sırası: {0}"`, devamı `... (+N)`) yer alır; taslak olmayan (`docstatus != 0`) seçimler uyarı notuyla otomatik dışlanır ve hiç taslak seçilmemişse işlem başlatılmaz.
- Onay sonrası taslak belgeler `docstatus = 0` korunarak kaydedilip `LEGACY` partiler `7+4` koliye çevrilir; etiketler tek sıralı arka plan işinde gönderilir ve sonuçlar `frappe.show_alert` bildirimi ile gerektiğinde `Toplu Taslak Baskı Özeti` penceresi (`skipped_non_batch_count`, `skipped_docs`, `failed_docs`) üzerinden sunulur.

---

## 4. Uç Durumlar (Edge Cases)

- **Partisiz Kalemler (`has_batch_no = 0`):** Yazdırılmaz, sessizce atlanır ve hem belge bazında hem toplam `skipped_non_batch_count` alanında raporlanır.
- **Pozitif Partili Kalemi Olmayan Taslak Belgeler:** Hata sayılmaz; `skipped_docs` listesine `"Basılacak partili pozitif kalem bulunamadı."` gerekçesiyle eklenir.
- **Onaylı / Eksik Belgeler ve Beklenmeyen Hatalar:** `docstatus != 0`, bulunamayan belgeler veya çalışma zamanı istisnaları `failed_docs` listesine alınır ve kalan belgelerin işlenmesine devam edilir.
- **Depo Kilidi (`docstatus = 0`):** Belgeler onaylanmadan taslakta kaldığı için ilgili depoların sayım kilidi aktif kalmaya devam eder.
- **Sıra Bütünlüğü:** Birden fazla belge ve çok satırlı içerik basıldığında `KTA Stock Label.creation` zamanından bağımsız olarak belge + satır (`idx`) sırası korunur.
