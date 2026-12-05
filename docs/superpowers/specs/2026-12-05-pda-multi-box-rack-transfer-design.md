# PDA Çoklu Koli Depo Raf Transferi Tasarımı

**Tarih:** 2026-12-05
**Durum:** Implemented
**Boyut:** Küçük-Orta Değişiklik
**Kapsam:** `erpnextkta/kta_stock/services/pda_service.py`, `erpnextkta/kta_stock/setup.py`, `erpnextkta/public/pda-hub/views/MaterialTransferView.vue`, `erpnextkta/public/pda-hub/types.ts`, `erpnextkta/kta_stock/tests/test_pda_service.py`, `erpnextkta/kta_stock/tests/test_pda_role_setup.py`, `erpnextkta/public/pda-hub/__tests__/WarehouseModules.spec.ts`, `erpnextkta/www/docs/stok-lojistik.html`, `docs/kta_stok_lojistik_kilavuzu.md`, `erpnextkta/translations/{tr,en,de}.csv`

---

## 1. Amaç ve İş İhtiyacı

Depo sahasında aynı hedef rafa kaldırılacak birden fazla kolinin (farklı ürün kodlarına, farklı partilere veya farklı kaynak raflara ait olsalar dahi) el terminali üzerinden tek seferde okutulup tek bir `Stock Entry (Material Transfer)` belgesiyle hedef rafa aktarılması gerekmektedir.

Önceki tekil akışta her koli için ayrı ayrı `koli okut → hedef raf okut → tamamla` döngüsü uygulanıyor ve her koli için ayrı bir `Stock Entry` oluşturuluyordu. Yeni tasarım; mevcut **`1 Kutu = 1 Parti`** tam kutu kuralını, SAP önekli raf barkodu çözümlemesini (`resolve_warehouse_barcode`), Taslak Sayım Kilidini ve GKK kalite onay kontrollerini bozmadan çoklu koli sepeti akışına geçiş sağlar.

---

## 2. Değerlendirilen Yaklaşımlar

| Yaklaşım | Özet | Artıları | Eksileri | Karar |
|---|---|---|---|---|
| **1. Çoklu Koli Sepeti + Ayrı Hedef Raf Kartı (Seçildi)** | Operatör üstteki `BarcodeScannerBar` üzerinden kolileri art arda üstteki `Transfer Sepeti` kartına okutur (odak her tarama sonrası burada kalır), yanlış okutulan koliyi `✕` ile çıkarabilir; ardından bunun altında ayrı bir kartta yer alan `Adım 2: Hedef Raf Barkodu` (`#transfer-target-input`) alanına hedef rafı okutup tüm sepeti tek bir `Stock Entry` ile aktarır. | Tek atomik `Stock Entry`; koli ve raf okutma adımları net ayrılır; hatalı tarama `✕` ile kolayca geri alınır; hata durumunda sepet korunur. | Çoklu okutma sonrası ek bir hedef raf okutma adımı gerektirir (ancak raf başına tek seferdir). | **Seçildi** |
| **2. Hedef Raf Kilitleme** | Operatör önce hedef rafı kilitleyip her koli okutmada anlık transfer tetikler. | İlk kurulum sonrası koli başına tek okutma. | Kilitli rafı değiştirmeyi unutma riski yüksektir; her koli için ayrı `Stock Entry` kirliliği üretir. | Elendi |
| **3. Tek Alandan Koli + Raf Otomatik Algılama** | Tek input alanında okutulan barkodun koli mi raf mı olduğuna sunucu karar verir. | Tek input alanı. | Koli ve raf okutma alanlarının görsel/operasyonel olarak ayrı tutulması tercihiyle çelişir; yanlışlıkla raf barkodu okutulduğunda erken tetikleme riski taşır. | Elendi |

---

## 3. Sözleşme ve Mimari Özeti

