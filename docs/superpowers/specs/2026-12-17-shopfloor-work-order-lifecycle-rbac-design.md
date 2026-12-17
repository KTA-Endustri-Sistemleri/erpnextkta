# Tasarım Dokümanı: Shopfloor Hub İş Emri Yaşam Döngüsü (İptal / Sil) ve Rol Bazlı Yetkilendirme

## 1. Amaç ve Kapsam
Shopfloor Hub (`İş Emirleri` görünümü) şu anda hem standart hem de Rework iş emirlerinin oluşturulmasını ve serbest bırakılmasını destekliyor; ancak:
1. Taslak (`docstatus=0`) iş emirleri için **Sil**, açılmış (`docstatus=1`) iş emirleri için **İptal Et** / **İptal Et ve Sil**, iptal edilmiş (`docstatus=2`) iş emirleri için **Sil** aksiyonları bulunmuyor.
2. Oluşturma, düzenleme ve serbest bırakma aksiyonları UI'da rol/izin kontrolü yapılmadan herkese gösteriliyor.

Bu çalışma ile **Standart** ve **Rework** (`Finished Good` + `In-Process (WIP)`) iş emirlerinin tamamı için yaşam döngüsü aksiyonları eklenecek ve tüm aksiyonlar ERPNext'in standart `Work Order` DocType izin matrisine (Role Permissions Manager) bağlanacaktır.

## 2. Hedefler, Kapsam Dışı ve Anti-Hedefler
- **Hedefler:**
  - `Work Order` DocType izinlerinin (`create`, `read`, `write`, `submit`, `cancel`, `delete`) hem backend hem frontend tarafında tek kaynak olarak uygulanması.
  - Taslak → **Sil**; Açılmış → **İptal Et** ve **İptal Et ve Sil**; İptal Edilmiş → **Sil** akışlarının standart ve Rework iş emirlerinde birebir çalışması.
  - Sol listede (`WorkOrderSidebar`, `work_orders` görünümü) **İptal** sekmesinin eklenmesi.
  - Aktif teyit varsa iptalin engellenmesi ve kullanıcıya tek tıkla o iş emrine filtrelenmiş **Teyitlere Git** yönlendirmesi sunulması.
  - ERP denetim izinin korunması: geçmiş teyit, stok fişi, çalışma kartı (taslak veya bitmiş dahil), yevmiye, işlem görmüş parti (`BATCH0001` dahil) veya bağlı Rework kaydı bulunan iş emirlerinin kalıcı silinmesinin engellenmesi.
- **Kapsam Dışı:**
  - `Operasyon Teyidi` (`WoStatsCard`), `Çalışma Kartları` ve `Raporlar` görünümlerine iptal/silme butonu eklenmez.
  - Aktif teyitler veya stok fişleri otomatik iptal edilmez (`ReversalService` yetki ve CORS akışı korunur).
  - `Stop / Unstop / Close / Amend` akışları kapsam dışıdır.
- **Anti-Hedefler:**
  - İş emri aksiyonları için kodda sabit rol listesi tutulmaz (yalnızca `Work Order` DocType izinleri kullanılır).
  - Ham SQL ile bağlantı kontrolü atlanmaz; geçmiş stok/teyit/çalışma kartı kayıtları silinmez.
  - `İptal Et ve Sil` yarıda hata verirse iş emri yarım iptal edilmiş bırakılmaz (atomik `savepoint`).

## 3. Seçilen Yaklaşım (Yaklaşım 1)
- **Yaklaşım 1 (Seçilen): Merkezi Backend Lifecycle & İzin Servisi.** İzinler ve engel nedenleri backend'de hesaplanıp UI'a aktarılır (`get_work_order_permissions` + `get_shopfloor_hub_context` içinde `permissions` ve `lifecycle`). Silme/iptal işlemleri atomik servislerden geçer.
- **Yaklaşım 2 (Elendi):** Sadece tarayıcı boot izinleriyle tıklama anında hata verme. Belge bazlı User Permissions'ı görmediği ve kullanıcıya tıklamadan önce aktif teyit / denetim izi bilgisini sunamadığı için elendi.

## 4. Backend Tasarımı (`erpnextkta/kta_shopfloor/services/work_order_service.py` & `api.py`)

### 4.1 İzin Kontrolleri
- `get_work_order_permissions()` (GET): Kullanıcının genel `Work Order` DocType izinlerini (`create`, `read`, `write`, `submit`, `cancel`, `delete`) döner.
- `get_shopfloor_hub_context(barcode)`: Seçili belgeye özel `permissions` (`read`, `write`, `submit`, `cancel`, `delete` — `wo.has_permission(...)`) ve `lifecycle` nesnesini ekler.
- `create_draft_work_order`: Başlangıçta açıkça `frappe.has_permission("Work Order", "create", throw=True)` kontrolü yapar (`create_rework_work_order` ile uyumlu).

