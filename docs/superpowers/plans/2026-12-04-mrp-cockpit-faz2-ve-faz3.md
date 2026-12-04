# KTA MRP Kokpiti — Faz 2 & Faz 3 Yol Haritası ve Uygulama Planı

- **Tarih:** 2026-12-04
- **Dal:** `feat/mrp-cockpit`
- **Ön Koşul (Faz 1 — Tamamlandı):**
  - 3 sekmeli bağımsız Vue 3 Kontrol Kulesi (`/app/mrp-cockpit`): `Malzeme & Satınalma`, `Kapasite & Üretim Özeti (Salt-Okunur)`, `Senaryo (What-If)`
  - Operasyon bazlı Shopfloor WO tüketimiyle uyumlu zaman fazlı `wo_consumption_strategy` varsayılanı
  - Gerçek `Kapasite Planı (Dengelenmiş)` / `PSW (Ham Talep)` / `Sevk Haftası` ayrımı ve `Shopfloor İş Emri Özeti`
  - Kapatılabilir sağ izlenebilirlik/detay çekmeceleri ve %100 TR/EN/DE çeviri kapsamı

---

## Faz 2: Performans, Çift Yönlü Köprü & Akıllı Kota PO Planı

### Hedef
Kokpiti günlük yüksek frekanslı satınalma operasyonlarında gecikmesiz (`< 1s` çekmece açılışı, `< 3s` snapshot) hale getirmek ve çoklu tedarikçi kota bölme ile çift yönlü navigasyonu tamamlamak.

### Kapsam & İş Kalemleri

1. **Snapshot & İzlenebilirlik Performans Optimizasyonu (`kta-mrp`)**
   - `cockpit.py` içinde `get_cockpit_snapshot()` sonucunu kullanıcı/filtre bazlı kısa ömürlü Redis önbelleğe (`frappe.cache()`, TTL ~180 sn + Manuel Yenile butonu ile cache busting) almak.
   - `get_material_traceability(item_code, filters)` çağrısının tüm `get_material_requirements()` + `build_capacity_plan()` zincirini sıfırdan ikinci kez koşturmasını engellemek:
     - Önbellekteki snapshot veya hafifletilmiş `get_gross_requirements()` + hedefli tek kalem sorgusu kullanmak (`19s → < 1s`).
     - `_build_capacity_context()` hesabını da snapshot önbelleğinden okumak.

2. **Çift Yönlü Canlı Köprü (`frontend-public`)**
   - **Tab 2 → Tab 1 (Mevcut):** ATP eksiğinden `"Satınalma Sekmesinde Aç →"` ile hammaddeye zıplama.
   - **Tab 1 → Tab 2 (Yeni):** `TraceabilityChainCard.vue` içindeki mamul kodunun yanına `"Kapasite Sekmesinde Gör →"` butonu eklemek; tıklandığında aktif sekmeyi `"Kapasite & Üretim Özeti"` (`capacity`) sekmesine çevirip ilgili grubu otomatik genişletmek (`expandedGroups`) ve o mamul + ilgili haftayı (`selectedCapacityItemCode`, `selectedCapacityWeekKey`) seçerek sağ detay çekmecesini açmak.

3. **Akıllı Çoklu Tedarikçi Kota Bölme & Taslak PO Önizleme Modalı (`kta-mrp` + `frontend-public`)**
   - Sepet (`PurchasingCartBar.vue`) üzerinden `"Taslak PO Oluştur"` tıklandığında doğrudan belge basmadan önce hafif bir **PO Önizleme & Onay Modalı** (`<Teleport to="body">`) açmak:
     - `planned_orders_by_supplier` verisine göre kotalı hammaddeleri otomatik olarak tedarikçilere paylaştırmak (`SUP-A %60`, `SUP-B %40`).
     - Kullanıcıya tedarikçi bazında gruplanmış taslak satırların miktarını, teslim tarihini (`schedule_date`) ve depo hedefini son kez düzenleme olanağı sunmak.
     - Oluşturulan taslak PO/MR numaralarını tıklanabilir `/app/purchase-order/<name>` bağlantılarıyla göstermek.