### 3.1 Backend API (`erpnextkta/kta_stock/services/pda_service.py`)
- **`pda_material_transfer` Doğrudan Evrimi:**
  - İmzası geriye dönük uyumlu olacak şekilde genişletilmiştir:
    ```python
    @frappe.whitelist(methods=["POST"])
    def pda_material_transfer(
        item_code: str | None = None,
        batch_no: str | None = None,
        source_warehouse: str | None = None,
        target_warehouse_barcode: str | None = None,
        qty: float | None = None,
        boxes: list[dict] | str | None = None,
    ) -> dict
    ```
  - `_require_pda_screen_access("transfer")` ile korunur.
  - **`_parse_transfer_boxes`:** `boxes` (`list[dict]` veya JSON string) verildiğinde `>= 1` geçerli koli (`item_code`, `batch_no`, `source_warehouse` / `warehouse`, opsiyonel `qty`) ayrıştırır; `boxes is None` ise tekil (`item_code`, `batch_no`, `source_warehouse`, `qty`) parametreleri tek elemanlı listeye sararak geriye dönük uyumluluk sağlar. Aynı `(batch_no, source_warehouse)` çiftinin mükerrer gönderimini reddeder.
  - **`_get_valid_source_warehouse_meta` & `_validate_and_resolve_transfer_rows`:** Tüm satırlar `Stock Entry` oluşturulmadan önce atomik olarak doğrulanır:
    - Aktif ve yaprak (`is_group = 0`, `disabled = 0`) kaynak depo kontrolü.
    - Tüm kolilerin aynı `company` altında olması zorunluluğu.
    - `resolve_warehouse_barcode(target_warehouse_barcode, company=company)` ile hedef raf çözümlemesi (birebir eşleşme + NestedSet üst depo doğrulamalı SAP önekli raf barkodu).
    - Hedef deponun herhangi bir kaynak depo ile aynı olmaması kontrolü.
    - `get_batch_ledger_balances` üzerinden canlı bakiye ve `1 Kutu = 1 Parti` tam kutu miktarı (`abs(transfer_qty - available_qty) <= _EPSILON`) doğrulaması.
  - **Tek `Stock Entry (Material Transfer)` Üretimi:**
    - Her koli için `_resolve_transfer_rate` (`get_incoming_rate` + `Bin.valuation_rate` yedeği) hesaplanarak `items` satırı (`s_warehouse`, `t_warehouse`, `qty`, `batch_no`, `use_serial_batch_fields=1`) oluşturulur.
    - Karma kaynaklı kolilerde üst `from_warehouse` boş bırakılır (`header_from_wh = distinct_sources[0] if len(distinct_sources) == 1 else None`), satır bazlı `s_warehouse` üzerinden aktarım yapılır.
    - Tekil transferlerde `"PDA Depo Transferi: {0} ({1} -> {2})"`, çoklu transferlerde `"PDA Toplu Depo Transferi ({0} Koli -> {1}): {2}"` açıklaması yazılır.
  - **Etiket ve Defter Senkronizasyonu (`_sync_transferred_box_labels`):** Submit sonrası aktarılan her koli için `sync_batch_label_to_ledger_balance(item_code, batch_no)` çağrılır ve ilgili `KTA Stock Label` kayıtlarının `source_warehouse` / `target_warehouse` alanları güncellenir.
  - **Yanıt Sözleşmesi:** `ok`, `stock_entry`, `target_warehouse`, `transferred_count`, `total_qty`, `items` (`item_code`, `batch_no`, `source_warehouse`, `target_warehouse`, `qty`), `owner` alanlarına ek olarak geriye dönük uyumlu `item_code`, `batch_no`, `qty`, `source_warehouse` alanları döndürülür.
  - **`PDA_MODULE_REGISTRY`:** `transfer` modülü alt başlığı `"Tek veya birden fazla koliyi okutup tek hedef rafa taşı"` olarak güncellenmiştir.

### 3.2 Frontend Sepet Akışı (`MaterialTransferView.vue` & `types.ts`)
- **Tip Sözleşmesi (`erpnextkta/public/pda-hub/types.ts`):** `MaterialTransferBoxInput`, `MaterialTransferItemResult` ve `MaterialTransferResponse` arayüzleri tanımlanmıştır.
- **Adım 1 — Sürekli Odaklı Koli Okutma (`BarcodeScannerBar`) & Toplanan Koliler (`Transfer Sepeti` Kartı):**
  - Üstteki `BarcodeScannerBar` (`#pda-barcode-input`) her koli okutulduğunda `pda_scan_box` çağrısı yapar ve `finally` bloğunda `scannerBarRef.value?.focusInput?.(true)` ile odağı korur; böylece el terminali operatörü seri şekilde koli okutabilir.
  - Toplanan koliler üstte ayrı bir kart bölümü olarak yer alan `Transfer Sepeti` kartı (`data-testid="transfer-box-card"`) içinde listelenir; seçilen koli sayısı, `1 Kutu = 1 Parti` rozeti (`one-box-one-batch-badge`) ve `.transfer-list` satırları bu kartta görünür.
  - Aynı koli/depo çifti tekrar okutulursa (`!availableBalance`) `"Bu koli zaten transfer listesine eklendi."` hatası ve hata sesi (`playBeep(false)`) üretilir.
  - Birden fazla depoda bakiyesi bulunan partilerde henüz sepete eklenmemiş ilk bakiye deposu otomatik seçilir; satır içinde `transfer-source-select-{idx}` ile kaynak depo değiştirilebilir ve aynı `(batch_no, warehouse)` seçimi oluşursa `hasDuplicatePair` uyarısı ile gönderim kilitlenir.
  - Her satırda `✕` (`transfer-remove-btn-{idx}`) butonu ile hatalı eklenen koli sepetten tek tek silinebilir; sepetteki son koli silindiğinde hedef raf alanı (`#transfer-target-input`) otomatik olarak sıfırlanır.
