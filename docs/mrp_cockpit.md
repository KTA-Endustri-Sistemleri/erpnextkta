---
layout: default
title: "KTA MRP Kokpiti (Kontrol Kulesi) — Geliştirici ve Kullanıcı Rehberi"
---

# 🧭 KTA MRP Kokpiti (Kontrol Kulesi)

**KTA MRP Kokpiti**, mevcut 7 MRP raporunu (`Periodic Sales Orders`, `Production Start Week`, `Capacity Planning Report`, `Material Requirement`, `MRP Analysis`, `Recommended Purchase Orders`, `Work Order Planning`) ve 2 bağımsız analiz raporunu değiştirmeden çalışan; malzeme tedarik aksiyonlarını, geriye doğru izlenebilirliği (Traceability), salt-okunur kapasite özetini ve What-If senaryo simülasyonunu tek bir Vue 3 SPA arayüzünde birleştiren kontrol kulesidir.

---

## 1. Mimari Genel Bakış

### 1.1 Mevcut 7 Rapordan Bağımsızlık (Non-Breaking Tasarım)

Kokpit, hesaplama mantığını sıfırdan çoğaltmaz; `erpnextkta/kta_mrp/mrp_engine/` altındaki ortak çekirdek servisleri tüketir:

| Çekirdek Modül | Görevi | Kokpitteki Kullanımı |
| :--- | :--- | :--- |
| `settings.py` | `KTA MRP Settings` parametreleri (ufuk, dengeleme, tüketim stratejisi) | Tüm sekme ve simülasyonların başlangıç ayarları |
| `lead_time.py` | Üretim süresi ($T_{\text{prod}}$) ve sevk/transit süresi ($T_{\text{transit}}$) | Geriye izlemede sipariş-üretim tarih köprüsü |
| `demand.py` & `psw.py` | Açık Satış Siparişleri ve Üretime Başlama Haftası (PSW) | Müşteri siparişi kökeni (Pegging) |
| `capacity.py` & `leveling.py` | Kapasite yükü, Forward Scheduling, Backward Fill, Ramp-up | Salt-okunur Kapasite & Üretim Özeti sekmesi |
| `bom.py` & `supply.py` | Patlatılmış BOM, kullanılabilir depo stoku, açık PO, transit, antrepo | Malzeme & Satınalma Kontrol Kulesi |
| `netting.py` & `service.py` | Haftalık netleştirme, MOQ/paket yuvarlama ve `get_material_requirements_data` | Net ihtiyaç, Lead Time uyarısı ve Taslak PO/MR sepeti |

