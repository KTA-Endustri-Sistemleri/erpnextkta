# QR Scanner Birleşimi ve Çalışma Kartı Entegrasyonu — Tasarım Dokümanı (Proje 2)

- **Tarih:** 2026-12-16
- **Durum:** İnceleme / Onay Bekliyor
- **Bağlam / Sıralama (Kesin Ön Koşul):** İki bağımsız projenin ikincisi (Proje 2). Proje 1 (`docs/superpowers/specs/2026-12-16-calisma-karti-realtime-rooms-design.md`) bu dal (`feature branch`) açılmadan önce uygulanıp `main` dalına merge edilmiş olacaktır. Proje 2 planı Proje 1 kodunu yeniden yazmaz; mevcut `publish_calisma_karti_changed(..., operator=..., include_list=...)`, `doc.flags.kta_defer_realtime`, `kta_calisma_karti:my_cards_changed` ve `boot.kta_can_view_all_cards` sözleşmeleri üzerine oturur.
- **Teslimat Stratejisi:** Faz 1 (`qr_scanner` modülünün `erpnextkta` içine veri kayıpsız taşınması) ve Faz 2 (Çalışma Kartı ↔ QR Scanner iş mantığı entegrasyonu) test sunucusunda uçtan uca doğrulanmak üzere **tek bir feature branch** üzerinde birlikte geliştirilecektir.
- **Kapsam:**
  - Yeni modül: `erpnextkta/qr_scanner/**` (3 DocType, 2 Page, 1 Workspace, `api.py`, `setup.py`, testler), `erpnextkta/modules.txt`, `erpnextkta/hooks.py`, `erpnextkta/patches/**`, `erpnextkta/patches.txt`.
  - Çalışma Kartı entegrasyonu: `erpnextkta/kta_calisma_karti/api_impl/qr_sync.py`, `erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py`, `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_settings/**`, `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_alt_operasyonlari/**`, `erpnextkta/kta_calisma_karti/doctype/calisma_karti_alt_operasyon_kayitlari/**`, testler.
  - Ön yüz: `erpnextkta/public/qr-scanner/**`, `erpnextkta/public/qr-scanner-locked-users/**`, `erpnextkta/public/view-calisma-karti/views/AltOperasyonView.vue`.
  - Dokümantasyon ve çeviriler: `erpnextkta/www/docs/**`, `docs/**`, `erpnextkta/translations/{tr,en,de}.csv`.

---

## 1. Amaç ve Sorun Tanımı

Sahadaki son kontrol ve paketleme istasyonunda operatörler belirli ürünlerin 33 karakterlik QR etiketlerini `qr_scanner` uygulaması üzerinden okutmakta, ancak bu taramalar ERPNext `Calisma Karti` ile hiçbir şekilde konuşmamaktadır. Operatörler vardiya sonunda okuttukları toplam ürün adetini Çalışma Kartındaki alt operasyon satırına manuel olarak yazmak zorunda kalmaktadır.

Bu durum dört temel soruna yol açmaktadır:
1. **Çift iş ve adet sapması:** Operatör hem QR okutmakta hem de vardiya sonunda adeti elle girmektedir; eksik/fazla giriş veya yanlış İş Emrine yazım riski oluşmaktadır.
2. **Açık kart olmadan tarama riski:** Operatörün ilgili ürüne ait açık bir Çalışma Kartı yokken QR okutması sistem tarafından engellenememektedir.
3. **Kart durum/geçiş kopukluğu:** Operatör yeni ürüne veya yeni İş Emrine geçtiğinde önceki kartı kapatıp yenisini başlatmayı unutabilmektedir.
4. **İki ayrı uygulama bakım maliyeti:** `qr_scanner` KTA dışında dağıtılmayacağı hâlde ayrı bir Frappe app ve ayrı Pinia/npm paketlemesi olarak yönetilmekte, `erpnextkta` ile atomik transaction ve doğrudan servis çağrısı kurmayı zorlaştırmaktadır.

Bu tasarım, `qr_scanner` uygulamasını **sıfır veri kaybıyla** `erpnextkta` içine yerleşik `QR Scanner` modülü olarak almayı ve geçerli her QR taramasının atomik biçimde ilgili Çalışma Kartını yönetip `+1` artırmasını sağlamayı amaçlar.

---

## 2. Hedefler, Kapsam Dışı (Non-Goals) ve Anti-Hedefler (Anti-Goals)

### Hedefler
- `qr_scanner` uygulamasının tüm DocType, Page, Workspace, rol, ayar ve verilerini (`tabQR Scan Record`, `tabQR Scan Lock Log`, `tabSingles`) **sıfır veri kaybı** ve **sıfır URL kırılması** ile `erpnextkta` içine `QR Scanner` modülü olarak taşımak.
- Ön yüzdeki Pinia bağımlılığını kaldırıp saf Vue 3 composable yapısına geçmek; Frappe `[data-theme="dark"]` temasını ve `320px+` responsive yapıyı sağlamak.
- Yeni bir gölge köprü DocType açmadan Çalışma Kartı bağlantı ve geri alma alanlarını doğrudan `QR Scan Record` üzerine eklemek.
- Hat bazlı QR kurallarını (uzunluk, ürün kodu pozisyonu/uzunluğu/kaynağı, hedef limit, geçişte otomatik kapanış) `KTA Calisma Karti Alt Operasyonlari` üzerinde modüler hâle getirmek (`allow_on_submit: 1`).
- `KTA Calisma Karti Settings.qr_integration_enabled = 1` açıkken `/app/qr_scanner` üzerindeki her geçerli taramayı tek bir atomik DB transaction'ı içinde operatörün en eski açık İş Emri (FIFO) Çalışma Kartına bağlayıp `+1` artırmak (Poka-Yoke: açık kart yoksa sarı uyarı verip durdurmak).
- `Hazır` kartı başlatmak, `Duruşta` kartı devam ettirmek (`Arıza` Katı Modu korunur), 50/50 hedefe ulaşan kartı 51. okutma veya başka ürüne geçişte DB savepoint içinde otomatik kapatmak (kapanamazsa otomatik duraklatmaya düşmek).
- Salt `+1` artışlarda Proje 1'in `include_list=False` bayrağını kullanarak admin liste ekranlarında realtime fırtınası oluşturmamak.
- Yönetici yetkisiyle (`QR Scanner Manager` / `System Manager`) `Rejected` ve silme (`on_trash`) geri alma akışlarını çift düşüm riski olmadan sağlamak.
- `/app/qr_scanner` ekranında `kta_calisma_karti:my_cards_changed` olayını dinleyen kompakt bir canlı Çalışma Kartı durum şeridi sunmak ve `AltOperasyonView.vue` içinde QR-senkronize satırları normal operatör düzenlemesine kilitlemek.