4. **İzlenebilirlik Çekmecesi Talep Kaynağı Netleştirme (`frontend-public` + `docs-i18n`)**
   - `TraceabilityDrawer.vue` / `TraceabilityChainCard.vue` bölüm başlığını `"Hammadde → Mamul / Shopfloor İş Emirleri"` yerine **`"Talep Kırılımı (Mamul · Açık WO / Planlı SO)"`** olarak güncellemek.
   - Her mamul kartına talep kaynağını tek bakışta ayırt eden rozet eklemek:
     - Aktif iş emri bulunan mamuller için **`"Açık WO"`** rozeti.
     - İş emri henüz açılmamış olup açık Müşteri Siparişinden (`Sales Order`) / planlı üretimden talep alan mamuller için **`"Planlı Üretim (Henüz WO Açılmadı)"`** rozeti (ör. yalnızca açık SO'su bulunan mamullerde karışıklığı önlemek için).
   - Yeni başlık ve rozet metinlerini `tr.csv`, `en.csv` ve `de.csv` çeviri dosyalarına eklemek.

5. **Test & Doğrulama**
   - `test_cockpit.py`: Redis cache hit/miss, `force_refresh=1` cache temizleme, çoklu tedarikçi kota split payload testleri.
   - `vitest`: `useCockpitState` sekme köprüsü ve PO önizleme modalı birim testleri.

---

## Faz 3: İleri What-If Senaryosu & Operasyonel Kısayollar

### Hedef
What-If simülasyonunu kalıcı senaryo şablonları, yeni arz şoku tipleri ve tek tıkla antrepo millileştirme kısayollarıyla uçtan uca karar destek aracına dönüştürmek.

### Kapsam & İş Kalemleri

1. **Senaryo Kaydetme & Paylaşma (`kta-mrp` + `frontend-public`)**
   - Hafif bir `KTA MRP Scenario` DocType (veya JSON bazlı kullanıcı senaryo kayıtları) ekleyerek planlamacının sık kullandığı talep/şok setlerini isimlendirip kaydedebilmesi, tekrar yükleyebilmesi ve silebilmesi.
   - *(Gerçek ERP siparişlerine/stoklarına dokunmama garantisi aynen korunur.)*

2. **Genişletilmiş Şok Tipleri & Çoklu Hafta Kapasite Grafiği (`kta-mrp` + `frontend-public`)**
   - Yeni arz şoku tipleri:
     - **Tedarik Süresi Değişimi (`lead_time_override`):** Belirli bir hammadde için LT gününü artırıp azaltarak `order_release_status` üzerindeki etkiyi anında görmek.
     - **Alternatif Tedarikçi / Kota Kaydırma:** Kota oranlarını geçici değiştirip MOQ/paket etkisini simüle etmek.
   - `WhatIfChartsPanel.vue`: Tek peak barı yerine seçili grup için **haftalık (W0..W+7) etkileşimli gruplanmış karşılaştırma grafiği** (Mevcut vs. Senaryo + hover tooltip ile adet, kapasite %, ve devir farkı).

3. **Antrepo Kurtarıcı Sinyali → Millileştirme Kısayolu (`kta-mrp` + `kta_stock` + `frontend-public`)**
   - `TraceabilityDrawer.vue` içindeki `"Antrepo Çek (qty)"` sinyali tıklandığında ilgili taslak `Purchase Receipt` (`workflow_state = 'Antrepoda'`) belgesini doğrudan listeleyip yeni sekmede açma veya izinli kullanıcı için gümrük çekim akışına yönlendirme.

4. **Otomatik Kalite & E2E Doğrulama**
   - `erpnextkta/public/mrp-cockpit/` için tam `vitest` test paketi (`PurchasingMatrix`, `CapacityContextTab`, `WhatIfTab`).
   - Portal dokümantasyonu (`erpnextkta/www/docs/mrp-cockpit.html` & `docs/mrp_cockpit.md`) ve TR/EN/DE çeviri senkronizasyonu.