```
┌──────────────────────────────────────────────────────────────────────────┐
│                 KTA MRP Engine (Ortak Çekirdek Servisler)                │
│  lead_time.py · psw.py · capacity.py · leveling.py · netting.py · supply │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │ (Salt-Okunur Tüketim — 7 Rapor Bozulmaz)
                                ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                KTA MRP Kokpiti Backend API (Whitelisted)                 │
│  • get_cockpit_snapshot                                                  │
│  • get_material_traceability                                             │
│  • create_draft_purchase_orders                                          │
│  • run_what_if_simulation (In-Memory, Veritabanına Yazmaz)               │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                KTA MRP Kokpiti Vue 3 SPA (Desk Page)                     │
│  [1] Malzeme & Satınalma   [2] Kapasite & Üretim Özeti   [3] What-If     │
│  + Geriye İzleme Çekmecesi + Tedarikçi Bazlı Taslak PO / MR Sepeti       │
└──────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Temel Tasarım Kuralları

1. **Mevcut Raporlar Korunur:** 7 çekirdek raporun Python, JS, Desk route veya çıktılarında değişiklik yapılmaz.
2. **Yalnızca Taslak (Draft) Belge Üretimi:** Kokpit üzerinden oluşturulan tüm Satınalma Siparişleri (`Purchase Order`) ve Satınalma Talepleri (`Material Request`) daima `docstatus = 0` (Taslak) statüsünde kaydedilir; hiçbir zaman otomatik `submit` edilmez.
3. **Yan Etkisiz Simülasyon:** `run_what_if_simulation` canlı veritabanına kayıt yazmaz; talebi, kapasiteyi veya tedarikçi Lead Time parametrelerini bellek içinde (in-memory) kopyalayarak karşılaştırmalı (Baseline vs. What-If Delta) sonuç üretir.
4. **Ticari Gizlilik ve Anonimlik:** Örnek dokümantasyon ve test senaryolarında gerçek tedarikçi/müşteri unvanları ve özel birim fiyatlar kullanılmaz (`URUN-01`, `URUN-02`, `HAMMADDE-07`, `Tedarikçi B`, `Müşteri B`).

---

## 2. Backend API Uç Noktaları

Kokpit arayüzü, `@frappe.whitelist()` ile sunulan dört ana API uç noktası üzerinden haberleşir.

### 2.1 `get_cockpit_snapshot`

Kokpitin açılışında ve filtre değişimlerinde **Malzeme & Satınalma Kontrol Kulesi** ile **Kapasite & Üretim Özeti (Salt-Okunur)** sekmelerinin ihtiyaç duyduğu anlık görünümü döner.

- **Parametreler:**
  - `filters` *(dict | JSON string, opsiyonel)*: `from_date`, `to_date`, `supplier`, `item_group`, `search_query`, `quick_filter` (`all`, `order_now`, `urgent`, `bonded_rescue`, `gumruklemede`, `yolda`, `uyusmazlikta`, `has_po`, `sufficient`).
- **Dönüş Yapısı (Özet):**
  - `weeks`: Planlama ufku hafta kovaları (`key`, `label`, `is_current`, `start_date`).
  - `kpis`: KPI kartları (`order_now_count`, `urgent_shortage_count`, `urgent_order_total`, `bonded_rescue_count`, `dispute_count`, `bottleneck_group_count`).
  - `settings`: Aktif `KTA MRP Settings` özeti (`planning_horizon_days`, `urgent_weeks`, `wo_consumption_strategy`, `antrepo_clearance_days`).
  - `materials`: Hammadde satırları — `item_code`, `item_name`, `uom`, `free_stock`, `net_total`, `planned_order_total`, `supplier`, `suppliers_quota`, `lead_time_days`, `moq`, `pack`, `first_shortage_week`, `order_timing`, `order_timing_label`, `is_order_now`, `is_overdue`, `open_supplies`, `pegging`.
  - `capacity_groups`: Salt-okunur haftalık kapasite özeti (`item_group`, `weekly_capacity`, `max_utilization_pct`, `is_bottleneck`, `weeks`, `items`).
- **Lead Time Sipariş Zamanı Kuralı:**
  $$\text{Sipariş Açılış Tarihi} = \text{İlk Eksik İhtiyaç Tarihi} - \text{Lead Time (Gün)}$$
  Eğer $\text{Sipariş Açılış Tarihi} \le \text{Bugün}$ ise satır **`Bugün Sipariş Ver`** (`is_order_now = true`) alarm sınıfıyla işaretlenir.

### 2.2 `get_material_traceability`

Seçilen tek bir hammadde için **Hammadde → Mamul / Shopfloor İş Emri (WO) → Müşteri Siparişi (SO)** geriye izleme (Pegging) zincirini çözer.

- **Parametreler:**
  - `item_code` *(str, zorunlu)*: İzlenecek hammadde kodu (örn. `HAMMADDE-07`).
  - `filters` *(dict | JSON string, opsiyonel)*: Snapshot ile aynı planlama ufku ve grup filtreleri.
- **Dönüş Yapısı (`CockpitTraceability`):**
  - Stok & Tedarik Hattı: `actual_stock`, `reserved_stock`, `free_stock`, `net_total`, `planned_order_total`, `pipeline` (`po_kalan_total`, `yolda_total`, `gumruklemede_total`, `antrepoda_total`, `uyusmazlikta_total`) ve `open_supplies`.
  - `finished_goods`: Hammaddeyi tüketen bitmiş ürünler (`URUN-01`, `URUN-02`), `bom`, `customer_group`, `required_qty` ve bağlı iş emirleri.
  - `work_orders` (`ShopfloorWoSummary`): Bağlı açık Shopfloor `Work Order` kayıtları, üretilen/kalan miktarlar ve operasyon bazlı ilerleme (`operations`).
  - `at_risk_sales_orders` (`AtRiskSalesOrder`): İlgili mamul üretimini tetikleyen ve risk altındaki açık `Sales Order` satırları (müşteri bilgisi, teslimat tarihi, eksik miktar ve gecikme riski).
  - `capacity_context`: İlgili ürün grubunun haftalık kapasite ve tepe doluluk (`peak_utilization_pct`) bağlamı.

### 2.3 `create_draft_purchase_orders`

**Tedarikçi Sepeti** üzerinden seçilen hammadde kalemlerini tedarikçiye göre gruplayarak ERPNext üzerinde **Taslak (`docstatus = 0`)** belgeler oluşturur.

- **Parametreler:**
  - `items` *(list[dict], zorunlu)*: Sepet kalemleri (`CartDraftItem`: `item_code`, `qty`, `supplier`, `schedule_week` / tarih bilgisi).
  - `doc_type` *(str, varsayılan `"Purchase Order"`)*: `"Purchase Order"` (Taslak PO) veya `"Material Request"` (Satınalma Talebi - MR).
- **İş Kuralları & Güvenlik:**
  - `Purchase Order` veya `Material Request` için Frappe `create` yetkisi (`frappe.has_permission(..., "create")`) doğrulanır.
  - Tüm miktarlar `flt(qty) > 0` kontrolünden geçirilir; Tedarikçisi boş olan satırlar `Purchase Order` oluşturulacaksa hata ile reddedilir veya `Material Request` akışına yönlendirilir.
  - Aynı tedarikçiye ait seçili satırlar tek bir `Purchase Order` taslağında birleştirilir (tedarikçi bazlı konsolidasyon).
  - Oluşturulan belge isimleri ve bağlantıları döndürülür; hiçbir belge otomatik onaylanmaz (`docstatus == 0`).

### 2.4 `run_what_if_simulation`

Canlı veriye dokunmadan **Senaryo (What-If)** sekmesinde girilen parametre değişimlerinin MRP üzerindeki etkisini (Delta) hesaplar.

- **Parametreler:**
  - `filters` *(dict | JSON string, opsiyonel)*: Baz plan filtreleri.
  - `demand_additions` *(list[`WhatIfDemandAddition`])*: Mamul bazlı ek talep eklemeleri (`item_code`, `qty`, `week`; örn. `URUN-01` için `Müşteri B` ek siparişi).
  - `supply_shocks` *(list[`WhatIfSupplyShock`])*: Arz şokları (`expedite_bonded` veya `delay_po`, `days_shift`; örn. `Tedarikçi B` sevkiyat gecikmesi).
- **Dönüş Yapısı (`WhatIfResult`):**
  - `summary`: `impacted_materials_count`, `additional_order_amount`, `new_bottleneck_groups`, `at_risk_orders_count`.
  - `material_deltas`: Baz plana göre net ihtiyacı (`delta_net`), önerilen siparişi (`delta_order`) veya ilk eksik haftası değişen hammaddeler.
  - `capacity_comparison`: Ürün grubu bazında `baseline_peak_pct` vs. `scenario_peak_pct` ve `delta_pct` karşılaştırması.
  - `at_risk_sales_orders`: Simülasyon sonrası gecikme riski doğan müşteri siparişleri.

---

## 3. Vue 3 SPA Yapısı

Kokpit, Frappe Desk Page olarak (`erpnextkta/public/` altında) Vue 3 + TypeScript ile yapılandırılmıştır. Asset derlemesi **yalnızca** şu standart komutla yapılır:

```bash
bench build --app erpnextkta --production
```

### 3.1 Bileşen Mimarisi

```text
erpnextkta/public/mrp-cockpit/        (Desk SPA Paketi)
├── types/
│   └── cockpit.ts                    # Snapshot, Traceability, Sepet ve What-If Tip Tanımları
├── composables/
│   ├── useCockpitState.ts            # Merkezi durum yönetimi, sekmeler, API çağrıları ve sepet
│   └── useCockpitExport.ts           # Görünüm ve özet dışa aktarım yardımcıları
└── components/
    ├── CockpitHeader.vue             # Başlık, planlama ufku, filtreler ve 3 ana sekme geçişi
    ├── CockpitKpiStrip.vue           # Acil sipariş, eksik kalem ve kapasite özet şeridi
    └── purchasing/
        └── PurchasingToolbar.vue     # Arama, Lead Time aciliyet filtreleri ve sepet tetikleyicisi