### Kapsam Dışı (Non-Goals)
- `/app/qr_scanner` ekranına "Çalışma Kartı Oluştur" butonu eklemek (kartlar sahada yetkili kullanıcılar tarafından açılır; operatöre uyarı gösterilmesi yeterlidir).
- `Calisma Karti.tamamlanan_miktar` alanını güncellemek (bu alan `hidden: 1` olup kullanılmamaktadır; yalnızca `alt_operasyon_kayitlari` güncellenir).
- Harici (Desk dışı) API istemcileri için eski `qr_scanner.api.*` yolunda uyumluluk köprüsü sürdürmek (tüm kullanım Desk içinde kişisel Frappe kullanıcılarıyla yapılmaktadır).
- `qr_scanner`'ı KTA dışında bağımsız paket olarak sürdürmek.

### Anti-Hedefler (Anti-Goals)
- Canlı veya test sunucusunda `bench uninstall-app qr_scanner` çalıştırıp `tabQR Scan Record` veya `tabQR Scan Lock Log` tablolarını silmek.
- Mükerrer (duplicate) bir QR okutulduğunda herhangi bir Çalışma Kartının durumuna veya adetine dokunmak.
- Açık Çalışma Kartı bulunmadığında, İş Emri hedefi dolduğunda veya arıza kilidi varken `QR Scan Record` oluşturmak ya da operatörü kırmızı kilide almak.
- Aynı İş Emrinde iki operatörün eşzamanlı taramasında `Work Order.qty` hedef adetini aşmak (yarış durumu / deadlock).
- `Submitted` (`docstatus = 1`) veya kapatılmış (`bitis_saati` dolu) bir Çalışma Kartını geri alma sırasında sessizce değiştirmek.
- Önce `Rejected` yapılmış bir `QR Scan Record` sonradan silindiğinde Çalışma Kartından ikinci kez `-1` düşmek.
- Doküman, kod, test veya commit'lerde gerçek müşteri/tedarikçi unvanı veya ticari fiyat bilgisi bulundurmak.

---

## 3. Değerlendirilen Yaklaşımlar

1. **Yaklaşım 1 — Servis Katmanıyla Ayrıştırılmış Native `QR Scanner` Modülü + Tek Atomik Transaction *(Seçilen)*:**
   - `qr_scanner` tüm DocType/tablo/sayfa adlarını koruyarak `erpnextkta/qr_scanner/` modülü olarak taşınır.
   - Çalışma Kartı eşleştirme, kilitleme, durum geçişi, otomatik kapanış ve geri alma mantığı `erpnextkta/kta_calisma_karti/api_impl/qr_sync.py` servisinde toplanır.
   - `erpnextkta/qr_scanner/api.py:create_scan` tek DB transaction'ı içinde önce kilit/mükerrer kontrollerini yürütür, ardından `qr_sync.resolve_and_apply_qr_scan(...)` çağırıp dönen kart bağlamıyla `QR Scan Record` kaydını oluşturur ve tek `commit` ile mühürler.
   - **Neden seçildi:** Canlı veritabanında tablo/modül göçü gerektirmez (sıfır veri kaybı), `QR Scanner` ve `kta_calisma_karti` sınırlarını temiz tutar, tek transaction ile atomik Poka-Yoke sağlar ve ileride başka süreçler için `QR Scanner` modülünün yeniden kullanımını açık bırakır.
2. **Yaklaşım 2 — Tüm QR Bileşenlerini `kta_calisma_karti` Modülü Altına Almak *(Elendi)*:**
   - **Neden elendi:** Canlıdaki mevcut DocType/Page/Workspace kayıtlarının `module` alanını `"QR Scanner"` → `"kta_calisma_karti"` olarak göç ettirmeyi gerektirerek gereksiz cutover riski yaratır ve `QR Scanner`'ı `kta_calisma_karti`'ya sıkı bağlar.
3. **Yaklaşım 3 — `QR Scan Record` `after_insert` Hook'u ile Gevşek Bağlı Senkronizasyon *(Elendi)*:**
   - **Neden elendi:** Açık kart yokken kayıt oluşturmadan sarı uyarı dönme kuralı `after_insert` içinde exception+rollback ile yürütüldüğünde `create_scan`'in mükerrer/hata akışıyla çakışır ve UI için zengin kart durum yanıtını (`work_card`) dolambaçlı hâle getirir.
4. **Daha Önce Elenen:** `qr_scanner`'ı ayrı app tutup `frappe.get_hooks` + `KTA QR Work Card Link` gölge DocType ile bağlamak (bağımsız dağıtım hedefi olmadığı için gereksiz karmaşıklık ve iki repo senkronizasyon yükü oluşturur).

---

## 4. Faz 1 — `qr_scanner` Modülünün `erpnextkta` İçine Veri Kayıpsız Taşınması

### 4.1. Modül, Dosya ve Hook Yerleşimi
- `erpnextkta/modules.txt` dosyasına `QR Scanner` eklenir.
- `erpnextkta/qr_scanner/` altında taşınan bileşenler (tüm DocType, Page ve Workspace adları birebir korunur):
  - **DocType'lar:** `QR Scan Record`, `QR Scan Lock Log`, `QR Scan Settings` (tümünde `"module": "QR Scanner"`).
  - **Sayfalar:** `qr_scanner` (`/app/qr_scanner`) ve `qr_scanner_locked_users` (`/app/qr_scanner_locked_users`).
  - **Workspace:** `qr_scanner` (`QR Scanner`).
  - **Backend:** `erpnextkta/qr_scanner/api.py`, `erpnextkta/qr_scanner/setup.py` (eski `install.py` içindeki idempotent `_ensure_roles`, `_ensure_unique_index`, `_ensure_settings_defaults`, `_import_workspace_json` adımları `setup()` fonksiyonunda toplanır).
- `erpnextkta/hooks.py` güncellemeleri:
  - `after_migrate` listesine `"erpnextkta.qr_scanner.setup.setup"` eklenir.
  - `doc_events` içine `"QR Scan Settings": {"on_update": "erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings.settings_on_update"}` eklenir.
  - `ignore_links_on_delete` listesine `"QR Scan Lock Log"` eklenir (`["KTA Stock Label", "KTA Print Log", "QR Scan Lock Log"]`); böylece denetim günlüğü (`QR Scan Lock Log`) tarihsel `duplicate_qr_code` değerini korurken yöneticiler gerektiğinde `QR Scan Record` silebilir. `"QR Scan Record"` bilinçli olarak bu listeye EKLENMEZ ki QR taraması işlenmiş bir `Calisma Karti` yanlışlıkla silinemesin.
  - Eski `qr_scanner/fixtures/client_script.json` boş (`[]`) olduğu için `erpnextkta` fixtures'ına ekleme yapılmaz.

