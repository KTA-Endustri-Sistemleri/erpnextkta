# QR Scanner Modülü Sıfır Veri Kayıplı Geçiş (Cutover) Runbook'u

Bu kılavuz, bağımsız `qr_scanner` Frappe uygulamasının **sıfır veri kaybıyla** `erpnextkta` altındaki yerleşik `QR Scanner` modülüne (`erpnextkta/qr_scanner/`) devredilmesi için **test ve canlı sunucularda birebir uygulanacak** geçiş prosedürünü tanımlar.

> [!CAUTION]
> **KRİTİK YASAKLAR — ASLA ÇALIŞTIRMAYIN:**
> - **`bench uninstall-app qr_scanner` ASLA ÇALIŞTIRILMAZ.** Frappe `uninstall-app` komutu `QR Scanner` modülüne bağlı tüm veritabanı tablolarını (`tabQR Scan Record`, `tabQR Scan Lock Log`) ve `tabSingles` ayarlarını `DROP TABLE` ile kalıcı olarak siler.
> - **`bench remove-from-installed-apps qr_scanner` KULLANILMAZ.** Modül sahipliği (`tabModule Def.app_name`) devredilmeden uygulama kaydının kaldırılması `Module Def` ve uygulama tutarlılığını bozar.

---

## Geçiş Sırası Neden Önemlidir?

`erpnextkta.patches.v4_17_0.transfer_qr_scanner_module_ownership.execute` yamasının `sites/apps.txt` dosyasından `qr_scanner` çıkarılmadan ve `bench migrate` çalıştırılmadan **önce** yürütülmesi zorunludur:

1. Frappe `bench migrate` çalışırken ön-yama uygulama doğrulaması ve model senkronizasyonu sonrası `InstalledApplications.update_versions()` aşamalarında `tabDefaultValue` (`parent = '__global'`, `defkey = 'installed_apps'`) ve `tabInstalled Application` kayıtlarını denetler.
2. `sites/apps.txt` dosyasından `qr_scanner` çıkarıldığı hâlde `tabDefaultValue` içindeki `installed_apps` JSON listesinde veya `tabModule Def` üzerinde hâlâ `qr_scanner` duruyorsa `bench migrate` daha `[pre_model_sync]` aşamasına gelmeden eksik uygulama hatası (`ModuleNotFoundError`) verebilir.
3. Önce `transfer_qr_scanner_module_ownership.execute` çalıştırıldığında:
   - `tabModule Def` üzerinde `name = 'QR Scanner'` kaydının `app_name` değeri `'erpnextkta'` yapılır.
   - `tabInstalled Application` tablosundan yalnızca `app_name = 'qr_scanner'` metadata satırı silinir (hiçbir veri tablosuna dokunulmaz).
   - `tabDefaultValue` (`parent = '__global'`, `defkey = 'installed_apps'`) JSON dizisinden `'qr_scanner'` çıkarılır ve ilgili Redis önbellek anahtarları (`installed_apps`, `defaults:__global`) temizlenir.
4. Ardından `sites/apps.txt` içinden `qr_scanner` çıkarılıp `bench migrate` çalıştırıldığında:
   - `[pre_model_sync]` aşamasında `transfer_qr_scanner_module_ownership` idempotent biçimde güvenle geçer.
   - `QR Scan Record`, `QR Scan Lock Log`, `QR Scan Settings` ve `KTA Calisma Karti*` şemaları mevcut verilere dokunulmadan `ALTER TABLE` ile güncellenir.
   - `[post_model_sync]` aşamasında `erpnextkta.patches.v4_17_0.backfill_qr_scan_sync_status` mevcut `QR Scan Record` satırlarındaki boş `qr_sync_status` değerlerini `'Unlinked'` yapar.
   - `after_migrate` kancası (`erpnextkta.qr_scanner.setup.setup`) rolleri, tekil indeksi, eksik ayar varsayılanlarını ve çalışma alanını (`QR Scanner`) idempotent olarak doğrular.

---

## Adım 1: Bakım Modu, Tam Yedek ve Ön Sayım (Baseline)

Geçiş penceresinde kullanıcı trafiğini durdurun, tam yedek alın ve mevcut kayıt sayılarını kaydedin:

```bash
bench --site <site> set-maintenance-mode on
bench --site <site> backup --with-files
```

MariaDB üzerinden mevcut sayımları ve ayarları not alın (`bench --site <site> mariadb`):

```sql
SELECT COUNT(*) AS qr_record_count FROM `tabQR Scan Record`;
SELECT COUNT(*) AS lock_log_count FROM `tabQR Scan Lock Log`;
SELECT field, value FROM `tabSingles` WHERE doctype = 'QR Scan Settings' ORDER BY field;
SELECT name, app_name FROM `tabModule Def` WHERE name = 'QR Scanner';
SELECT defvalue FROM `tabDefaultValue` WHERE parent = '__global' AND defkey = 'installed_apps';
```

---

## Adım 2: Yeni `erpnextkta` Kodunu Dağıtma

Yeni `erpnextkta` sürümünü (`erpnextkta/qr_scanner/` ve `erpnextkta/patches/v4_17_0/` dahil) sunucuya çekin.

> [!NOTE]
> Bu adımda `sites/apps.txt` dosyasını **henüz değiştirmeyin**; bir sonraki adımda sahiplik devri yamasının çalışabilmesi için mevcut ortamın hazır olması gerekir.

---

## Adım 3: Sahiplik Devrini `sites/apps.txt` Öncesinde Çalıştırma (ZORUNLU)

`sites/apps.txt` dosyasından `qr_scanner` satırını silmeden **hemen önce** sahiplik devri fonksiyonunu çalıştırın:

```bash
bench --site <site> execute erpnextkta.patches.v4_17_0.transfer_qr_scanner_module_ownership.execute
```

`bench --site <site> mariadb` ile veritabanı sahipliğinin devredildiğini doğrulayın:

```sql
SELECT name, app_name FROM `tabModule Def` WHERE name = 'QR Scanner';
-- Beklenen: app_name = 'erpnextkta'

SELECT COUNT(*) AS remaining_ia FROM `tabInstalled Application` WHERE app_name = 'qr_scanner';
-- Beklenen: 0

SELECT defvalue FROM `tabDefaultValue` WHERE parent = '__global' AND defkey = 'installed_apps';
-- Beklenen: Liste içinde 'qr_scanner' bulunmamalıdır
```

---

## Adım 4: `sites/apps.txt` Güncellemesi ve `bench migrate`

1. Önce `sites/apps.txt` yedeğini alın, ardından yalnızca `qr_scanner` satırını kaldırın:

```bash
cp sites/apps.txt sites/apps.txt.pre-qr-cutover.bak
sed -i '/^qr_scanner$/d' sites/apps.txt
cat sites/apps.txt
```

2. Veritabanı göçünü (migrate) çalıştırın:

```bash
bench --site <site> migrate
```

Bu komut sırasıyla:
- `[pre_model_sync]` `erpnextkta.patches.v4_17_0.transfer_qr_scanner_module_ownership` (idempotent doğrulama)
- DocType / Page / Workspace senkronizasyonu (`QR Scan Record`, `QR Scan Lock Log`, `QR Scan Settings`, `qr_scanner`, `qr_scanner_locked_users`, `QR Scanner` Workspace, `KTA Calisma Karti*` alanları)
- `[post_model_sync]` `erpnextkta.patches.v4_17_0.backfill_qr_scan_sync_status`
- `after_migrate` `erpnextkta.qr_scanner.setup.setup`

adımlarını eksiksiz yürütür.

---

## Adım 5: Production Build, Servis Yenileme ve Önbellek Temizliği

```bash
bench build --app erpnextkta --production
bench restart
bench --site <site> clear-cache
```

*(Opsiyonel: Tüm doğrulamalar başarıyla tamamlandıktan sonra ayrı `apps/qr_scanner` dizini bakım penceresi dışında arşivlenebilir; doğrulama bitmeden silmeyin.)*

---

## Adım 6: Veri Bütünlüğü Doğrulaması ve Bakım Modunu Kapatma

`bench --site <site> mariadb` üzerinde Adım 1 sonuçlarıyla 1:1 eşitliği ve yeni kolon backfill durumunu doğrulayın:

```sql
-- 1. Modül sahipliği
SELECT name, app_name FROM `tabModule Def` WHERE name = 'QR Scanner';
-- Beklenen: app_name = 'erpnextkta'

-- 2. DocType, Page ve Workspace varlığı
SELECT name, module FROM `tabDocType`
WHERE name IN ('QR Scan Record', 'QR Scan Lock Log', 'QR Scan Settings')
ORDER BY name;

SELECT name, module FROM `tabPage`
WHERE name IN ('qr_scanner', 'qr_scanner_locked_users')
ORDER BY name;

SELECT name, module FROM `tabWorkspace`
WHERE name = 'QR Scanner';

-- 3. Sıfır veri kaybı (Adım 1 sayımlarıyla birebir eşit olmalı)
SELECT COUNT(*) AS qr_record_count FROM `tabQR Scan Record`;
SELECT COUNT(*) AS lock_log_count FROM `tabQR Scan Lock Log`;

-- 4. qr_sync_status backfill doğrulaması (0 dönmeli)
SELECT COUNT(*) AS missing_sync_status
FROM `tabQR Scan Record`
WHERE IFNULL(qr_sync_status, '') = '';

SELECT qr_sync_status, COUNT(*) AS total
FROM `tabQR Scan Record`
GROUP BY qr_sync_status;

-- 5. Ayarların korunması ve expected_qr_length alanının varlığı
SELECT field, value FROM `tabSingles` WHERE doctype = 'QR Scan Settings' ORDER BY field;
```

Tarayıcı / Desk üzerinde smoke testlerini tamamlayın:
- `/app/qr_scanner` ve `/app/qr_scanner_locked_users` sayfalarının hatasız açıldığını doğrulayın.
- `QR Scan Settings` ve `KTA Calisma Karti Settings` (`qr_integration_enabled`) değerlerinin beklendiği gibi olduğunu kontrol edin.

Doğrulama tamamlandığında bakım modunu kapatın:

```bash
bench --site <site> set-maintenance-mode off
```

---

## Adım 7: Geri Dönüş (Rollback) Prosedürü

Beklenmeyen bir sorun oluşursa tam veri tutarlılığı için geri dönüş şu adımlarla yapılır:

1. Bakım modunun açık olduğundan emin olun:
   ```bash
   bench --site <site> set-maintenance-mode on
   ```
2. Adım 1'de alınan veritabanı ve dosya yedeğini geri yükleyin:
   ```bash
   bench --site <site> restore <adim_1_sql_backup_yolu>
   ```
3. `sites/apps.txt` dosyasını yedekten geri döndürün (`qr_scanner` satırı dahil) ve `erpnextkta` kodunu cutover öncesi sürüme alın:
   ```bash
   cp sites/apps.txt.pre-qr-cutover.bak sites/apps.txt
   ```
4. Önceki paketleri derleyip servisleri yenileyin:
   ```bash
   bench build --app erpnextkta --production
   bench build --app qr_scanner --production
   bench restart
   bench --site <site> clear-cache
   bench --site <site> set-maintenance-mode off
   ```