```

Mantıksal görünüm katmanı şu ana bölümlerden oluşur:
- **Sekme 1 — Malzeme & Satınalma Kontrol Kulesi:** Lead Time uyarı rozetleri, net ihtiyaç listesi, Geriye İzleme (Traceability) çekmecesi ve Tedarikçi Bazlı Taslak PO / MR sepeti.
- **Sekme 2 — Kapasite & Üretim Özeti (Salt-Okunur):** Haftalık kapasite doluluk oranları ve açık İş Emri (WO) özeti.
- **Sekme 3 — Senaryo (What-If) Simülasyonu:** Canlı veriyi değiştirmeden `Senaryoyu Hesapla` akışıyla baz plan vs. simülasyon farklarının (Delta) gösterimi.

### 3.2 Çoklu Dil (i18n) ve Stil Kuralları

- Tüm Vue 3 bileşenlerinin `<script setup>` bloğunda Frappe global çeviri yardımcısı şu şekilde sarmalanır:
  ```ts
  const __ = (...args: any[]) => (window as any).__(...args);
  ```
- Kullanıcıya dönük tüm etiketler tam cümle ve Title Case standardına uygun olarak `erpnextkta/translations/tr.csv`, `en.csv` ve `de.csv` dosyalarında tutulur.
- `App.vue` içinde Frappe Desk `page-head` ve tema değişkenleriyle (`--bg-color`, `--card-bg`, `--text-color`, `--border-color`) uyumlu tam genişlikli görünüm uygulanır.

---

## 4. Kullanıcı İş Akışı (Örnek Senaryo)

1. **Acil Uyarıları Yakalama:** Kullanıcı Kokpiti açtığında **Malzeme & Satınalma** sekmesinde **`Bugün Sipariş Ver`** rozetli kalemler en üstte listelenir. Örneğin `HAMMADDE-07` için ihtiyaç W04'te oluşuyorsa ve `Tedarikçi B` temin süresi 21 günse sistem hemen bugün sipariş geçilmesi gerektiğini işaretler.
2. **Geriye İzleme ile Doğrulama:** Kullanıcı `HAMMADDE-07` satırına tıklar; açılan çekmecede ihtiyacın `URUN-01` (açık Shopfloor İş Emri kalan tüketimi) ve `URUN-02` (planlı yeni üretim) üzerinden `Müşteri B` siparişine dayandığını görür.
3. **Tedarikçi Sepeti ile Belge Üretimi:** Kullanıcı kalemi sepete ekler; MOQ/paket yuvarlamasıyla önerilen `1.500 Adet` miktarı kontrol eder ve tek tıkla **`Taslak PO Oluştur`** veya **`Satınalma Talebi (MR)`** butonunu çalıştırarak onay akışına gönderilecek taslağı açar.
4. **Kapasite ve What-If Kontrolü:** **`Kapasite & Üretim Özeti`** sekmesinden hattın salt-okunur doluluk durumunu teyit eder; gerekirse **`Senaryo (What-If)`** sekmesinde **`Senaryoyu Hesapla`** ile ek talep veya Lead Time gecikmesi etkisini canlı plana zarar vermeden test eder.