### 4.2. Ön Yüz Taşıma ve Modernizasyon
- Kaynak dosyalar `erpnextkta/public/qr-scanner/` ve `erpnextkta/public/qr-scanner-locked-users/` altına taşınır.
- `qr_scanner.bundle.ts` ve `qr_scanner_locked_users.bundle.ts` paket adları korunur (`qr_scanner.js` ve `qr_scanner_locked_users.js` içindeki `frappe.require(...)` çağrıları aynen çalışır).
- **Pinia Kaldırma:** `erpnextkta` içinde harici `package.json`/Pinia bulunmadığından `stores/qrScanner.ts` içindeki `defineStore` ve `qr_scanner.bundle.ts` içindeki `createPinia()` kaldırılır; aynı state ve metodlar saf Vue 3 `reactive()` singleton composable (`composables/useQrScanner.ts`) olarak sunulur.
- **API Yolları:** Ön yüzdeki tüm `qr_scanner.api.*` çağrıları `erpnextkta.qr_scanner.api.*` olarak güncellenir.
- **Standart Uyumu:**
  - Tüm Vue `<script setup>` bloklarında `const __ = (...args: any[]) => (window as any).__(...args);` kullanılır ve metinler tam cümle / Title Case standardına çekilir.
  - `@media (prefers-color-scheme: dark)` kuralları Frappe Desk karanlık tema özniteliği `[data-theme="dark"]` ve CSS değişkenleriyle (`var(--bg-color)`, `var(--card-bg)`, `var(--text-color)`, `var(--border-color)`) uyumlu hâle getirilir; `320px` genişlikten itibaren taşmasız çalışır.
  - `qr_scanner.js:14`'teki `console.log` çıktısı `frappe.boot.developer_mode` korumasına alınır (production'da sıfır `console.log`).

### 4.3. Sıfır Veri Kayıplı Cutover Runbook (Test & Canlı Geçiş)
> **KRİTİK KURAL:** Mevcut bir ortamda **`bench uninstall-app qr_scanner` ASLA ÇALIŞTIRILMAZ** (Frappe uninstall işlemi `QR Scanner` modülüne ait tüm tabloları `DROP TABLE` ile kalıcı olarak siler!).

Geçiş sırası (hem test sunucusunda hem canlıda birebir uygulanır ve `docs/qr_scanner_cutover_runbook.md` olarak belgelenir):
1. **Tam Yedek:** `bench --site <site> backup --with-files` alınır; mevcut `tabQR Scan Record`, `tabQR Scan Lock Log` satır sayıları ve `QR Scan Settings` `tabSingles` değerleri kaydedilir.
2. **Bakım Modu:** `bench --site <site> set-maintenance-mode on`.
3. **Kod Dağıtımı:** Yeni `erpnextkta` sürümü çekilir.
4. **Sahiplik Devri (Uninstall Olmadan):**
   - `erpnextkta` pre-migrate patch'i (`erpnextkta.patches.v4_17_0.transfer_qr_scanner_module_ownership` — idempotent) ve/veya geçiş komutu:
     - `tabModule Def` içinde `name = 'QR Scanner'` satırının `app_name` değerini `'erpnextkta'` olarak günceller.
     - `tabInstalled Application` tablosundan `app_name = 'qr_scanner'` kaydını siler (yalnızca metadata satırı, tablo silmez).
     - `tabQR Scan Record` üzerindeki `qr_sync_status` boş satırlarını `'Unlinked'` yapar.
   - `sites/apps.txt` dosyasından `qr_scanner` satırı çıkarılır (`bench remove-from-installed-apps` veya `uninstall-app` KULLANILMAZ).
5. **Migrate & Build:**
   - `bench --site <site> migrate` (yeni kolonlar `ALTER TABLE` ile mevcut verilere dokunmadan eklenir, DocType/Page/Workspace kayıtları `erpnextkta` altında yenilenir).
   - `bench build --app erpnextkta --production`.
   - `bench restart && bench --site <site> clear-cache`.
6. **Doğrulama:**
   - `tabQR Scan Record` ve `tabQR Scan Lock Log` satır sayılarının Adım 1 ile 1:1 eşit olduğu doğrulanır.
   - `/app/qr_scanner` ve `/app/qr_scanner_locked_users` sayfalarının açıldığı ve mevcut kilit/ayar kayıtlarının korunduğu doğrulanır.
   - `bench --site <site> set-maintenance-mode off`.

---

## 5. Faz 2 — Veri Modeli ve Şema Değişiklikleri

Tüm yeni alan adları `.agents/AGENTS.md` kuralı gereği kesinlikle **İngilizce snake_case** tanımlanır; Türkçe kullanıcı etiketleri `tr.csv` üzerinden sağlanır.

### 5.1. `QR Scan Record` (Yeni Yerel Alanlar)
Dosya: `erpnextkta/qr_scanner/doctype/qr_scan_record/qr_scan_record.json`

| Alan Adı | Tip | Özellikler / Seçenekler | Açıklama |
|---|---|---|---|
| `sec_work_card` | Section Break | label: `Work Card Integration` | Çalışma Kartı bağlantı bölümü |
| `calisma_karti` | Link | `Calisma Karti`, `read_only: 1`, `in_standard_filter: 1`, `index: 1` | Taramanın işlendiği Çalışma Kartı |
| `work_order` | Link | `Work Order`, `read_only: 1`, `in_standard_filter: 1`, `index: 1` | İlgili İş Emri |
| `item_code` | Link | `Item`, `read_only: 1`, `in_standard_filter: 1` | Kartın üretim ürünü (`Calisma Karti.urun_kodu`) |
| `alt_operasyon` | Link | `KTA Calisma Karti Alt Operasyonlari`, `read_only: 1` | Artırılan QR-etkin alt operasyon |
| `alt_operasyon_row` | Data | `read_only: 1` | `Calisma Karti Alt Operasyon Kayitlari` satır `name` anahtarı |
| `col_work_card_1` | Column Break | — | — |
| `qr_sync_status` | Select | `Unlinked\nSynced\nReversed`, default: `Unlinked`, `read_only: 1`, `in_list_view: 1`, `in_standard_filter: 1` | Çalışma Kartı senkronizasyon durumu |
| `reversed_by` | Link | `User`, `read_only: 1` | Geri almayı (`Rejected`/silme) yapan yönetici |
| `reversed_at` | Datetime | `read_only: 1` | Geri alma zaman damgası |

### 5.2. `QR Scan Settings`
Dosya: `erpnextkta/qr_scanner/doctype/qr_scan_settings/qr_scan_settings.json`