### 4.2 Yaşam Döngüsü ve Engel Hesabı (`get_work_order_lifecycle_state(wo)`)
Backend aşağıdaki bağlantıları indexli sorgularla (`has_column` / `table_exists` korumalı) kontrol eder:
1. `KTA Production Confirmation`: aktif (`docstatus=1`) ve toplam (`docstatus in (0,1,2)`) kayıt sayısı.
2. `Stock Entry`: `work_order = wo.name` **veya** `custom_rework_work_order = wo.name` için onaylı (`docstatus=1`) ve toplam kayıt sayısı.
3. `Calisma Karti`: `custom_work_order = wo.name` veya WO'ya bağlı `is_karti` kayıtları için:
   - İptal engeli: `docstatus < 2` ve `durum != "İptal Edildi"` olan tüm çalışma kartları (taslak veya bitmiş dahil).
   - Silme engeli: Herhangi bir `Calisma Karti` kaydı (durum/docstatus bağımsız).
4. Bağlı Rework İş Emirleri (`custom_parent_work_order = wo.name`, `custom_is_rework = 1`):
   - İptal engeli: Onaylı (`docstatus=1`) bağlı Rework iş emirleri (`KTAWorkOrder.before_cancel` ile uyumlu).
   - Silme engeli: Herhangi bir bağlı Rework iş emri (tüm docstatus'lar).
5. `Journal Entry Account` (`custom_work_order = wo.name`): onaylı / toplam muhasebe fişi bağlantısı.
6. `Job Card` (`work_order = wo.name`):
   - **Dokunulmamış taslak Job Card:** `docstatus == 0`, `total_completed_qty == 0`, `status not in ("Work In Progress", "Completed")`, hiç `Job Card Time Log` satırı yok ve bağlı `Calisma Karti` yok.
   - **İşlem görmüş Job Card:** Bunun dışındaki her `Job Card` (`docstatus == 1` iptali engeller; işlem görmüş her kart silmeyi engeller).
7. Otomatik Oluşmuş `Batch` (`BATCH0001` bölünmüş partiler dahil) / `Serial No`:
   - `Batch` (`reference_doctype="Work Order", reference_name=wo.name`) ve bunların `BatchSplitManager` kuralına göre 4 haneli alt partileri (`{base_batch}0001` vb.) taranır.
   - `batch_qty != 0` veya `Stock Ledger Entry`, `Serial and Batch Entry`, `Stock Entry Detail`, `Quality Inspection`, `Delivery Note Item`, `Sales Invoice Item`, `Purchase Receipt Item`, `Stock Reconciliation Item`, `KTA Stock Label` kayıtlarından herhangi birinde kullanılmış parti varsa silme engellenir (`used_batches`).
   - Hiç işlem görmemiş boş `Batch` / `Serial No` kayıtları silme sırasında temizlenebilir (önce alt partiler, sonra ana parti).

### 4.3 Mutasyon Endpoint'leri (`POST`)
1. `cancel_work_order(work_order)`: `wo.check_permission("cancel")`, `docstatus == 1` ve `cancel_blockers` kontrolü → `wo.cancel()`.
2. `delete_work_order(work_order)`: `wo.check_permission("delete")`, `docstatus in (0, 2)` ve `delete_blockers` kontrolü → `frappe.db.savepoint` içinde dokunulmamış taslak `Job Card` + kullanılmamış `Serial No` / `Batch` temizliği → `frappe.delete_doc("Work Order", wo.name)`.
3. `cancel_and_delete_work_order(work_order)`: Hem `cancel` hem `delete` izni ve tüm engellerin ön kontrolü → tek `frappe.db.savepoint` içinde `wo.cancel()` → temizlik → `frappe.delete_doc("Work Order", wo.name)`.

### 4.4 Sol Liste İptal Sekmesi (`get_active_work_orders`)
- `status="Cancelled"` desteği eklenir (`docstatus=2`, `status="Cancelled"`, varsayılan güncel mali yıl kapsamı ve `modified desc` sıralaması).

## 5. Frontend Tasarımı (`erpnextkta/public/shopfloor-hub/`)
- `App.vue`: Açılışta `get_work_order_permissions` çağrısı ile `canCreate`'i `WorkOrderSidebar`'a geçirir; `@cancelled`, `@deleted` ve `@open-confirmations` akışlarını yönetir.
- `WorkOrderSidebar.vue` & `WorkOrderSidebarCard.vue`: `canCreate` ile oluşturma butonları gizlenir; `work_orders` görünümüne `İptal` sekmesi ve `.status-cancelled` rozeti eklenir.
- `WorkOrderReleaseSummary.vue` & `WorkOrderMaterialMatrix.vue`: Miktar düzenleme ve muadil aksiyonları `canWrite` ile kısıtlanır.
- `WorkOrderReleasePanel.vue`, `release/WorkOrderActionCard.vue`, `release/WorkOrderLifecycleConfirmModal.vue`: 500 satır kuralına uygun şekilde bölünür; Taslak (`Serbest Bırak` / `Sil`), Açılmış (`Operasyon Teyidine Geç` / `İptal Et` / `İptal Et ve Sil` + aktif teyitte `Teyitlere Git`), Tamamlandı (aktif teyitte `Teyitlere Git`) ve İptal Edildi (`Sil` veya denetim izi açıklaması) durumları yönetilir.
- `ConfirmationsManagementPanel.vue`: `initialWorkOrder` prop'u ile doğrudan filtrelenmiş açılış desteklenir.