- **Adım 2 — Altta Ayrı Hedef Raf & Aksiyon Kartı (`data-testid="transfer-target-card"`):**
  - Toplanan koliler (`Transfer Sepeti`, `data-testid="transfer-box-card"`) kartının altında ikinci ayrı bir kart (`data-testid="transfer-target-card"`) olarak yer alır.
  - Bu alt kart içinde yalnızca `Adım 2: Hedef Raf Barkodu` (`#transfer-target-input`) giriş alanı ve tam genişlikli `Transferi Tamamla` / `{0} Koliyi Transfer Et` aksiyon butonu bulunur.
- **Hata ve Başarı Durumu Yönetimi:**
  - Sunucu hatasında (`catch`) sepet (`scannedBoxes`) ve hedef raf barkodu silinmez; `keepTargetFocus = true` ayarlanarak odak `#transfer-target-input` alanına verilir (`BarcodeScannerBar` `auto-focus-on-enable` prop'u bunu ezmez).
  - Başarılı transferde `lastTransfer` özet banner'ı (`stock_entry`, `target_warehouse`, `transferred_count` Koli) gösterilir, sepet ve hedef raf alanı sıfırlanır ve odak yeniden barkod okutma çubuğuna döner.

### 3.3 RBAC & Kurulum (`erpnextkta/kta_stock/setup.py`)
- `PDA_STOCK_USER_DOCPERMS` içinde `KTA PDA Stock User` rolünün `Item` yetkisi `("read",)` yerine `("read", "select")` olarak genişletilmiştir.
- Bu ekleme, `Stock Entry` submit akışında çalışan `get_incoming_rate` ve bağlantı alanı doğrulamalarının saf `Website User` PDA oturumlarında yetki hatasına takılmadan çalışmasını sağlar.

---

## 4. Doğrulama Kriterleri

- **Backend Testleri:**
  - `erpnextkta/kta_stock/tests/test_pda_service.py`:
    - `test_pda_material_transfer_moves_full_box_syncs_label_and_records_session_owner` (geriye dönük tekil çağrı)
    - `test_pda_material_transfer_rejects_partial_qty_same_wh_and_draft_reco_lock` (kısmi miktar, aynı depo ve taslak sayım kilidi)
    - `test_pda_material_transfer_batch_moves_multiple_items_and_sources_in_single_stock_entry` (farklı ürün ve farklı kaynak raflardan 3 kolinin tek `Stock Entry` ile aktarımı, boş `from_warehouse`, tüm `KTA Stock Label` senkronizasyonu)
    - `test_pda_material_transfer_batch_rejects_atomically_on_duplicate_same_wh_partial_or_locked_target` (mükerrer `(batch_no, source_warehouse)`, boş `boxes`, hedefle aynı depo, kısmi miktar ve taslak sayım kilidi durumlarında atomik ret)
  - `erpnextkta/kta_stock/tests/test_pda_role_setup.py`:
    - `test_setup_creates_pda_stock_role_docperms_and_home_page` (`KTA PDA Stock User` `Custom DocPerm` matrisi ve `Item` `read` / `select` doğrulaması)
- **Frontend Testleri (Vitest):**
  - `erpnextkta/public/pda-hub/__tests__/WarehouseModules.spec.ts` (`MaterialTransferView` test grubu):
    - Farklı ürün ve kaynak raflardan çoklu koli okutma, tarayıcı odağının korunması, `boxes` payload'ı ile tek `pda_material_transfer` çağrısı, başarı banner'ı ve sıfırlama.
    - Mükerrer okutma reddi, `✕` ile satır silme, çoklu depoda otomatik farklı depo seçimi ve aynı `(batch_no, warehouse)` seçiminde gönderim kilidi.
    - Hata durumunda `scannedBoxes` listesinin korunması, hata sesi ve odağın `#transfer-target-input` üzerinde kalması.
- **Build & Lint:**
  - `bench build --app erpnextkta --production`
  - `ruff check` ve `ruff format --check`