| Alan Adı | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `expected_qr_length` | Int | `33` | Genel QR karakter uzunluğu. `> 0` ise tüm taramalarda bu uzunluk zorunludur; `0` ise genel uzunluk kilidi kapatılır ve uzunluk denetimi ilgili Alt Operasyonun `qr_expected_length` kuralına bırakılır. |

- `get_cached_settings()` ve `get_client_settings()` bu alanı istemciye döner; `useQrScanner.ts` sabit `33` yerine `CFG.expected_qr_length` değerini kullanır (`0` iken istemcide yalnızca boş olmama kontrolü yapılır).

### 5.3. `KTA Calisma Karti Settings`
Dosya: `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_settings/kta_calisma_karti_settings.json`

| Alan Adı | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `sb_qr_integration` | Section Break | label: `QR Integration Settings` | QR Tarayıcı entegrasyon bölümü |
| `qr_integration_enabled` | Check | `0` | İşaretliyse `/app/qr_scanner` üzerindeki tüm geçerli taramalar açık QR-etkin Çalışma Kartı zorunluluğuna (Seçenek A) tabi olur. |

### 5.4. `KTA Calisma Karti Alt Operasyonlari` (`is_submittable: 1` → Tümü `allow_on_submit: 1`)
Dosya: `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_alt_operasyonlari/kta_calisma_karti_alt_operasyonlari.json`

| Alan Adı | Tip | Varsayılan / Seçenekler | `depends_on` / Doğrulama |
|---|---|---|---|
| `sb_qr_rules` | Section Break | label: `QR Scanner Rules` | — |
| `qr_integration_enabled` | Check | `0`, `allow_on_submit: 1` | `validate` ve `before_update_after_submit`: aynı `parent_operation` altında `is_active = 1` ve `docstatus < 2` olan **en fazla 1** aktif QR alt operasyonuna izin verilir. |
| `qr_expected_length` | Int | `33`, `allow_on_submit: 1` | `eval:doc.qr_integration_enabled`. `0` = uzunluk serbest; `< 0` geçersiz. |
| `qr_item_code_position` | Select | `End\nStart\nRange`, default: `End`, `allow_on_submit: 1` | `eval:doc.qr_integration_enabled`. (`End` = Sondan, `Start` = Baştan, `Range` = Belirli Aralık) |
| `qr_item_code_start` | Int | `0`, `allow_on_submit: 1` | `eval:doc.qr_integration_enabled && doc.qr_item_code_position=='Range'`. 0-tabanlı başlangıç indeksi (`>= 0`). |
| `qr_item_code_length` | Int | `10`, `allow_on_submit: 1` | `eval:doc.qr_integration_enabled`. `qr_integration_enabled == 1` iken `> 0` olmak zorundadır. |
| `qr_item_code_source` | Select | `Item Code\nCustomer Item Code`, default: `Item Code`, `allow_on_submit: 1` | `eval:doc.qr_integration_enabled`. `Item Code` → `Calisma Karti.urun_kodu`; `Customer Item Code` → `Item Customer Detail.ref_code` (`parent = Calisma Karti.urun_kodu`). |
| `qr_enforce_target_qty_limit` | Check | `1`, `allow_on_submit: 1` | `eval:doc.qr_integration_enabled`. İş Emri hedef adet limitini (`Work Order.qty`) zorlar. |
| `qr_auto_finish_on_switch` | Check | `1`, `allow_on_submit: 1` | `eval:doc.qr_integration_enabled`. Hedefe ulaşmış kartı başka karta/ürüne geçildiğinde otomatik kapatır. |

### 5.5. `Calisma Karti Alt Operasyon Kayitlari`
Dosya: `erpnextkta/kta_calisma_karti/doctype/calisma_karti_alt_operasyon_kayitlari/calisma_karti_alt_operasyon_kayitlari.json`

| Alan Adı | Tip | Özellikler | Açıklama |
|---|---|---|---|
| `is_qr_synced` | Check | default: `0`, `read_only: 1`, `allow_on_submit: 1` | QR tarayıcı tarafından oluşturulan/güncellenen satırı işaretler; normal operatör düzenleme/silme koruması ve UI `QR` rozeti bu alana dayanır. |

---

## 6. Faz 2 — İş Mantığı ve Atomik Tarama Akışı

Tüm tarama işlemi `erpnextkta/qr_scanner/api.py:create_scan` ve `erpnextkta/kta_calisma_karti/api_impl/qr_sync.py` arasında **tek bir veritabanı transaction'ı** içinde aşağıdaki kesin sırayla yürür:

### 6.1. Giriş, Kilit ve Mükerrer Kontrolleri (`api.py:create_scan`)
1. **Rol Denetimi:** `SCANNER_ROLES` (`QR Scanner User`, `QR Scanner Manager`, `System Manager`) yoksa `PermissionError`.
2. **Boş & Genel Uzunluk Kontrolü:** `qr_code = (qr_code or "").strip()`; boşsa hata. `QR Scan Settings.expected_qr_length > 0` ise `len(qr_code) != expected_qr_length` durumunda sarı uyarı (`ok: False, created: False, reason: "invalid_length"`) döner; kayıt ve kilit oluşturulmaz.
3. **Aktif Kilit Kısa Devresi:** `_get_active_lock(frappe.session.user)` varsa `reason: "already_locked"` döner.
4. **Mükerrer QR Kısa Devresi (Kırmızı Kilit — Kartlara Dokunulmaz):** `frappe.db.exists("QR Scan Record", {"qr_code": qr_code})` doğruysa doğrudan `_handle_duplicate(...)` çalışır; Çalışma Kartı servisi **asla çağrılmaz**.
5. **Genel Şalter Kontrolü:** `cint(frappe.db.get_single_value("KTA Calisma Karti Settings", "qr_integration_enabled")) == 0` ise mevcut bağımsız akışla `QR Scan Record` (`qr_sync_status = "Unlinked"`) oluşturulur ve commit edilir.

### 6.2. Tersine Kart-Öncelikli Eşleştirme ve FIFO Seçim (`qr_sync.py:resolve_and_apply_qr_scan`)
Genel şalter açıkken (Seçenek A — tam zorunluluk):

1. **Operatör → Employee Çözümü:** `get_my_employee_or_none()` çağrılır. Eşleşen Employee yoksa sarı uyarı (`reason: "no_employee"`, kayıt ve kilit yok).
2. **Aktif QR Alt Operasyon Haritası:** `KTA Calisma Karti Alt Operasyonlari` içinden `{"is_active": 1, "docstatus": ["<", 2], "qr_integration_enabled": 1}` kayıtları çekilerek `{parent_operation: sub_op_config}` haritası kurulur. Harita boşsa sarı uyarı (`reason: "no_open_work_card"`).
3. **Operatörün Açık QR Kartlarını Çekme:**
   - Filtre: `operator = employee`, `docstatus = 0`, `bitis_saati IS NULL`, `operasyon IN list(qr_sub_op_map.keys())`.
   - Klasik kart bazlı kalite reddi almış kartlar (`kalite_kontrol == "Reddedildi"` ve `alt_operasyon_bazli_kalite == 0`) elenir.
