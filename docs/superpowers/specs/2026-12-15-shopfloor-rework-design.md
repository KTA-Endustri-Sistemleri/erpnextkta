# KTA Shopfloor Rework (Revizyon) Modülü — Tasarım Belgesi

- **Tarih:** 2026-12-15
- **Hedef Dal:** `feat/shopfloor-rework`
- **Durum:** Onaylandı (Faz 1 — Uygulama Planı Hazır)
- **Kapsam:** KTA Shopfloor, WIP Muhasebesi (`151.01.002`), MRP/Raporlama Entegrasyonu *(Çalışma Kartı özel entegrasyonu Faz 2'ye ayrılmıştır: [2026-12-15-calisma-karti-rework-design.md](file:///home/frappe/frappe-bench/apps/erpnextkta/docs/superpowers/specs/2026-12-15-calisma-karti-rework-design.md))*

---

## 1. Amaç ve Bağlam

Müşteriden iade gelen, karantinaya (`190-01` / `152.02`) alınan veya üretim hattında yarımamul (`151.01.002 WIP`) aşamasındayken revizyon/tamir ihtiyacı doğan ürünlerde mevcut ERPNext standart akışları dört soruna yol açmaktadır:

1. **Döngüsel BOM Engeli ve `0 TL` Sahte Üretim:** ERPNext `BOM` yapısında mamulün kendisi alt bileşen olarak tanımlanamaz. İade kaydı girilmeden veya karantinadaki mamul tüketilmeden açılan iş emirlerinde yalnızca değişen birkaç parça tüketilmekte, mamul `0 TL` (veya eksik maliyetle) üretilmekte, ardından karantina stoğunu temizlemek için ayrı bir `Material Issue` fişi kesilmektedir.
2. **Yarımamul (WIP) İçi Revizyonlarda Çift Stoklaşma Riski:** KTA yarımamul koduyla çalışmadığı için, henüz mamul olmamış bir iş emri içindeki ürünün revizyonunda yeni mamul stoklaştırması (`FG-Only Manufacture`) yapılmamalı, yalnızca ek hammadde tüketimi ve işçilik takibi yapılıp maliyet/gider ana iş emri bağlamında izlenmelidir.
3. **Revizyon Nedeni Ayrımının Olmaması:** Müşteri talebi / mühendislik değişikliği (ECO) kaynaklı değer artıran revizyonlar ile kalite hatası kaynaklı tamir revizyonlarının 7/A muhasebe etkisi farklıdır.
4. **Seri ve İzlenebilirlik Kopukluğu:** Tüm iş emirleri `MFG-WO-.YYYY.-` altında açıldığında standart üretim iş emirleriyle rework iş emirleri sahada ve listelerde görsel/operasyonel olarak ayrışmamaktadır.

Bu tasarım, mevcut **KTA Shopfloor + WIP (`151.01.002`)** mimarisi üzerine, sahadaki söküm sonrası bildirilen parçalarla (veya ek parça olmadan yalnızca işçilikle) açılan, **`RWK-WO-.YYYY.-`** seri kodlu, çift kapsamlı (**Stoklaşmış Mamul** ve **Yarımamul / WIP İçi**), 4 geçerli senaryolu (**Finished Good × Customer/ECO**, **Finished Good × Quality Defect**, **In-Process × Quality Defect** ve **In-Process × Operational Shortage / Missing Component**), standart **`50-0000` istasyonu / `REWORK` operasyonu**, özel **`Stock Entry Type`** üçlüsü ve **`Non Conformance` (`QA-NC-*`)** bağlantılı uçtan uca bir Rework akışı kurar.

---

## 2. Hedefler, Hedef Dışı Kapsam ve Anti-Hedefler

### Hedefler
- Shopfloor Hub üzerinden iki kapsamda **Rework İş Emri** (`RWK-WO-.YYYY.-`, `custom_is_rework = 1`) açılması ve serbest bırakılması:
  1. **`Finished Good` (Stoklaşmış Mamul Revizyonu):** Seçilen kaynak depodaki (varsayılan `190-01`, diğer şirket depoları da seçilebilir) stok kontrolünden geçen mamul + varsa ek parçalar tüketilir → revizyon sonunda **yeni parti ve kutu etiketiyle** `170-1`'e mamul girişi (`Rework Manufacture`) yapılır.
  2. **`In-Process (WIP)` (Yarımamul / Hat İçi Revizyon):** Açık bir ana İş Emrine (`custom_parent_work_order`) bağlı olarak karantina mamul satırı **olmadan** yalnızca ek parçalar tüketilir (veya sadece işçilik kaydı açılır); **mamul stoklaştırması ve yeni parti girişi YAPILMAZ**, revizyon operasyonu bitince Rework İş Emri kapanır. Aynı ana İş Emrine birden fazla `In-Process (WIP)` Rework bağlanabilir.
- Kapsam × Neden matrisine göre **4 geçerli senaryo ve 7/A muhasebe ayrımı**:
  1. `Finished Good` × `Customer / ECO Revision`: Karantina mamulü + ek parçalar `Rework Material Consumption` ile `151.01.002 (WIP)`'e girer → `Rework Manufacture` ile `152.01`'e mamul maliyetine yansır (`Non Conformance` opsiyonel).
  2. `Finished Good` × `Quality Defect / Repair`: Karantina mamulü `151.01.002 (WIP)`'e girer, ek parçalar tüm operasyonlarda `Rework Material Issue` ile doğrudan `710/730` gider hesabına yazılır (`Non Conformance` zorunlu).
  3. `In-Process (WIP)` × `Quality Defect / Repair`: Ek parçalar `Rework Material Issue` ile doğrudan `Company.custom_rework_expense_account` (`710/730`) gider hesabına yazılır, ana İş Emrinin WIP havuzuna dokunulmaz (`Non Conformance` ve `custom_parent_work_order` zorunlu).
  4. `In-Process (WIP)` × `Operational Shortage / Missing Component` *(Operasyonel Eksik / Sayım Farkı)*: **Yalnızca `In-Process (WIP)` kapsamda geçerlidir** (operasyonlar arası yanlış sayım / eksik parça telafisi için; *Customer / ECO* ise `In-Process (WIP)` kapsamda yasaktır). `Non Conformance` **opsiyoneldir**, `custom_parent_work_order` **zorunludur**; ek/telafi parçalar `Rework Material Issue` ile `Company.custom_rework_shortage_account` (boşsa `custom_rework_expense_account`) `710/730` gider hesabına yazılır, ana İş Emrinin WIP havuzuna dokunulmaz.
- Ek hammadde **olmadan** da sadece işçilik/yeniden işlem/test amaçlı Rework açılabilmesi.
- **`Quality > Non Conformance` (`QA-NC-*`)** bağlantısı: `Quality Defect / Repair` modunda zorunlu, `Finished Good × Customer / ECO Revision` ve `In-Process × Operational Shortage / Missing Component` modlarında opsiyonel olarak bağlanması (yalnızca `Open` durumdaki kayıtlar seçilebilir — NC ancak rework tamamlandıktan sonra `Resolved` kapatılmalıdır).
- Karantina / kaynak depo mamul tüketiminde **FIFO öncelikli hibrit parti yönetimi**: Parti seçilirse seçilen parti, seçilmezse seçili depodan FIFO; oluşturma ve serbest bırakmada zorunlu stok yeterliliği kontrolü.
- Standart **`50-0000 Rework / Tamir İstasyonu`** ve **`REWORK`** ERPNext operasyonu (`Operation`) ile `Job Card`, Teyit ve CORS iptali (`ReversalService`) ile tam uyum.
- Özel **`Stock Entry Type`** üçlüsü (`Rework Material Consumption`, `Rework Material Issue`, `Rework Manufacture`) ile hareketlerin standart üretimden ve **`Scrap for Manufacturing`** (üretim/rework hurdası) fişlerinden ayrıştırılması.
- İlave hammaddelerin MRP rezervasyonuna (`Bin.reserved_qty_for_production`) her iki kapsamda da girmesi; mamul arzı ve haftalık kapasite raporlarında ise **yalnızca `Finished Good` Rework** iş emirlerinin dahil edilip `In-Process (WIP)` rework'lerin hariç tutulması (`material_requirement.py` `wo_plan` düşümünde ise tüm Rework WOlardan bağımsız tam BOM patlatmanın korunması).

### Hedef Dışı Kapsam (Non-Goals)
- Yeni bir üst sarmalayıcı DocType (ör. `KTA Rework Order`) oluşturulmayacaktır.
- Standart ERPNext çekirdek dosyaları (`apps/erpnext/**`) değiştirilmeyecektir.
- İade irsaliyesi (`Delivery Note Return`) ve iade faturası (`Sales Invoice Return`) hesap korumaları bu kapsamın dışındadır (`fix/accounting-7a-guards` dalında çözülmüştür).
- Sistem otomatik olarak `Non Conformance` kaydı üretmeyecektir; kalite ekibinin mevcut açtığı kayıt seçilir.
- Rework sırasında kurtarılamayıp tamamen hurdaya ayrılan adetler veya bozuk hammaddeler için yeni bir hurda fiş tipi ya da teyit içi ek `Hurda Miktar` alanı eklenmeyecektir; mevcut **`Scrap for Manufacturing`** fişi kullanılır (Faz 1'de kısmi sağlam çıkışta mevcut *"Son Teyit (Kalanı Kapat)"* short-close mekanizması işler).
- İş istasyonu saat bazlı yeni bir kapasite motoru yazılmayacaktır (mevcut `Item Group` haftalık adet kapasitesi modeli korunur).
- **`Çalışma Kartı` özel entegrasyonu (Faz 2'ye ayrılmıştır):** `KTA Calisma Karti Operasyonlari` / `KTA Operation ERPNext Mappings` eşleştirmesi, `calisma_karti.py` `autoname` (`RWK-` ön eki koruması), `create-calisma-karti/utils.js` kısa ön ek desteği, `Calisma Karti.is_rework` alanı ve Çalışma Kartı OEE / analitik rozetleri ayrı bir Faz-2 tasarımında ele alınacaktır ([2026-12-15-calisma-karti-rework-design.md](file:///home/frappe/frappe-bench/apps/erpnextkta/docs/superpowers/specs/2026-12-15-calisma-karti-rework-design.md)). Faz 1 `RWK-WO-.YYYY.-` iş emri serisini oluşturur; mevcut genel `Çalışma Kartı` akışı bu iş emirleriyle çalışmaya devam eder.

### Anti-Hedefler (Anti-Goals)
- Karantinada gerçek maliyeti olan bir mamulün `0 TL` değerle stoka alınması kabul edilemez.
- `In-Process (WIP)` bir rework iş emrinden (içine BOM'un son operasyonu eklense dahi) mamul stoklaştırması (`152.01`) yapılmasına kesinlikle izin verilmez; ayrıca `In-Process (WIP)` kapsamda `Customer / ECO Revision` seçilerek ana İş Emrine WIP maliyeti enjekte edilmesine izin verilmez.
- Revizyon işlemlerinin doğrudan `620.01` (SMM) hesabına yazılması veya sonradan manuel `Material Issue` ile stok temizliği gerektirmesi başarısızlık sayılır.
- `Repack` fişlerinin içine hammadde tüketimi karıştırılmayacaktır.
- Rework iş emirlerinin ek hammadde ihtiyacının MRP'den gizlenmesi veya `material_requirement.py` içinde tam BOM patlatmayı baskılaması kabul edilemez.

---

## 3. Kısıtlar

- **ERPNext Çekirdek Kısıtları:**
  - `Work Order.bom_no` şemada zorunludur (`reqd = 1`) ve standart `BOM` kendi kendini alt bileşen olarak kabul etmez.
  - `Work Order.validate_operations()` her operasyon satırında `time_in_mins > 0` ve `workstation` gerektirir.
  - `StockEntry.validate_work_order()` `Material Issue` fişlerinde `work_order` alanını temizler/reddeder.
- **Adlandırma ve Seri Çakışması Kuralı:**
  - Tüm özel alan (`Custom Field`) ve seçenek adları İngilizce (`snake_case` / Title Case) olmalıdır.
  - Rework iş emirleri **`RWK-WO-.YYYY.-`** serisini kullanır (`SFG` yarı-mamul üretimini çağrıştırdığı ve KTA yarımamul kodu kullanmadığı için **`RWK`** tercih edilmiştir).
  - *(Not: `calisma_karti.py` otomatik adlandırmada `RWK-` ön ekinin korunması ve `create-calisma-karti` kısa kod ayrımı Faz 2 belgesine aktarılmıştır.)*
- **Muhasebe Hesap Tipi Kuralı:** Kullanılan WIP ve rework gider hesapları grup dışı (`is_group = 0`) ve `Stock` tipinde olmayan (`account_type != "Stock"`) şirket hesapları olmalıdır.

---

## 4. Değerlendirilen Yaklaşımlar

| Yaklaşım | Özet | Artı / Eksi | Karar |
|---|---|---|---|
| **Yaklaşım 1: Yerleşik Rework `Work Order` (`RWK-WO-.YYYY.-`)** | Mevcut `Work Order` üzerinde `custom_is_rework`, `custom_rework_scope`, `custom_rework_reason`, `custom_non_conformance`, `custom_parent_work_order` alanlarıyla her iki rework kapsamı yönetilir. | Mevcut `Job Card`, Çalışma Kartı, CORS, yeni parti/etiket ve WIP motorunu doğrudan kullanır; bakım maliyeti düşüktür. Kalite kök neden/onay bilgisi zaten aktif kullanılan standart `Non Conformance` ile çözülür. | **Seçildi** |
| **Yaklaşım 2: Ayrı `KTA Rework Order` + Arka Planda `Work Order`** | Önce ayrı bir belge açılır, onaylanınca `Work Order` üretir. | İki belge arası durum/iptal senkronizasyonu ve yeni rol/izin matrisi gerektirir; mevcut `Non Conformance` varlığı bunu gereksiz kılar. | Elendi |
| **Yaklaşım 3: `Repack` ile Revizyon** | Aynı `Stock Entry (Repack)` içinde karantina mamul + hammadde tüketilip mamul üretilir. | İş Emri / Çalışma Kartı / işçilik takibi olmaz, `In-Process (WIP)` senaryosunu çözmez ve `Repack` tanımını kirletir. | Elendi |

---

## 5. Veri Modeli, Seri ve Özel Alanlar

### 5.1. İş Emri Serisi (`Work Order.naming_series`)
- `Work Order-naming_series-options` Property Setter değeri `MFG-WO-.YYYY.-\nRWK-WO-.YYYY.-` olarak güncellenir.
- Rework iş emri oluşturulurken `naming_series = "RWK-WO-.YYYY.-"` otomatik atanır; standart iş emirleri `MFG-WO-.YYYY.-` olarak kalır.

### 5.2. `Company` Özel Alanları
- `custom_rework_expense_account` (`Link -> Account`, `insert_after: "custom_wip_consumption_account"`):
  - *Quality Defect / Repair* modunda ek tüketilen parçaların yazılacağı `710/730` rework gider hesabıdır (zorunlu; ayrıca *Operational Shortage / Missing Component* için varsayılan geri dönüş hesabıdır).
- `custom_rework_shortage_account` (`Link -> Account`, optional, `insert_after: "custom_rework_expense_account"`):
  - *Operational Shortage / Missing Component* modunda telafi/eksik parçaların yazılacağı opsiyonel `710/730` gider hesabıdır (ör. `710.20 - Envanter Düzeltme Giderleri` veya ayrı bir `730` üretim sapması alt hesabı).
  - Boş bırakılırsa otomatik olarak `custom_rework_expense_account` kullanılır.
  - Her iki alan için `Company.validate` (`overrides/company_wip_validation.py`) seçilen hesabın aynı şirkete ait, `is_group = 0` ve `account_type != "Stock"` olduğunu doğrular.

### 5.3. `Work Order` Özel Alanları
- `custom_is_rework` (`Check`, default `0`, insert sonrası `read_only = 1`)
- `custom_rework_scope` (`Select`, options: `\nFinished Good\nIn-Process (WIP)`, `depends_on: "eval:doc.custom_is_rework"`, `mandatory_depends_on: "eval:doc.custom_is_rework"`)
- `custom_rework_reason` (`Select`, options: `\nCustomer / ECO Revision\nQuality Defect / Repair\nOperational Shortage / Missing Component`, `depends_on: "eval:doc.custom_is_rework"`, `mandatory_depends_on: "eval:doc.custom_is_rework"`):
  - `Finished Good` kapsamda: **`Customer / ECO Revision`** veya **`Quality Defect / Repair`** seçilebilir (`Operational Shortage / Missing Component` sunucu tarafı `validate()`'de reddedilir).
  - `In-Process (WIP)` kapsamda: **`Quality Defect / Repair`** veya **`Operational Shortage / Missing Component`** seçilebilir (`Customer / ECO Revision` sunucu tarafı `validate()`'de reddedilir).
- `custom_non_conformance` (`Link -> Non Conformance`, `depends_on: "eval:doc.custom_is_rework"`, `mandatory_depends_on: "eval:doc.custom_is_rework && doc.custom_rework_reason == 'Quality Defect / Repair'"`):
  - `Quality Defect / Repair` modunda (her iki kapsamda da) zorunludur; `Finished Good × Customer / ECO Revision` ve `In-Process × Operational Shortage / Missing Component` modlarında opsiyoneldir.
  - Seçim listesi ve oluşturma/onay doğrulaması yalnızca `status == "Open"` kayıtları kabul eder (NC kaydı rework tamamlandıktan sonra `Resolved` yapılmalıdır; ancak zaten onaylanmış bir Rework WO üzerinde NC sonradan `Resolved` olduğunda WO güncelleme/kapanış işlemleri engellenmez).
- `custom_parent_work_order` (`Link -> Work Order`, `depends_on: "eval:doc.custom_is_rework && doc.custom_rework_scope == 'In-Process (WIP)'"`, `mandatory_depends_on: "eval:doc.custom_is_rework && doc.custom_rework_scope == 'In-Process (WIP)'"`):
  - Yalnızca *Yarımamul (WIP) İçi* kapsamda zorunludur (`Finished Good` kapsamda boş bırakılır/yasaktır); onaylı (`docstatus = 1`), rework olmayan (`custom_is_rework = 0`) ve `status IN ("Not Started", "In Process")` olan bir ana İş Emri seçilir.
  - Aynı ana İş Emrine birden fazla `In-Process (WIP)` Rework İş Emri bağlanabilir.
- `custom_rework_source_warehouse` (`Link -> Warehouse`, `depends_on: "eval:doc.custom_is_rework && doc.custom_rework_scope == 'Finished Good'"`, `mandatory_depends_on: "eval:doc.custom_is_rework && doc.custom_rework_scope == 'Finished Good'"` — varsayılan `190-01`, şirkete ait herhangi bir grup dışı depo seçilebilir)
- `custom_rework_source_batch` (`Link -> Batch`, optional, `depends_on: "eval:doc.custom_is_rework && doc.custom_rework_scope == 'Finished Good'"` — seçilirse belirli kaynak deposu partisi, boş bırakılırsa FIFO)

### 5.4. `Work Order Item` Özel Alanları
- `custom_is_rework_base_item` (`Check`, default `0`): `Finished Good` rework'te kaynak depodan çekilecek mamul satırını (`item_code == wo.production_item`) ek parçalardan ayırır. `In-Process (WIP)` rework'te bu satır bulunmaz.
- `custom_source_batch` (`Link -> Batch`, optional): Satır düzeyinde opsiyonel parti kilidi sağlar (boşsa FIFO uygulanır).

### 5.5. `Stock Entry` Özel Alanı
- `custom_rework_work_order` (`Link -> Work Order`, read-only):
  - *Quality Defect / Repair* ve *Operational Shortage / Missing Component* modlarında oluşturulan `Rework Material Issue` fişlerinde (ERPNext `work_order` alanını temizlediği için) ve isteğe bağlı olarak `RWK-WO` kaynaklı `Scrap for Manufacturing` fişlerinde kaynak Rework İş Emrini izlemek için kullanılır.

### 5.6. Standart `50-0000` İstasyonu ve `REWORK` Operasyonu
- Migration patch ile idempotent olarak şu iki standart kayıt tanımlanır:
  1. **`Workstation` (`50-0000 Rework / Tamir İstasyonu`):** Mevcut `10/20/30/40` hat numaralandırmasının devamı olarak oluşturulur; rework işçiliği normal kesme/pres/montaj/enjeksiyon istasyonlarının performans ve kapasite verilerini kirletmez (istenirse modalda farklı bir istasyon seçilebilir).
  2. **`Operation` (`REWORK`):** Varsayılan istasyonu `50-0000 Rework / Tamir İstasyonu` ve varsayılan süresi `15` dakika (`time_in_mins = 15`) olarak tanımlanır (modalda düzenlenebilir).
- İstenirse modalda standart `REWORK` operasyonuna ek veya alternatif olarak ürünün aktif BOM operasyonlarından da seçim yapılabilir. *(Çalışma Kartı alt işlem / hurda eşleştirmesi Faz 2'ye bırakılmıştır.)*

### 5.7. Yeni `Stock Entry Type` Üçlüsü ve `Scrap for Manufacturing` İlişkisi
Migration / `setup` ile idempotent olarak oluşturulan ve `Stock Entry` üzerinde `se.set_stock_entry_type()` çağrılmadan (`Return from Production Supply` deseni) atanan 3 yeni tip:

| `Stock Entry Type` | Çekirdek `purpose` | `custom_etiket_basilabilir` | Kullanım Amacı |
|---|---|---|---|
| **`Rework Material Consumption`** | `Material Consumption for Manufacture` | `0` | `Finished Good` rework'te karantina/kaynak depo mamulü + *Customer / ECO* ek hammaddelerinin `151.01.002 (WIP)` tüketimi. |
| **`Rework Material Issue`** | `Material Issue` | `0` | *Quality Defect / Repair* (`custom_rework_expense_account`) ve *Operational Shortage / Missing Component* (`custom_rework_shortage_account` veya boşsa `custom_rework_expense_account`) ek/telafi hammaddelerinin doğrudan `710/730` gider hesabına çıkışı. |
| **`Rework Manufacture`** | `Manufacture` | `1` (`custom_etiket_sablonu = "İş Emri Etiketi"`) | `Finished Good` rework son operasyonunda `170-1` deposuna yeni parti ve kutu etiketiyle revize mamul girişi. |

- **Hurda Politikası:** Üretim ve rework sırasında kurtarılamayarak hurdaya ayrılan ürün/hammadde çıkışları için mevcut **`Scrap for Manufacturing`** (`purpose = Material Issue`) tipi kullanılmaya devam edilir; yeni ayrı bir hurda tipi oluşturulmaz. Kısmi sağlam çıkışta (ör. 100 adedin 95'i sağlam, 5'i kurtarılamaz hurda) operatör `95` sağlam ile **"Son Teyit (Kalanı Kapat)"** yapar, kurtarılamayan `5` adet (ve harcandıysa ilgili ek parçalar) `Scrap for Manufacturing` ile hurdaya çıkarılır.

---

## 6. Operasyon, Tüketim ve Muhasebe Mimarisi

### 6.1. İş Emri Oluşturma (`create_rework_work_order`) ve `KTAWorkOrder`
1. **Oluşturma Girdileri:**
   - `rework_scope`: `"Finished Good"` | `"In-Process (WIP)"`
   - `rework_reason`: `"Customer / ECO Revision"` (yalnızca `Finished Good`) | `"Quality Defect / Repair"` (her iki kapsam) | `"Operational Shortage / Missing Component"` (yalnızca `In-Process (WIP)`)
   - `non_conformance`: *Quality Defect* için zorunlu, *Finished Good × Customer / ECO* ve *In-Process × Operational Shortage* için opsiyonel
   - `parent_work_order`: *In-Process (WIP)* için zorunlu (`Finished Good` için boş olmalı; seçildiğinde `item_code` otomatik doldurulur ve aynı ana WO'ya birden fazla rework açılabilir)
   - `item_code`, `qty`, `source_warehouse` (yalnızca `Finished Good` için, varsayılan `190-01` — tüm şirket depoları seçilebilir), `source_batch` (opsiyonel, boşsa FIFO), `fg_warehouse` (varsayılan `170-1`)
   - `operations`: Varsayılan olarak standart **`REWORK`** operasyonu (`50-0000 Rework / Tamir İstasyonu`, `15` dk — kullanıcı modalda değiştirebilir veya ilgili BOM operasyonunu — ör. `OP10` — seçip ekleyebilir)
   - `extra_items`: **Opsiyoneldir** (hem `Finished Good` hem `In-Process (WIP)` kapsamda ek hammadde olmadan yalnızca işçilikli rework açılabilir). Varsa sahadan bildirilen ilave/telafi hammaddeler (`item_code`, `qty`, `source_warehouse`, `operation`) eklenir.
2. **`required_items` Yapısı:**
   - `bom_no` çekirdek `reqd = 1` kuralı için ürünün aktif varsayılan BOM'una bağlanır (`skip_transfer = 1`, `custom_is_rework = 1`, `naming_series = "RWK-WO-.YYYY.-"`).
   - `Finished Good` kapsamda: 1 adet `custom_is_rework_base_item = 1` kaynak depo mamul satırı + varsa `extra_items` satırları (`custom_is_rework_base_item = 0`) eklenir.
   - `In-Process (WIP)` kapsamda: Karantina mamul satırı **eklenmez**; yalnızca varsa `extra_items` (`custom_is_rework_base_item = 0`) eklenir (ek parça yoksa `required_items` boş kalabilir — teyitte `Stock Entry` oluşturulmadan yalnızca `KTA Production Confirmation` ve ilerleme kaydedilir).
3. **`KTAWorkOrder` Override ve Ana İş Emri Yaşam Döngüsü Kuralları:**
   - `set_required_items(self, reset_only_qty=False)`: `cint(self.get("custom_is_rework")) == 1` iken BOM'dan satır yenilemeyi atlar (`reset_only_qty=True` iken oranlı miktar günceller).
   - `validate()`: Yukarıdaki kapsam × neden matrisini (`In-Process + Customer / ECO` ve `Finished Good + Operational Shortage / Missing Component` reddedilir), `non_conformance` (*Quality Defect* için zorunlu; yeni/taslak oluşturma ve onayda seçildiğinde `status == "Open"` şartıyla), `parent_work_order`, `source_warehouse`, `source_batch` item eşleşmesini ve `Company.custom_rework_expense_account` (ile varsa `custom_rework_shortage_account`) tanımını denetler.
   - **Zorunlu Kaynak Stok Kontrolü (`Finished Good`):** İş Emri oluşturulurken ve onaylanırken (`on_submit`) seçilen `custom_rework_source_warehouse` (ve belirtilmişse `custom_rework_source_batch`) içinde istenen `qty` kadar kullanılabilir fiili stok (`Bin` / `Batch` bakiyesi) bulunup bulunmadığı zorunlu kontrol edilir.
   - **Ana İş Emri (`custom_parent_work_order`) Korumaları:**
     - **İptal Engeli:** Kendisine bağlı onaylı (`docstatus = 1`) Rework İş Emri varken ana İş Emrinin iptal edilmesi (`on_cancel` / `before_cancel`) **engellenir** (önce bağlı Rework WO'lar iptal edilmelidir).
     - **Tamamlama Uyarısı (Engellemez):** Ana İş Emri tamamlanırken bağlı `In-Process (WIP)` Rework WO'lardan hâlâ açık (`Not Started` / `In Process`) olanlar varsa kullanıcıya bilgilendirici **uyarı gösterilir, ancak tamamlama engellenmez** (`In-Process` Rework tüketimleri `710/730` giderine yazıldığı için ana WO WIP'ini açık bırakmaz).

### 6.2. Yürütme, Backflush ve 4 Senaryolu 7/A Muhasebesi

```
[Rework WO (RWK-WO-.YYYY.-)]
   │
   ├──► 1) Finished Good × Customer / ECO Revision (Örn. 190-01 -> 170-1)
   │      ├── Karantina/Kaynak Mamul + Ek Hammaddeler (varsa):
   │      │     Rework Material Consumption -> Borç: 151.01.002 (WIP) | Alacak: 152.02 / 150.01.004
   │      └── Son Operasyon Teyidi (custom_rework_scope == "Finished Good"):
   │            Rework Manufacture (FG-Only) -> Borç: 152.01 (MAMÜLLER) | Alacak: 151.01.002 (WIP)
   │            (+ Yeni Batch & İş Emri Etiketi)
   │
   ├──► 2) Finished Good × Quality Defect / Repair (Örn. 190-01 -> 170-1)
   │      ├── Karantina/Kaynak Mamul (custom_is_rework_base_item=1):
   │      │     Rework Material Consumption -> Borç: 151.01.002 (WIP) | Alacak: 152.02
   │      ├── Ek Hammaddeler (varsa, TÜM operasyonlarda idx=1,2,...):
   │      │     Rework Material Issue -> Borç: 710/730 (custom_rework_expense_account) | Alacak: 150.01.004
   │      └── Son Operasyon Teyidi (custom_rework_scope == "Finished Good"):
   │            Rework Manufacture (FG-Only) -> Borç: 152.01 (MAMÜLLER) | Alacak: 151.01.002 (WIP)
   │            (+ Yeni Batch & İş Emri Etiketi — yalnızca kaynak mamul maliyeti devreder)
   │
   ├──► 3) In-Process (WIP) × Quality Defect / Repair (Ana İş Emri İçi — NC Zorunlu)
   │      ├── Karantina Mamul Satırı YOK
   │      ├── Ek Hammaddeler (varsa, TÜM operasyonlarda idx=1,2,...):
   │      │     Rework Material Issue (custom_confirmation + custom_rework_work_order)
   │      │       -> Borç: 710/730 (custom_rework_expense_account) | Alacak: 150.01.004
   │      │     (Ek hammadde yoksa Stock Entry oluşmaz, yalnızca işçilik/teyit kaydedilir.)
   │      └── Son Operasyon Teyidi (BOM son operasyonu eklense dahi!):
   │            Rework Manufacture ÇALIŞMAZ; yeni Batch/Etiket üretilmez.
   │            Rework WO miktarı tamamlanınca WO "Completed" durumuna geçer.
   │
   └──► 4) In-Process (WIP) × Operational Shortage / Missing Component (Operasyonel Eksik — NC Opsiyonel)
          ├── Karantina Mamul Satırı YOK
          ├── Telafi / Eksik Hammaddeler (TÜM operasyonlarda idx=1,2,...):
          │     Rework Material Issue (custom_confirmation + custom_rework_work_order)
          │       -> Borç: 710/730 (custom_rework_shortage_account || custom_rework_expense_account)
          │       -> Alacak: 150.01.004
          └── Son Operasyon Teyidi (BOM son operasyonu eklense dahi!):
                Rework Manufacture ÇALIŞMAZ; yeni Batch/Etiket üretilmez.
                Rework WO miktarı tamamlanınca WO "Completed" durumuna geçer.
                (Ana mamul girişi, ana İş Emri tamamlandığında yapılır.)
```

#### Kritik Teknik Kurallar
1. **Kapsam Odaklı Stoklaşmama Güvencesi (`In-Process (WIP)`):**
   - `ConfirmationService` ve `BackflushService`, `Rework Manufacture` (`create_finished_goods_entry()`) çağrısına **operasyon adına veya son satır olmasına bakarak değil**, `wo.custom_rework_scope == "Finished Good"` şartına bakarak karar verir. Böylece `In-Process (WIP)` Rework içine BOM'un final operasyonu (örn. Paket/Test) eklense dahi **mamul girişi kesinlikle tetiklenmez**; yalnızca `Work Order Operation.completed_qty` ve `Work Order.produced_qty` ilerleme/kapanış amacıyla güncellenir (`KTAWorkOrder.get_status()` Rework İş Emrini `Completed` yapar).
2. **Çoklu Operasyonda (`idx = 1, 2, ...`) `Rework Material Issue` Gider Yönlendirmesi:**
   - Hem `Quality Defect / Repair` hem `Operational Shortage / Missing Component` modunda `custom_is_rework_base_item = 0` ek/telafi hammaddelerin ayrıştırılması ve `Rework Material Issue` (`710/730`) yönlendirmesi **yalnızca son operasyonda değil tüm operasyonlarda (`idx = 1, 2, ...`)** uygulanır. İlk veya ara operasyonlarda tüketilen ek hammaddeler hiçbir zaman `151.01.002 (WIP)` hesabına sızmaz. Hesap seçimi:
     - `Quality Defect / Repair` → `Company.custom_rework_expense_account` (boşsa hata)
     - `Operational Shortage / Missing Component` → `Company.custom_rework_shortage_account` yoksa `Company.custom_rework_expense_account` (ikisi de boşsa hata).
3. **`Rework Material Issue` ve `consumed_qty` Senkronu:**
   - `Rework Material Issue` fişleri `work_order` boş, `custom_confirmation` ve `custom_rework_work_order` dolu olarak kesilir ve özel `stock_entry_type` korunması için `se.set_stock_entry_type()` çağrılmaz; `BackflushService` ilgili `Work Order Item.consumed_qty` değerini artırır ki sonraki kısmi teyitlerde aynı parçalar mükerrer çıkış yapılmasın.
4. **Sadece İşçilikli Rework (Ek Hammadde Yok):**
   - `extra_items` boş olan bir `In-Process (WIP)` Rework teyidinde `BackflushService` malzeme fişi oluşturmaz (`None` döner), `KTA Production Confirmation` kaydı ve operasyon ilerlemesi normal işler. `Finished Good` kapsamda ise yalnızca `custom_is_rework_base_item = 1` kaynak mamul `Rework Material Consumption` → `Rework Manufacture` akışı çalışır.
5. **FIFO Öncelikli Hibrit Kaynak Parti Seçimi (`Finished Good`):**
   - `custom_source_batch` (satırda veya `wo.custom_rework_source_batch`) belirtilmişse o parti tüketilir; belirtilmemişse ERPNext FIFO `Serial and Batch Bundle` (`Outward`, `based_on="FIFO"`) üzerinden seçilen kaynak depodaki en eski parti otomatik düşülür.
6. **CORS İptali (`ReversalService`):**
   - Tüm fişler `custom_confirmation = conf_doc.name` ile bağlı olduğundan CORS iptali hem `Rework Material Consumption` hem `Rework Material Issue` hem varsa `Rework Manufacture` fişlerini geri alır ve `Work Order Item.consumed_qty` / Rework İş Emri durumunu eski haline döndürür.

---

## 7. MRP ve Raporlama Davranışı

| Rapor / Alan | `Finished Good` Rework | `In-Process (WIP)` Rework | Açıklama |
|---|---|---|---|
| **`mrp_analysis` & `material_requirement` (`Bin.reserved_qty_for_production`)** | **Dahil (Ek Hammaddeler)** | **Dahil (Ek Hammaddeler)** | İş emri serbest bırakılınca ek parçalar (`custom_is_rework_base_item = 0`) hammadde rezervasyonuna otomatik girer. Karantina mamul satırı ise `190-01` (`is_rejected_warehouse = 1`) deposunda olduğu için MRP kullanılabilir stoğu etkilemez. |
| **`material_requirement.py` (`wo_plan` düşümü)** | **Hariç** | **Hariç** | `total_planned_production = max(0, planned_qty - wo_qty)` hesabında rework WO miktarı düşülmez; aksi halde az parça içeren rework WO'lar tam BOM hammadde patlatmasını yanlışlıkla baskılar. |
| **`capacity_planning_report`** | **Dahil** | **Hariç** | `Finished Good` rework mevcut `Item Group` haftalık adet kapasitesini tüketir (filtre ile ayrılabilir); `In-Process (WIP)` rework ise yeni mamul üretmediği için kapasitede çift sayılmaz. |
| **`work_order_planning`, `production_start_week`, `production_pipeline_analysis`, `periodic_sales_orders`** | **Dahil (Filtreli: `All / Standard / Rework`)** | **Hariç** | `Finished Good` rework satılabilir mamul stoğuna (`170-1`) dönüşeceği için arz/planlamada filtrelenebilir şekilde yer alır; `In-Process (WIP)` rework mamul üretmediği için kesinlikle hariç tutulur. |
| **`KTA WIP Valuation Report` & Shopfloor Raporları** | **Dahil (`REWORK` rozeti)** | **Dahil (`REWORK` rozeti + Ana WO referansı)** | `RWK-WO` rozeti, revizyon kapsamı/nedeni ve `Rework Material Issue` (`710/730`) gider tutarı izlenebilir; ana WO'nun `151.01.002` WIP dengesi şeffaf kalır. |

---

## 8. Shopfloor Hub UI Tasarımı

`WorkOrders` sekmesinde **"Yeni İş Emri"** yanında ayrı bir **"Yeni Rework İş Emri"** butonu bulunur. Modal içinde kapsam seçimine göre alanlar dinamik olarak açılır/kapanır:

```text
+-----------------------------------------------------------------------+
|  Yeni Rework (Revizyon) İş Emri                                  [X]  |
+-----------------------------------------------------------------------+
|  Rework Kapsamı *:   (o) Stoklaşmış Mamul  ( ) Yarımamul (WIP) İçi    |
|  Revizyon Nedeni *:  [ Kalite Hatası / Tamir (v) ]                    |
|    (Stoklaşmış: Customer/ECO veya Kalite Hatası |                      |
|     Yarımamul WIP: Kalite Hatası veya Operasyonel Eksik)              |
|  Uygunsuzluk (NC) *: [ QA-NC-38045 - Kontak Hatası (v) ] (Yalnızca Open) |
|    (Yalnızca "Kalite Hatası / Tamir" modunda zorunludur)               |
|                                                                       |
|  [Finished Good ise]                                                  |
|    Mamul *:          [ 8718650921 - ... ]   Miktar *: [ 117 ]         |
|    Kaynak Depo *:    [ 190-01 ÜRÜN - KTA (v) ] (Mevcut Stok: 117 Adet)|
|    Kaynak Parti:     [ Otomatik FIFO (Seçilmezse) (v) ]               |
|    Hedef Depo *:     [ 170-1 ÜRETİM - KTA ]                           |
|  [In-Process (WIP) ise]                                               |
|    Ana İş Emri *:    [ MFG-WO-2026-05812 - 8718650921 (In Process) ]  |
|    Miktar *:         [ 25 ] (Mamul girişi yapılmaz, sadece rework)    |
|                                                                       |
|  Operasyonlar *:                                                      |
|   [x] REWORK (50-0000 Rework / Tamir İstasyonu / 15 dk — Düzenlenebilir)|
|   [ ] OP20 - Test & Ayar   [ ] OP30 - Paket (İsteğe bağlı BOM ops)    |
|                                                                       |
|  İlave Kullanılacak Hammaddeler (Opsiyonel — boşsa sadece işçilik):   |
|   +------------------+--------+-------------------+------------+---+  |
|   | Hammadde         | Miktar | Kaynak Depo       | Operasyon  |   |  |
|   +------------------+--------+-------------------+------------+---+  |
|   | 10040134         | 117    | 1510 AKIS / SU    | REWORK     | x |  |
|   +------------------+--------+-------------------+------------+---+  |
|   [+ Hammadde Ekle]                                                   |
|                                                                       |
|                                    [ İptal ]  [ Taslak Rework Oluştur]|
+-----------------------------------------------------------------------+
```

- **Teyit Ekranı (`ConfirmationPanel.vue`):** `In-Process (WIP)` Rework'te son operasyon seçildiğinde standart *"Bu son operasyondur: Teyit verildiğinde mamul girişi yapılacaktır."* uyarısı yerine **"Yarımamul Rework: Yalnızca ek tüketim / işçilik kaydedilir, mamul stok girişi yapılmaz."** notu gösterilir.
- **Rozet ve Filtreler:** Listelerde (`WorkOrderSidebar`, `WorkOrderReleasePanel`, `WipValuationReport`) `RWK-WO` iş emirleri **`REWORK`** rozeti + kapsam/neden etiketiyle gösterilir ve **`Tümü / Standart / Rework`** filtresi eklenir.

---

## 9. Güvenlik, Migrasyon ve Test Stratejisi

- **Migrasyon & Fixture:** Yeni `Custom Field` kayıtları, `Work Order-naming_series-options` Property Setter'ı, standart **`50-0000 Rework / Tamir İstasyonu`** + **`REWORK`** `Operation` kaydı ve 3 yeni `Stock Entry Type` (`Rework Material Consumption`, `Rework Material Issue`, `Rework Manufacture`) idempotent bir patch ve `fixtures/custom_field.json` ile yönetilir.
- **Yetkilendirme:** Yeni API uç noktaları (`create_rework_work_order`, `get_rework_source_stock`, `search_non_conformances`, `search_active_parent_work_orders`) `frappe.has_permission("Work Order", ...)` kontrolü yapar.
- **Test Planı (`test_rework_work_order.py` + `test_rework_service.py` + `test_rework_accounting_and_backflush.py` + `test_mrp_rework.py`):**
  1. `Finished Good` x (`Customer / ECO` & `Quality Defect`) — FIFO ve açık parti seçimi, `190-01` ve alternatif kaynak depo stok yeterliliği kontrolü, çoklu operasyonda `idx=1,2` `Rework Material Issue` (`710/730`) ayrımı, `152.02 → 151.01.002 → 152.01`, `Rework Manufacture` ile yeni Batch + WIP `0.00` kapanışı.
  2. `In-Process (WIP)` x (`Quality Defect` & `Operational Shortage / Missing Component`) — `Customer / ECO` seçeneğinin `In-Process`'te, `Operational Shortage` seçeneğinin `Finished Good`'da reddedilmesi; ek BOM son operasyonu eklense dahi `Rework Manufacture` tetiklenmediği, tüm operasyonlarda `710/730` yazdığı (`Operational Shortage` için `custom_rework_shortage_account` ve boşsa `custom_rework_expense_account` fallback), sadece işçilikli (ek parçasız) teyitte `Stock Entry` olmadan `Completed` kapandığı, ana WO iptal engeli ve açık rework'te ana WO tamamlama uyarısı.
  3. Zorunlu `Non Conformance` (`Quality Defect`) ve opsiyonel `Non Conformance` (`Customer / ECO` & `Operational Shortage`) ile zorunlu `custom_parent_work_order` (`In-Process`) doğrulamaları; yeni/taslak Rework WO oluşturma ve onayda `Resolved` veya `Cancelled` NC kayıtlarının reddedilmesi (zaten onaylı Rework WO'da NC'nin sonradan `Resolved` olması WO akışını bozmaz) ve aynı ana WO'ya birden fazla Rework bağlanabilmesi.
  4. CORS iptalinin hem `Rework Material Consumption` hem `Rework Material Issue` hem varsa `Rework Manufacture` fişlerini geri alması.
  5. `RWK-WO-.YYYY.-` seri üretimi ve `Stock Entry Type` üçlüsünün üzerine yazılmadan korunması.
  6. MRP testleri: ek hammadde rezervasyonu, `material_requirement.py` `wo_plan` dışlaması, `capacity_planning_report` (`Finished Good` dahil, `In-Process` hariç).
- **Dokümantasyon:** `erpnextkta/www/docs/shopfloor-hub.html`, `docs/kta_shopfloor_hub_kilavuzu.md` ve `translations/{tr,en,de}.csv`.

---

## 10. Tasarım Sırasında Alınan Küçük Kararlar

1. **Seri Adı (`RWK-WO-.YYYY.-`):** `SFG` yerine rework'e özel `RWK-WO-.YYYY.-` seçildi.
2. **Standart `50-0000` İstasyonu ve `REWORK` Operasyonu:** Mevcut `10/20/30/40` istasyon yapısının devamı olarak `50-0000 Rework / Tamir İstasyonu` + `REWORK` (`15` dk) tanımlanacak (modalda değiştirilebilir).
3. **Kapsam × Neden Matris Kısıtı (4 Senaryo):** *Customer / ECO* revizyonu yalnızca satıştan iade / stoklaşmış mamullerde geçerli olduğu için `In-Process (WIP)` kapsamda reddedilir; operasyonlar arası sayım/eksik farklarını telafi eden *Operational Shortage / Missing Component* ise yalnızca `In-Process (WIP)` kapsamda izinli olup `Non Conformance` zorunluluğu taşımaz. Böylece ana WO'nun WIP havuzuna dışarıdan maliyet enjeksiyonu riski de ortadan kalkar.
4. **`Stock Entry Type` Üçlüsü & Mevcut Hurda Tipi:** `Rework Material Consumption`, `Rework Material Issue` ve `Rework Manufacture` (`custom_etiket_basilabilir = 1`) eklenecek; kurtarılamayan hurdalar için mevcut `Scrap for Manufacturing` kullanılacak.
5. **Ayar Eksikliği & Sapma Hesabı Koruması:** *Quality Defect* teyidinde `Company.custom_rework_expense_account` boşsa sistem sessizce `620.01`/`710.20`'ye düşmek yerine açık doğrulama hatası fırlatacak; *Operational Shortage* teyidinde ise `Company.custom_rework_shortage_account` tanımlıysa o hesap, boşsa `custom_rework_expense_account` kullanılacak.
6. **MRP `wo_plan` Kuralı:** `material_requirement.py` içindeki tam BOM patlatmayı baskılamamak için `wo_plan` düşümünde yalnızca standart (`custom_is_rework = 0`) iş emirleri sayılacak; ek rework hammaddeleri ise her iki kapsamda da `Bin.reserved_qty_for_production` üzerinden MRP'ye girecek.
7. **Uygulamacıya Bırakılanlar:** Vue modal/composable dosya bölünmesi, CSS tokenları, servis içi yardımcı fonksiyon ayrımı ve patch sürüm klasörü adı.
