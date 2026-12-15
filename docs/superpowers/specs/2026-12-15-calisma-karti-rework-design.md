# Çalışma Kartı Rework (Revizyon) Entegrasyonu — Tasarım Taslağı (Faz 2)

- **Tarih:** 2026-12-15
- **Ön Koşul / Faz 1 Tasarımı:** [2026-12-15-shopfloor-rework-design.md](file:///home/frappe/frappe-bench/apps/erpnextkta/docs/superpowers/specs/2026-12-15-shopfloor-rework-design.md)
- **Durum:** Taslak / Başlangıç Fikirleri (İkinci Faz — `/brainstorming` Bekliyor)
- **Kapsam:** `erpnextkta/kta_calisma_karti/**`, `erpnextkta/public/create-calisma-karti/**`, `erpnextkta/public/calisma-karti/**`, Shopfloor Çalışma Kartı Analitiği

---

## 1. Amaç ve Bağlam

Faz 1 tasarımında Rework İş Emirleri (`RWK-WO-.YYYY.-`) standart ERPNext `Work Order` ve `Job Card` altyapısı üzerine kurulduğu için mevcut `Çalışma Kartı` sistemi temel akışta zaten çalışabilmektedir. Ancak sahadaki operatör deneyimi, kart isimlendirme serisinin `MFG-WO` ile çakışmaması, standart `REWORK` operasyonunun alt işlem/hurda kurallarının yönetilmesi ve OEE / işçilik analizlerinde Rework süresinin normal üretim süresinden ayrıştırılması için **Faz 2** kapsamında `Çalışma Kartı` tarafında özel düzenlemeler yapılacaktır.

Bu belge, Faz 1 uygulama planından bilerek ayrılmış başlangıç fikirlerini ve ikinci faz `/brainstorming` oturumunda netleştirilecek soruları kaydetmek için oluşturulmuştur.

---

## 2. Başlangıç Fikirleri (Faz 2 Kapsam Adayları)

### 2.1. Barkod ve Manuel Kısa Giriş (`create-calisma-karti`)
- **Tam Barkod:** Basılı iş emri barkodu `RWK-WO-2026-00001` olarak okutulduğunda [barcode.py](file:///home/frappe/frappe-bench/apps/erpnextkta/erpnextkta/kta_calisma_karti/api_impl/barcode.py) zaten doğrudan `Work Order` adından bulur; ancak dönen payload'a `custom_is_rework`, `custom_rework_scope` ve `custom_rework_reason` alanları eklenmelidir.
- **Manuel Kısa Ön Ek ([utils.js](file:///home/frappe/frappe-bench/apps/erpnextkta/erpnextkta/public/create-calisma-karti/utils.js)):**
  - `2026-01110` → `MFG-WO-2026-01110` *(mevcut standart davranış korunur)*
  - `RWK-2026-00001` veya `R-2026-00001` → `RWK-WO-2026-00001`

### 2.2. Çalışma Kartı Otomatik İsimlendirme (`autoname`) Çakışma Koruması
- [calisma_karti.py](file:///home/frappe/frappe-bench/apps/erpnextkta/erpnextkta/kta_calisma_karti/doctype/calisma_karti/calisma_karti.py#L184-L192) mevcut yapıda `wo_name.split("WO-")[-1]` kullandığı için:
  - `MFG-WO-2026-00001` → `<OPR>-2026-00001-<Operasyon>-01`
  - `RWK-WO-2026-00001` → eğer düzeltilmezse yine `2026-00001` üretip standart kartla çakışabilir.
- **Önerilen Kural:** `wo_name.startswith("RWK-WO-")` ise seri anahtarında `RWK-` ön eki korunarak `<OPR>-RWK-2026-00001-<Operasyon>-01` formatı üretilir; böylece hem seri çakışması sıfırlanır hem kart numarasından Rework olduğu anlaşılır.

### 2.3. Kart Şeması, Görsel Rozet ve OEE / Analitik Ayrımı
- `Calisma Karti` DocType'ına `fetch_from: "custom_work_order.custom_is_rework"` ile otomatik dolan salt-okunur `is_rework` (`Check`) alanı (ve gerekirse `rework_scope` / `rework_reason` özet alanları) eklenmesi.
- Operatör sihirbazında (`create-calisma-karti`) ve kart görünümünde belirgin **`REWORK`** rozeti gösterilmesi.
- Çalışma Kartı listesinde ve `WorkCardAnalyticsPanel` / OEE analiz ekranlarında **Standart Üretim Süresi vs. Rework Süresi** filtresi ve ayrı KPI toplamları sunulması.

### 2.4. Standart `REWORK` Operasyonu Alt İşlem ve Hurda Eşleştirmesi
- Faz 1'de oluşturulan standart **`REWORK`** ERPNext `Operation` kaydına karşılık `KTA Calisma Karti Operasyonlari` ve `KTA Operation ERPNext Mappings` kayıtlarının eklenmesi (`get_operations_for_job_card` ve hurda malzeme grupları `get_allowed_items_with_groups` entegrasyonu).

---

## 3. Faz 2 `/brainstorming` Oturumunda Netleştirilecek Açık Sorular

1. **Alt İşlemler ve Hurda Kuralları:** `REWORK` operasyonu seçildiğinde operatörün karşısına hangi alt işlemler (`KTA Calisma Karti Operasyonlari`) ve hangi hurda grupları (`Hurda`) açılmalı? (Tüm gruplar mı, yoksa seçili mamule/özel rework kurallarına göre kısıtlı mı?)
2. **OEE ve Verimlilik Hesabı:** Rework Çalışma Kartlarında geçen süre şirket/operatör/istasyon OEE hesaplamasına dahil edilip sadece filtrelensin mi, yoksa OEE paydasından hariç tutulup ayrı *"Rework Süresi / Kalitesizlik İşçiliği"* metriği olarak mı raporlansın?
3. **`In-Process (WIP)` Rework Kartlarının Ana İş Emri Analitiğinde Görünümü:** Ana İş Emrine (`custom_parent_work_order`) bağlı `In-Process (WIP)` Rework Çalışma Kartları, `WorkCardAnalyticsPanel` ekranında ana İş Emrinin altında da toplam işçiliğe/hurda maliyetine dahil edilsin mi?
4. **Mevcut Kartların Geriye Dönük Etkilenmemesi:** Faz 1 sırasında `RWK-WO-...` için açılmış erken dönem Çalışma Kartları varsa `autoname` değişikliğinin yalnızca yeni kartlara uygulanması ve `is_rework` alanının patch ile backfill edilmesi gerekir mi?