4. **QR Kodundan Ürün / Referans Kodu Ayrıştırma (`_extract_code_from_qr(qr_code, rule)`):**
   - `rule.qr_expected_length > 0` ve `len(qr_code) != rule.qr_expected_length` ise bu alt operasyon kuralı eşleşmez.
   - `End`: `qr_code[-length:]` (eğer `len(qr_code) >= length`).
   - `Start`: `qr_code[:length]` (eğer `len(qr_code) >= length`).
   - `Range`: `qr_code[start : start + length]` (eğer `len(qr_code) >= start + length`).
   - Ayrıştırılan kod (`.strip()`) şu şekilde kartla eşleştirilir:
     - `qr_item_code_source == "Item Code"`: `extracted == (card.urun_kodu or "").strip()`
     - `qr_item_code_source == "Customer Item Code"`: `Item Customer Detail` (`parenttype="Item", parent=card.urun_kodu`) içindeki `ref_code` değerlerinden biri `extracted` ile tam eşleşmelidir.
   - Hiçbir açık kart eşleşmezse → sarı uyarı `reason: "no_open_work_card"` (*"Bu ürün için açık Çalışma Kartınız bulunamadı. Lütfen yetkilinizden Çalışma Kartı açmasını isteyin."*), **kayıt yok, kilit yok**.
5. **İş Emri FIFO Sıralaması (En Eski WO İlk):**
   - Eşleşen kartlar doğal sıralama (`_natural_wo_key(card.custom_work_order)`) ile artan sırada dizilir (ör. `MFG-WO-2026-00099` → `MFG-WO-2026-00100`; WO boşsa sona bırakılır, eşitlikte `creation asc, name asc`).
6. **Deterministik `FOR UPDATE` Kilitleme, İş Emri Uygunluk Filtresi ve Toplam Adet Limiti:**
   - Deadlock'u önlemek için her aday kartta kilit sırası kesindir:
     1. `custom_work_order` varsa: `SELECT name, qty, docstatus, status FROM tabWork Order WHERE name = %s FOR UPDATE`
     2. Aday `Calisma Karti`: `frappe.get_doc("Calisma Karti", candidate.name, for_update=True)`
   - **İş Emri Uygunluk Kuralı (`create.py:create_calisma_karti` ile birebir uyumlu):** Bağlı `Work Order` yalnızca `docstatus == 1` VE (`status in ("Not Started", "In Process", "Stopped")` VEYA `status == "Completed"` olup son `Manufacture` Stok Girişinden itibaren `tolerans_saat` içindeyse) geçerlidir. `docstatus != 1` (Taslak/İptal), `status == "Closed"` veya toleransı geçmiş `"Completed"` İş Emirlerine bağlı kartlar FIFO'da atlanır (ve canlı durum şeridinde aktif aday olarak gösterilmez). Eşleşen kartların tamamı yalnızca kapalı/iptal/süresi dolmuş İş Emirlerine aitse → sarı uyarı `reason: "work_order_closed"` (*"Bu ürüne ait açık Çalışma Kartlarının İş Emri kapalı veya iptal edilmiş. Yeni İş Emri için yetkilinizden Çalışma Kartı açmasını isteyin."*), **kayıt yok, kilit yok**.
   - Kilit sonrası kartın hâlâ açık (`docstatus == 0`, `bitis_saati IS NULL`, `get_durum() != "reddedildi"`) olduğu yeniden doğrulanır.
   - `wo_target_qty = flt(wo_qty) if custom_work_order else flt(card.uretilecek_miktar)`.
   - `wo_total_qty`: `(custom_work_order, sub_op.name)` için tüm iptal edilmemiş (`docstatus != 2`) `Calisma Karti` kayıtlarındaki reddedilmemiş (`IFNULL(aok.quality_inspection_status, '') NOT IN ('Reddedildi', 'Rejected', 'Red')` ve klasik kartlarda `IFNULL(ck.kalite_kontrol, '') != 'Reddedildi'`) `SUM(aok.islem_adedi_1)` toplamı. (WO boşsa yalnız o kartın toplamı.)
   - `qr_enforce_target_qty_limit == 1` ve `wo_target_qty > 0` ve `wo_total_qty + 1 > wo_target_qty` ise bu kart dolu işaretlenir ve FIFO listesindeki **bir sonraki en eski açık karta taşma (spillover)** yapılır.
   - Eşleşen tüm uygun açık kartlar doluysa → sarı uyarı `reason: "work_order_limit_reached"` (*"Bu ürüne ait açık Çalışma Kartlarının İş Emri hedef adedi ({wo_total}/{wo_target}) doldu. Yeni İş Emri için yetkilinizden Çalışma Kartı açmasını isteyin."*), **kayıt yok, kilit yok**.

### 6.3. Kart Durum Geçişi, 51. Okutma Otomatik Kapanış ve `+1` İşlemi
Hedef kart `T` ve `sub_op` seçildikten sonra:

1. **Arıza Katı Mod Koruması:** Hedef kart `durusta` ise ve son açık duruşun `durus_nedeni == "Arıza"` ve `ariza_devam_modu == "Katı (Hard)"` ve açık `Asset Maintenance Log` varsa → sarı uyarı `reason: "breakdown_locked"` (*"Bakım ekibi bildirilen arızayı tamamlamadan bu kartta üretime devam edilemez."*), **kayıt yok, kilit yok**.
2. **Operatörün Diğer `Çalışıyor` Kartlarını Yönetme (Kart Geçişi / 51. Okutma):**
   - Operatörün `T.name` dışındaki tüm `Çalışıyor` kartları (`docstatus < 2, bitis_saati IS NULL`) `name asc` sırasıyla `for_update=True` kilitlenir.
   - Her önceki çalışan kart `P` için:
     - **Otomatik Kapanış Koşulu:** `P.docstatus == 0` VE `P.alt_operasyon_kayitlari` içinde `is_qr_synced == 1` olan satırın alt operasyonunda `qr_auto_finish_on_switch == 1` VE ilgili WO toplamı `>= wo_target_qty` (ör. `50/50`) ise:
       - **Kalite Onayı Koruması (`useCalismaKartiUi.ts:showFinish` ile tam uyumlu):**
         - Klasik modda (`alt_operasyon_bazli_kalite == 0`): `(P.kalite_kontrol or "").strip() == "Onaylandı"` şartı aranır; kart hâlâ `"Onay Bekliyor"` ise kalite onayı baypas edilmez ve kart doğrudan güvenli fallback olan otomatik duraklatmaya (`auto_pause_durus_nedeni`, `include_list=True`) alınır.
         - Alt operasyon bazlı kalitede (`alt_operasyon_bazli_kalite == 1`): `validate_sub_op_qc_for_submission` / `_handle_bitis` kalite onayını denetler.
       - Kalite ön şartı sağlanıyorsa `savepoint = "kta_qr_auto_finish"` oluşturulur (`frappe.db.savepoint(savepoint)`) ve `P.flags.kta_defer_realtime = True` ile `_handle_bitis(P, now, aciklama=None, qty=0)` (bitiş saati + durum + bağlı QI submit + `P.submit()`) çalıştırılır.
       - Başarılı olursa `auto_finished_cards.append(P.name)` ve `publish_calisma_karti_changed(P.name, reason="qr_scan:auto_finish", operator=P.operator, include_list=True)` çağrılır.
       - Herhangi bir doğrulama/submit hatası oluşursa yalnız savepoint geri alınır (`frappe.db.rollback(save_point=savepoint)`), hata `frappe.log_error` ile kaydedilir ve `P` yeniden yüklenip güvenli fallback olarak `auto_pause_durus_nedeni` ile otomatik duraklatılır (`auto_paused_cards.append(P.name)`, `include_list=True`).
     - **Diğer Durumlar (Hedefe Ulaşmamış QR Kart veya QR Dışı Kart):** `kart_gecis_modu` sıkı kontrolü bypass edilerek `P`, `auto_pause_durus_nedeni` ile otomatik duraklatılır (`auto_paused_cards.append(P.name)`, `include_list=True`).
3. **Hedef Kart `T` Geçişi:**
   - `Hazır`: `T.baslangic_saati = now`, `state_changed = True`, `card_started = True`.
   - `Duruşta`: açık son duruş kapatılır (`durus_bitis = now`, `durus_suresi` hesaplanır), `state_changed = True`, `card_resumed = True`.
   - `Çalışıyor`: `state_changed = False`.
4. **Alt Operasyon Satırını `+1` Artırma:**
   - `T.alt_operasyon_kayitlari` içinde `alt_operasyon == sub_op.name` ve `cint(is_qr_synced) == 1` ve kalite reddi (`Reddedildi` / `Rejected` / `Red`) olmayan mevcut satır aranır (**vardiya ortası ilk-ürün/proses onayı kuralı:** `alt_operasyon_bazli_kalite == 1` iken satıra `Quality Inspection` bağlanıp `"Onaylandı"` verilmiş olsa dahi yeni satır bölünmez, enjeksiyon ilk-ürün onayı yaklaşımıyla aynı `is_qr_synced = 1` satırı artmaya devam eder):
     - Bulunursa: `row.islem_adedi_1 = flt(row.islem_adedi_1) + 1`, `row.adet = row.islem_adedi_1`, `row.uom = row.uom or "Adet"`.
     - Bulunmazsa: yeni satır eklenir (`alt_operasyon: sub_op.name`, `islem_adedi_1: 1`, `adet: 1`, `uom: "Adet"`, `is_qr_synced: 1`).
   - `T.flags.kta_defer_realtime = True`; `T.update_durum()`; `T.save(ignore_permissions=True)`.
   - `publish_calisma_karti_changed(T.name, reason="qr_scan:increment", operator=T.operator, include_list=state_changed)` — salt `+1` artışlarda `include_list=False` ile admin liste odası atlanır, yalnızca operatörün `user:{user}` ve kartın `doc:` odasına yayın gider.
5. **`QR Scan Record` Oluşturma ve Tek Atomik Commit (`api.py:create_scan`):**
   - `QR Scan Record` içine `calisma_karti`, `work_order`, `item_code`, `alt_operasyon`, `alt_operasyon_row`, `qr_sync_status = "Synced"` yazılarak `insert(ignore_permissions=True)` yapılır ve **tek `frappe.db.commit()`** ile hem kart hem QR kaydı birlikte kalıcı hâle getirilir.
   - Eşzamanlı aynı QR okutma race condition (`UniqueValidationError` / `DuplicateEntryError`) yakalanırsa `frappe.db.rollback()` kart değişikliğini de eksiksiz geri alır, ardından `_handle_duplicate` kırmızı kilidi işletir.
   - **50. Okutma Davranışı:** `new_wo_total == wo_target_qty` olduğunda kart `Çalışıyor` kalır, yanıtta `target_reached: True` döner (UI yeşil "Hedef Tamamlandı" vurgusu gösterir); 51. okutma (yeni WO'ya veya başka ürüne geçiş) geldiğinde yukarıdaki Adım 2 otomatik kapanışı devreye sokar.

---

## 7. Geri Alma (Reversal) ve Manuel Müdahale Koruması

### 7.1. `QR Scan Record` Geri Alma (Yalnız `QR Scanner Manager` / `System Manager`)
- **Durumu `Rejected` Yapma (Hurda / Yeni Etiketli Rework Poka-Yoke'u):**
  - `QRScanRecord.validate`: `status` alanı `"Rejected"` yapılırken kullanıcı `MANAGER_ROLES` içinde değilse `PermissionError`.
  - `QRScanRecord.on_update`: `self.status == "Rejected"` ve `self.qr_sync_status == "Synced"` ise `qr_sync.reverse_qr_scan_from_card(self, action="rejected")` çağrılır:
    - Bağlı `Calisma Karti` hâlâ Taslak ve açık (`docstatus == 0` ve `bitis_saati IS NULL`) ise: kart `for_update=True` kilitlenir, `alt_operasyon_row` satırı bulunur (`islem_adedi_1 = max(0, flt - 1)`, `adet = islem_adedi_1`; adet `0`'a inerse ve satıra `quality_inspection` bağlı değilse satır kaldırılır, bağlıysa `0` bırakılır), kart kaydedilir (`include_list=False`).
    - Bağlı `Calisma Karti` kapatılmış (`bitis_saati` dolu), `Submitted` (`docstatus == 1`) veya `Cancelled` (`docstatus == 2`) ise: karta **sessizce dokunulmaz**; yöneticiye `frappe.msgprint` ile bağlı kartın kapalı olduğu ve gerekirse manuel düzeltme yapılması gerektiği bildirilir.
    - Her iki durumda `QR Scan Record` üzerinde `qr_sync_status = "Reversed"`, `reversed_by = frappe.session.user`, `reversed_at = now_datetime()` (`db_set`, `update_modified=False`) işlenir.
    - Kayıt `tabQR Scan Record`'da kalmaya devam ettiği için aynı etiketin sahada tekrar okutulması yine kırmızı mükerrer kilidi tetikler.
- **Kaydı Silme (`on_trash`):**
  - `QRScanRecord.on_trash`: kullanıcı `MANAGER_ROLES` içinde değilse `PermissionError`.
  - Yalnızca `self.qr_sync_status == "Synced"` ise `reverse_qr_scan_from_card(self, action="deleted")` çalışır (`qr_sync_status == "Reversed"` ise **ikinci kez `-1` düşülmez**).
  - `hooks.py` içindeki `ignore_links_on_delete` listesinde `"QR Scan Lock Log"` bulunduğu için geçmişte mükerrer kilit loguna (`QR Scan Lock Log.duplicate_qr_code`) referans vermiş bir `QR Scan Record` silinirken `LinkExistsError` fırlatılmaz ve denetim kaydı korunur; `"QR Scan Record"` ise listede olmadığı için bağlı `Calisma Karti` belgeleri yanlışlıkla silinemez.
  - Kayıt silindiği için QR kodu veritabanından kalkar ve gerekiyorsa tekrar okutulabilir.

### 7.2. Çalışma Kartı Alt Operasyon Koruması (`AltOperasyonView.vue` & `alt_operasyon.py`)
- **Backend (`alt_operasyon.py`):**
  - `update_alt_operasyon_kaydi` ve `delete_alt_operasyon_kaydi`: `cint(row.is_qr_synced) == 1` ve `not has_admin_roles()` ise engellenir (*"QR tarayıcı ile senkronize edilen satırlar yalnızca yetkili yöneticiler tarafından düzenlenebilir veya silinebilir."*).
  - `add_alt_operasyon_kaydi`: global `qr_integration_enabled == 1` ve seçilen `alt_operasyon` üzerinde `qr_integration_enabled == 1` ve `not has_admin_roles()` ise engellenir (*"Bu alt operasyon QR tarayıcı ile otomatik sayılır; manuel kayıt eklenemez."*).
- **Frontend (`AltOperasyonView.vue`):**
  - `h.is_qr_synced` olan satırlarda başlığın yanında `QR` rozeti gösterilir.
  - `h.is_qr_synced` ve `!isAdmin` (`window.frappe?.boot?.kta_can_view_all_cards`) durumunda `Düzenle` ve `Sil` butonları yerine `🔒 QR Senkronize` kilidi gösterilir; `admin_roles` kullanıcıları butonları görmeye devam eder.

---

## 8. Kullanıcı Arayüzü (`/app/qr_scanner`)

- **Canlı Çalışma Kartı Durum Şeridi (`WorkCardStatusBar.vue`):**
  - Yalnızca `CFG.qr_integration_enabled == 1` iken giriş alanının hemen üstünde gösterilir.
  - Sayfa açılışında `erpnextkta.qr_scanner.api.get_active_work_card_status` çağrısı ile yüklenir (operatörün aktif `Çalışıyor` kartı, WO ilerlemesi `wo_total / wo_target`, `target_reached` durumu ve sıradaki açık kartların kısa özeti).
  - Her başarılı `create_scan` yanıtındaki `work_card` alanıyla anında (ek API çağrısı yapmadan) güncellenir.
  - Proje 1 ile gelen `kta_calisma_karti:my_cards_changed` olayını (`user:{user}` odası, 1000ms debounce) dinleyerek yetkili dışarıdan yeni kart açtığında veya kartı güncellediğinde şeridi sessizce yeniler (Frappe Desk rota ayrılışında `frappe.router` ile dinleyici duraklatılır, dönüşte yeniden bağlanır).
  - Görsel yerleşim özeti:
    - **Aktif kart var:** Durum noktası (`Çalışıyor` / `Hazır` / `Duruşta`), `WO No`, `Ürün Kodu`, `Alt Operasyon`, `[48 / 50]` ilerleme sayacı (hedefe ulaşıldığında yeşil `50 / 50 — Hedef Tamamlandı` rozeti) + alt satırda sıradaki açık kartlar.
    - **Açık QR kartı yok:** Sarı bilgi bandı — *"Üzerinizde açık QR Çalışma Kartı bulunmuyor. Tarama öncesi yetkilinizden Çalışma Kartı açmasını isteyin."* (Kart oluşturma butonu YOKTUR).
- **Overlay Geri Bildirimleri (`QrOverlays.vue`):**
  - **Başarı (Yeşil):** Kaydedilen QR kodu + eşleşen `WO No` ve `[wo_total / wo_target]` (varsa otomatik kapanan önceki kart bilgisi).
  - **Sarı Uyarı (Kilit Açmaz):** `invalid_length`, `no_open_work_card`, `work_order_closed`, `work_order_limit_reached`, `breakdown_locked`, `no_employee` durumlarında sunucudan gelen Türkçe/çevrilebilir `msg` gösterilir, uyarı sesi çalar, cooldown bitiminde giriş alanına otomatik odaklanır.
  - **Kırmızı Kilit (`LockDialog.vue`):** Yalnızca mükerrer QR (`duplicate`) veya önceden mevcut kilit (`already_locked`) durumlarında açılır; davranış değişmez.

---

## 9. Dokümantasyon ve Çeviriler

- **`erpnextkta/www/docs/calisma-karti-ayarlar.html` ve `docs/kta_calisma_karti_ayarlar_rehberi.md`:** Genel `qr_integration_enabled` ayarı ve `KTA Calisma Karti Alt Operasyonlari` üzerindeki QR kuralları (tek aktif kural, uzunluk/pozisyon/kaynak, WO hedef limiti, 51. okutma otomatik kapanış) belgelenir.
- **`erpnextkta/www/docs/qr-scanner.html` (ve portal navigasyonu):** Operatör tarama akışı, sarı uyarı vs kırmızı kilit farkı, yönetici geri alma (`Rejected` / silme) prosedürü anlatılır.
- **`docs/qr_scanner_cutover_runbook.md`:** Test ve canlı sunucular için adım adım sıfır veri kayıplı geçiş (cutover) kılavuzu eklenir.
- **`erpnextkta/translations/{tr,en,de}.csv`:** Yeni DocType alan etiketleri, `End`/`Start`/`Range`, `Item Code`/`Customer Item Code`, `Unlinked`/`Synced`/`Reversed`, durum şeridi ve uyarı/hata mesajları Title Case ve tam cümle kurallarına uygun eklenir.

---

## 10. Geliştiriciye / Builder'a Bırakılan Detaylar ve Tasarım Kararları

- **Karar (Tasarımcı Önerisi — `allow_on_submit: 1`):** `KTA Calisma Karti Alt Operasyonlari` `is_submittable: 1` olduğu için eklenen tüm QR ayar alanlarına `allow_on_submit: 1` verilir; onaylı alt operasyonlarda iptal/amend gerekmez.
- **Karar (Tasarımcı Önerisi — İngilizce Sabit Seçenekler):** `qr_item_code_position` (`End`/`Start`/`Range`), `qr_item_code_source` (`Item Code`/`Customer Item Code`) ve `qr_sync_status` (`Unlinked`/`Synced`/`Reversed`) veritabanında İngilizce değerler tutar, arayüzde `tr.csv` ile Türkçeleştirilir (`.agents/AGENTS.md` dil değişmezi).
- **Karar (Tasarımcı Önerisi — `ignore_links_on_delete` Sınırı):** `hooks.py` `ignore_links_on_delete` listesine yalnızca `"QR Scan Lock Log"` eklenir; böylece denetim logundaki `duplicate_qr_code` bağı silmeyi engellemez, ancak `"QR Scan Record"` listede tutulmayarak tarama işlenmiş bir `Calisma Karti` belgesinin yanlışlıkla silinmesi engellenir.
- **Karar (Tasarımcı Önerisi — FIFO `Work Order` Durum Filtresi):** FIFO aday seçiminde `create.py` ile aynı uygunluk kuralı uygulanır; iptal (`docstatus != 1`), `Closed` veya `tolerans_saat` süresi dolmuş `Completed` İş Emirleri elenir (`"Stopped"` ve tolerans içi `"Completed"` kartları geçerli kalır).
- **Karar (Tasarımcı Önerisi — Manuel Alt Operasyon Girişi Koruması):** Genel `qr_integration_enabled = 1` ve alt operasyonda `qr_integration_enabled = 1` iken normal operatörlerin `add_alt_operasyon_kaydi` ile aynı alt operasyonu elle girmesi engellenir (`admin_roles` bypass eder) ki çift sayım oluşmasın.
- **Karar (Tasarımcı Önerisi — API Yolları):** Tüm kullanım Desk içinde olduğundan `qr_scanner.api.*` yerine doğrudan `erpnextkta.qr_scanner.api.*` kullanılır.
- **Builder'a Bırakılan:** `erpnextkta/qr_scanner/**` klasörünün `.agents/AGENTS.md` / `.agents/subagents/` tablosundaki alt ajan sahipliği (mevcut `kta-calisma-karti` veya yeni `qr-scanner` alt ajanı), `WorkCardStatusBar.vue` içindeki CSS/ikon detayları ve `test_qr_sync.py` test fixture yardımcılarının iç yapısı.

---

## 11. Doğrulama Kriterleri

1. **Modül Taşıma ve Veri Bütünlüğü (Faz 1):**
   - Test sunucusu yedeği üzerinde cutover runbook çalıştırıldığında `tabQR Scan Record` ve `tabQR Scan Lock Log` satır sayıları 1:1 korunur; `Module Def ("QR Scanner").app_name == "erpnextkta"` olur.
   - `bench build --app erpnextkta --production` Pinia olmadan hatasız tamamlanır; `/app/qr_scanner` ve `/app/qr_scanner_locked_users` light/dark modda ve `320px` genişlikte hatasız çalışır; production'da `console.log` basılmaz.
2. **Birim ve Entegrasyon Testleri (`erpnextkta/qr_scanner/tests/test_api.py` & `erpnextkta/kta_calisma_karti/tests/test_qr_sync.py`):**
   - `qr_integration_enabled = 0` iken mevcut bağımsız QR tarama ve kilit akışı birebir çalışır (`qr_sync_status = "Unlinked"`).
   - Aynı `parent_operation` altında 2. aktif `qr_integration_enabled = 1` alt operasyonu kaydedilemez (`ValidationError`).
   - Uzunluk / pozisyon (`End`, `Start`, `Range`) / kaynak (`Item Code`, `Customer Item Code`) ayrıştırma testleri geçer.
   - Açık kart yokken sarı uyarı (`no_open_work_card`) döner, `QR Scan Record` yazılmaz ve kilit oluşmaz.
   - Mükerrer QR okutmada kırmızı kilit açılır ve Çalışma Kartına kesinlikle dokunulmaz.
   - Çoklu açık İş Emrinde en eski WO FIFO seçilir; `Closed`, iptal veya `tolerans_saat` süresi dolmuş `Completed` İş Emrine bağlı kartlar FIFO'da atlanır (yalnızca bu tür kartlar varsa `work_order_closed` döner, `"Stopped"` ve tolerans içi `"Completed"` WO'lar seçilebilir kalır); WO hedef adedi dolduğunda bir sonraki en eski açık WO'ya taşar; hepsi doluysa `work_order_limit_reached` döner.
   - `Hazır` → `Çalışıyor` (`include_list=True`), `Duruşta` → `Çalışıyor` (`Arıza` Katı Modda `breakdown_locked`), zaten `Çalışıyor` iken salt `+1` artışta `include_list=False` doğrulanır.
   - Alt operasyon bazlı kalitede (`alt_operasyon_bazli_kalite = 1`) vardiya ortası `"Onaylandı"` `Quality Inspection` bağlanmış olsa bile sonraki taramalar bölünmeden aynı `is_qr_synced = 1` satırını artırmaya devam eder.
   - 50. okutmada kart `Çalışıyor` + `target_reached=True` kalır; 51. okutmada (yeni WO / yeni ürün) eski hedefe ulaşmış kart otomatik kapanır (`docstatus=1`); ancak klasik modda (`alt_operasyon_bazli_kalite = 0`) `kalite_kontrol = "Onay Bekliyor"` iken veya alt operasyon kalitesi onay beklerken kalite onayı baypas edilmez (`kalite_kontrol = "Onaylandı"` ise auto-finish & submit olur, değilse savepoint/fallback ile otomatik duraklatmaya düşer).
   - Yönetici `Rejected` yaptığında Draft kart `-1` düşer ve QR kilitli kalır; ardından aynı kayıt silindiğinde ikinci kez `-1` düşülmez; `Submitted` kart sessizce değişmez.
   - `QR Scan Lock Log.duplicate_qr_code` referansı bulunan bir `QR Scan Record` silindiğinde `LinkExistsError` fırlatılmadan silinir ve denetim logu korunur.
   - Normal operatör `is_qr_synced = 1` satırını güncelleyemez/silemez ve QR-etkin alt operasyonu manuel ekleyemez; `admin_roles` yapabilir.
3. **Kod Kalitesi ve Servis Yenileme:**
   - `ruff check` ve `ruff format --check` tüm değişen Python dosyalarında hatasız geçer.
   - Bench üzerinde `bench restart` ve `bench --site <site> clear-cache` sonrası tüm hedef test modülleri geçer.
