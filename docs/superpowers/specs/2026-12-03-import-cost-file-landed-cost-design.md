# İthalat Dosyası (Akreditif) ve Masraf Dağıtım Tasarım Dokümanı

**Tarih:** 2026-12-03  
**Baz Commit:** `98c5f851522b611d3874673bf4079d1bba81716c` (`v4.12.0`)  
**Durum:** Onaylandı  
**Kapsam:** `erpnextkta/kta_stock/`, `erpnextkta/erpnextkta/custom/`, `erpnextkta/overrides/`, `erpnextkta/hooks.py`, `erpnextkta/public/js/`, `erpnextkta/www/docs/`, `docs/`, `erpnextkta/translations/`

---

## 1. Amaç ve Problem Tanımı (Intent & Why)

KTA Endüstri Sistemleri'nde ithalat satınalma irsaliyeleri (`Purchase Receipt`), `KTA Mal Giris Sureci` iş akışı (`Yolda → Antrepoda → Gümrüklemede → Mal Giriş → Kabul Edildi`) üzerinden yönetilmekte ve döviz kur hesaplaması gümrük beyanname tarihine göre (`KTAPurchaseReceipt.update_rates_logic`) yapılmaktadır.

Ancak malın millileşme ve sevkiyat sürecinde oluşan ek ithalat maliyetleri (ardiye, ordino, gümrük müşavirliği, yurtdışı/yurtiçi nakliye, gümrük vergisi, sigorta, banka/akreditif komisyonu vb.) şu ana kadar ERPNext içinde ürün maliyetlerine dağıtılmamıştır. Mevcut pratikte:

1. **Hizmet Faturası Girilmemesi ve Muhasebe Engeli:** ERPNext'te şu an yalnızca malzeme alımları ve stok takibi yapılmakta; lojistik masraf faturaları ayrı `Purchase Invoice` olarak girilmemektedir. Standart ERPNext `Landed Cost Voucher` ekranı ise lojistik kullanıcılarının doğrudan muhasebe hesabı (`Expense Account`) seçmesini ve onaylanmış irsaliyelere tek tek bağlanmasını gerektirmektedir. Lojistik ekibi muhasebeci olmadığı için bu ekranın doğrudan kullanımı operasyonel sürtünme ve hata riski doğurmaktadır.
2. **Çoklu İrsaliye ve Parçalı Zamanlama:** Tek bir ithalat sevkiyatı altında birden fazla `Purchase Receipt` (ve zaman zaman kısmi antrepo çekişi) bulunabilmektedir. Ayrıca masraf faturalarının bir kısmı mal henüz `Yolda` veya `Antrepoda` iken (mal kabulden ve hatta gümrük beyannamesi tescilinden önce), bir kısmı ise mal kabulden günler sonra parça parça gelmektedir.
3. **ETASQL İle Ortak Dosya Numaralandırması:** Muhasebe ekibi hâlihazırda ETASQL üzerinde her ithalat sevkiyatı için yıllık **`YYYY-0001`** formatında (örn. `2026-0001`) bir **"Akreditif / İthalat Dosyası"** numarası takip etmektedir.

Bu tasarım; lojistik/dış ticaret ekibinin (`KTA Gümrük Sorumlusu`) muhasebe hesaplarıyla hiç muhatap olmadan, tek bir **`KTA Import Cost File`** (*İthalat Dosyası / Akreditif*) ekranı üzerinden masrafları dönemden bağımsız kaydedip, arka planda ERPNext'in standart **`Landed Cost Voucher`** motorunu kontrollü şekilde tetikleyerek ürün stok değerlemesine (`valuation_rate`, SLE, GL ve geriye dönük üretim/WIP maliyetleri) tek tıkla dağıtmasını sağlar.

---

## 2. Hedefler, Kapsam Dışı (Non-Goals) ve Anti-Hedefler (Anti-Goals)

### 2.1. Hedefler (Faz 1)
1. ETASQL'deki yıllık akreditif/dosya numaralandırmasıyla (`YYYY-0001`) birebir eşleşen; hem yıllık otomatik sayaçla üretilen hem de mevcut ETASQL numaraları için elle girilebilen **`KTA Import Cost File`** (*İthalat Dosyası*) kaydı.
2. Yönetici/muhasebe tarafından bir kez tanımlanan **`KTA Import Expense Type`** (*İthalat Masraf Türü*) üzerinden şirket bazlı muhasebe hesaplarının (`expense_account`) lojistik kullanıcılarından tamamen gizlenmesi.
3. `1 Dosya → 1..N Purchase Receipt` (ve gerekirse birden fazla `KTA Gumruk Beyanname No`) ilişkisinin kurulması; mal kabulden **önce** (`Yolda`/`Antrepoda`/`Gümrüklemede`) ve **sonra** (geç gelen faturalar) parça parça masraf girişi ve kademeli LCV dağıtımı.
4. Varsayılan **`Amount` (Tutar)** bazlı (dosya bazında `Qty` seçilebilir) dağıtım; satır bazında para birimi (`TRY`, `EUR`, `USD` vb.) ve fatura tarihli TCMB satış kuru ile otomatik TL çevrimi.
5. Dosya üst bilgisinde varsayılan taşımacı (`default_transporter` → `Supplier`) ve masraf satırlarında hizmet tedarikçisi (`supplier` → `Supplier`) takibi.
6. Nadir yaşanan kısmi antrepo çekişlerinde yalnızca ilgili irsaliyeye özel masrafları bekletmeden dağıtabilmek için satır bazında opsiyonel **Hedef İrsaliye (`target_purchase_receipt`)** desteği.
7. `KTAPurchaseReceipt.update_stock_ledger` içindeki `via_landed_cost_voucher` parametresi engelinin düzeltilmesi ve KTA'nın parti bölme (`BatchSplitManager` / `Serial and Batch Bundle`) ile üretim WIP tüketim maliyetleme (`KTAStockEntry`) akışıyla uçtan uca doğrulanması.
8. Faz 2'deki ETASQL toplu aktarımına hazır veri şeması (`invoice_no` ve `external_ref` alanları ile mükerrer kayıt koruması).

### 2.2. Kapsam Dışı (Non-Goals — Faz 1)
- Nakliye, ardiye, ordino vb. hizmet faturaları için ERPNext'te otomatik `Purchase Invoice` (tedarikçi faturası) oluşturulması.
- Yerli satınalma irsaliyelerinin (`is_import_purchase_receipt == 0`) veya iade irsaliyelerinin (`is_return == 1`) İthalat Dosyasına bağlanması (Faz 1 yalnızca `is_import_purchase_receipt == 1` ithalat sevkiyatlarını kapsar).
- Özel "ETASQL Excel/CSV İçe Aktar" arayüzü ve kolon ayrıştırıcısı (muhasebeden gerçek ETA dışa aktarım şablonu temin edildikten sonra Faz 2 olarak geliştirilecektir; Faz 1 veri şeması buna hazır kurulur).
- Ürün bazlı ağırlık (`kg`) dağıtımı veya GTİP bazlı kalem özelinde gümrük vergisi dağıtım oranları (sistemde ürün bazlı net ağırlık verisi güvenilir biçimde tutulmamakta, yalnızca palet toplam kg'si bilinmektedir).
- Masraflar girilmeden deponun mal kabulü (`Mal Giriş → Kabul Edildi`) tamamlamasının engellenmesi.

### 2.3. Anti-Hedefler (Anti-Goals)
- Lojistik kullanıcılarının herhangi bir ekranda muhasebe hesabı (`expense_account`) seçmek zorunda kalması veya doğrudan `Landed Cost Voucher` / `Account` yazma yetkisine ihtiyaç duyması.
- Paylaşımlı bir sevkiyat masrafının (örn. tüm sevkiyatın navlunu), dosyadaki diğer irsaliyeler henüz `Kabul Edildi` olmamışken sadece kabul edilmiş ilk irsaliyeye yüklenerek birim maliyetleri yapay biçimde şişirmesi.
- Mevcut `KTA Mal Giris Sureci` iş akışının veya `KTA Gumruk Beyanname No` hızlı giriş (`quick_entry`) deneyiminin bozulması.

---

## 3. Değerlendirilen Yaklaşımlar (Approaches)

| Yaklaşım | Çalışma Şekli | Ödünleşim ve Karar |
|---|---|---|
| **1A — `KTA Import Cost File` (`YYYY-0001`) Merkezli Canlı Masraf Dosyası** *(SEÇİLDİ)* | İthalat irsaliyeleri bir **İthalat Dosyası** altında toplanır. Masraf satırları mal kabulden önce de sonra da tek ekrana girilir; irsaliyeler `Kabul Edildi` olunca arka planda sadece bekleyen satırlar için `Landed Cost Voucher` üretilir. | ETASQL dosya yapısıyla birebir eşleşir; beyanname numarası bile oluşmadan erken masrafları yakalar; kısmi çekişi ve geç faturaları tek dosyada tutar. |
| **1B — Mevcut `KTA Gumruk Beyanname No` Merkezli Dosya** *(Elendi)* | Masraflar doğrudan `KTA Gumruk Beyanname No` üzerinde toplanır. | Beyanname tescilinden önce (`Yolda`/`Antrepoda`) gelen faturalar sisteme girilemez; aynı sevkiyatın farklı beyannamelerle çekilmesi durumunda tek dosya takibi kopar. |
| **2 — Ayrı Onaylanabilir (Submittable) Dağıtım Belgesi** *(Elendi)* | Lojistikçi her masraf partisi için yeni bir onaylanabilir belge açıp onaylar. | Mal kabul sonrası parça parça gelen her geç fatura için yeni belge açılması gerekir; dosya bazlı toplam maliyet görünürlüğü bölünür. |
| **3 — Standart `Landed Cost Voucher` Sadeleştirmesi** *(Elendi)* | `Landed Cost Voucher` formuna beyanname ve masraf türü alanı eklenip muhasebe hesabı gizlenir. | ERPNext standart `Landed Cost Voucher.validate_receipt_documents()`, `docstatus = 1` (`Kabul Edildi`) olmayan irsaliyeler için taslak kayda bile izin vermez; mal kabul öncesi gelen masraflar bekletilemez. |

---

## 4. Veri Modeli ve Mimari Tasarım

> **Adlandırma Değişmezi:** Tüm yeni DocType isimleri (tekil İngilizce Title Case) ve alan adları (`snake_case` İngilizce) kesinlikle İngilizce tanımlanır; kullanıcı arayüzü etiketleri ve mesajları `translations/{tr,en,de}.csv` üzerinden Türkçe olarak sunulur.

### 4.1. Yeni DocType: `KTA Import Expense Type` (Modül: `kta_stock`)

Lojistik ekibinin muhasebe hesabı seçmesini ortadan kaldıran tanım tablosudur.

- **Arayüz Etiketi (TR):** İthalat Masraf Türü
- **Autoname:** `field:expense_type_name`
- **Ana Alanlar:**
  - `expense_type_name` (`Data`, `reqd=1`, `unique=1`): Masraf türü adı (örn. `Yurtdışı Nakliye`, `Yurtiçi Nakliye`, `Ardiye`, `Ordino`, `Gümrük Müşavirliği`, `Gümrük Vergisi`, `Sigorta`, `Banka / Akreditif Komisyonu`).
  - `is_active` (`Check`, `default=1`): Aktif/pasif durumu.
  - `default_currency` (`Link` → `Currency`, `default="TRY"`): Varsayılan fatura para birimi.
  - `description` (`Small Text`): Açıklama.
  - `accounts` (`Table` → `KTA Import Expense Type Account`, `permlevel=1`): Şirket bazlı muhasebe hesabı eşleştirmesi.
- **Child DocType (`KTA Import Expense Type Account`):**
  - `company` (`Link` → `Company`, `reqd=1`)
  - `expense_account` (`Link` → `Account`, `reqd=1`, filtrelenmiş: `company`, `is_group=0`, `account_type != "Stock"`)
- **Sunucu Doğrulamaları (`validate`):**
  - Aynı `company` için birden fazla hesap satırı girilmesi engellenir.
  - Seçilen `expense_account`'ın ilgili `company`'ye ait olduğu, grup hesabı (`is_group == 0`) olmadığı ve `account_type != "Stock"` olduğu doğrulanır (ERPNext `LandedCostVoucher.validate_expense_accounts` ve `validate_charge_account_types` ile birebir uyumludur; böylece dağıtım sırasında hesap kaynaklı hata oluşmaz).
- **Yetkilendirme ve Hesap Gizleme:**
  - `System Manager`, `Accounts Manager`: Create / Read / Write / Delete (ve `permlevel=1` okuma/yazma).
  - `KTA Gümrük Sorumlusu`, `Purchase User`, `Purchase Manager`, `Stock Manager`: Yalnızca **Read (`permlevel=0`)**. `accounts` tablosu `permlevel=1` olduğu için lojistik kullanıcıları muhasebe hesaplarını hiç görmez.
- **Başlangıç Verisi (Seed — Tasarımcı Kararı):**
  - Kurulum/migrasyon aşamasında temel masraf türleri (`Yurtdışı Nakliye`, `Yurtiçi Nakliye`, `Ardiye`, `Ordino`, `Gümrük Müşavirliği`, `Gümrük Vergisi`, `Sigorta`, `Banka / Akreditif Komisyonu`) varsayılan olarak tanımlanabilir; muhasebe/yönetici ilk kullanımdan önce ilgili şirket hesaplarını eşleştirir. Hesabı henüz tanımlanmamış bir tür dağıtılmak istendiğinde sistem net bir Türkçe hata mesajı verir.

---

### 4.2. Yeni DocType: `KTA Import Cost File` (Modül: `kta_stock`, Canlı Kayıt / Non-Submittable)

Her ithalat sevkiyatı/akreditif dosyası için tek merkez kayıt. Mal kabul öncesi ve sonrası gelen tüm faturalar bu tek kayıtta birikir.

- **Arayüz Etiketi (TR):** İthalat Dosyası
- **Numaralama Stratejisi (Çift Mod — Otomatik Sayaç + ETASQL Manuel Eşleşme):**
  - `file_code` (`Data`, `unique=1`, `label="Dosya / Akreditif No"`):
    - Kullanıcı ETASQL'de önceden açılmış bir numarayı (örn. `2026-0042`) elle yazarsa belge adı (`self.name`) doğrudan `self.file_code.strip()` olarak atanır.
    - Alan boş bırakılırsa `file_date` (varsayılan `Today`) yılına göre `YYYY-####` formatında (`2026-0001`, `2026-0002` ...) otomatik üretilir ve `file_code` alanına da yazılır.
    - *Tasarımcı Kararı (Çakışma Koruması):* Otomatik üretim `YYYY-` ön ekli mevcut kayıtları da kontrol ederek manuel açılmış numaralarla çakışmayacak bir sonraki müsait numarayı verir; yıl değiştiğinde sayaç otomatik olarak `2027-0001`'den başlar. Kayıt oluştuktan sonra `file_code` salt-okunur (`read_only`) olur (gerekirse standart `Rename` izniyle değiştirilebilir).
- **Üst Bilgi Alanları:**
  - `company` (`Link` → `Company`, `reqd=1`, varsayılan şirket)
  - `file_date` (`Date`, `reqd=1`, `default="Today"`, `label="Dosya Tarihi"`)
  - `default_transporter` (`Link` → `Supplier`, `label="Varsayılan Taşımacı / Tedarikçi"`)
  - `distribute_charges_based_on` (`Select`: `Amount\nQty`, `default="Amount"`, `reqd=1`, `label="Dağıtım Yöntemi"`)
  - `status` (`Select`, `read_only=1`, `default="Draft"`, `label="Durum"`):
    - `Draft` *(Taslak — henüz masraf satırı yok)*
    - `Pending Distribution` *(Dağıtım Bekliyor — en az 1 `Pending` satır var, hiç `Distributed` satır yok)*
    - `Partially Distributed` *(Kısmi Dağıtıldı — hem `Distributed` hem `Pending` satır var)*
    - `Distributed` *(Dağıtıldı — en az 1 satır var ve tümü `Distributed`)*
    - `Closed` *(Kapatıldı — tüm satırlar dağıtıldıktan sonra kullanıcı aksiyonuyla kapatılır; yeni geç fatura gelirse tekrar açılabilir)*
  - `notes` (`Small Text`, `label="Notlar"`)
- **Özet Alanları (`read_only=1`, Sunucuda Hesaplanır):**
  - `total_receipt_amount` (`Currency`, şirket para birimi): Dosyaya bağlı iptal edilmemiş (`docstatus != 2`) `Purchase Receipt` belgelerinin `base_net_total` toplamı.
  - `total_expense_amount` (`Currency`, şirket para birimi): Tüm masraf satırlarının `base_amount` toplamı.
  - `distributed_expense_amount` (`Currency`, şirket para birimi): `status == "Distributed"` satırların `base_amount` toplamı.
  - `pending_expense_amount` (`Currency`, şirket para birimi): `status == "Pending"` satırların `base_amount` toplamı.
  - `cost_ratio_pct` (`Percent`): `total_expense_amount / total_receipt_amount * 100` (mal bedeline oranla ek maliyet yüzdesi).
- **Bağlı İrsaliyeler Paneli (Salt-Okunur HTML Özet — Tek Doğruluk Kaynağı `Purchase Receipt`):**
  - Bağlı irsaliyeler ikinci bir çocuk tabloda kopyalanmaz; tek doğruluk kaynağı `Purchase Receipt.custom_import_cost_file` alanıdır.
  - Form yenilendiğinde sunucu API'si (`get_linked_purchase_receipts`) üzerinden bağlı tüm irsaliyeler listelenir: **PR No (link)**, **Tedarikçi**, **Gümrük Beyanname No**, **İş Akışı Durumu** (`Yolda`, `Antrepoda`, `Gümrüklemede`, `Mal Giriş`, `Mal Kabul Uyuşmazlığı`, `Kabul Edildi`), **Mal Bedeli (TL)**, **Mevcut LCV Tutarı (TL)**.
  - Dosyada henüz `Kabul Edildi` olmayan irsaliye varsa üstte bilgi şeridi gösterilir.
- **Masraf Satırları Child Table (`expenses` → `KTA Import Cost Line`):**
  - `expense_type` (`Link` → `KTA Import Expense Type`, `reqd=1`, yalnızca `is_active=1`)
  - `supplier` (`Link` → `Supplier`, opsiyonel, `label="Hizmet Tedarikçisi"` — yeni satır eklenince `default_transporter` otomatik doldurulur; gümrük müşaviri veya farklı bir firma kestiğinde değiştirilir)
  - `invoice_no` (`Data`, opsiyonel, `label="Fatura / Belge No"`)
  - `invoice_date` (`Date`, `reqd=1`, `default="Today"`, `label="Fatura Tarihi"`)
  - `currency` (`Link` → `Currency`, `reqd=1`, seçilen `expense_type.default_currency` veya `TRY`)
  - `exchange_rate` (`Float`, `precision=6`, `reqd=1`, `default=1.0` — yabancı para biriminde `Currency Exchange` tablosundan `invoice_date` veya önceki en yakın tarihin satış kuru (`for_selling=1, for_buying=0`) otomatik çekilir; kullanıcı fatura kurunu elle düzeltebilir; şirket para biriminde `1.0` sabitlenir)
  - `amount` (`Currency`, `options="currency"`, `reqd=1`, sunucuda `> 0` zorunlu, **KDV Hariç / Net Maliyet Tutarı**)
    - *KDV Kuralı:* Türkiye muhasebe standartlarında indirilecek KDV (`191`) stok maliyetine yansıtılmaz; `Landed Cost Voucher` girilen tutarın %100'ünü ürün maliyetine eklediği için `amount` alanına **KDV hariç net tutar** girilir.
    - **Uygulama Öncesi Teyit Notu (KDV Giriş Şekli):** Lojistik/muhasebe ekibi faturalardan KDV hariç tutarı doğrudan okuyup girecekse mevcut `amount` alanı yeterlidir; eğer lojistikçinin KDV dahil genel toplam + KDV oranı girip sistemin net maliyeti otomatik ayrıştırması istenirse uygulama planına geçmeden önce satıra `gross_amount` ve `vat_rate` yardımcı alanları eklenebilir.
  - `base_amount` (`Currency`, şirket para birimi, `read_only=1`, `flt(amount * exchange_rate)`)
  - `target_purchase_receipt` (`Link` → `Purchase Receipt`, opsiyonel, `label="Hedef İrsaliye (Opsiyonel)"` — yalnızca bu dosyaya bağlı, `is_import_purchase_receipt == 1`, `is_return == 0` ve `docstatus != 2` irsaliyeler filtrelenir; boş ise genel dosya masrafıdır ve dosyadaki tüm irsaliyelere dağıtılır)
  - `description` (`Small Text`, opsiyonel)
  - `external_ref` (`Data`, opsiyonel, `label="Harici Referans (ETASQL)"` — Faz 2 toplu aktarımda idempotency için; aynı dosyada aynı `external_ref` tekrarı engellenir; ayrıca aynı dosyada aynı `supplier + invoice_no + expense_type` için mükerrer uyarısı/kontrolü yapılır)
  - `status` (`Select`: `Pending\nDistributed`, `default="Pending"`, `read_only=1`)
  - `landed_cost_voucher` (`Link` → `Landed Cost Voucher`, `read_only=1`)
  - `distributed_on` (`Datetime`, `read_only=1`)
- **Satır Kilitleme ve Yaşam Döngüsü Kuralları:**
  - `status == "Distributed"` olan bir satır UI'da salt-okunur hale gelir; sunucu tarafında (`validate`) bu satırların tutar, döviz, kur, tür, tedarikçi, hedef irsaliye alanlarının değiştirilmesi veya satırın silinmesi engellenir. Değişiklik gerekirse önce ilgili `Landed Cost Voucher` iptal edilmelidir (*Dağıtımı Geri Al*).
  - Dosya `Closed` durumundayken yeni satır eklenemez veya dağıtım yapılamaz; geç gelen fatura için kullanıcı **"Dosyayı Yeniden Aç"** aksiyonuyla dosyayı tekrar aktif hale getirebilir.

---

### 4.3. `Purchase Receipt` Entegrasyonu & Kontrollü Bağlama Yetkisi

- **Özel Alan ([purchase_receipt.json](file:///home/frappe/frappe-bench/apps/erpnextkta/erpnextkta/erpnextkta/custom/purchase_receipt.json)):**
  - `İthalat` sekmesinde (`purchase_receipt_import_tab` altında, `depends_on: is_import_purchase_receipt`) yeni alan:
    - `custom_import_cost_file` (`Link` → `KTA Import Cost File`, `label="İthalat Dosyası / Akreditif No"`, **`allow_on_submit=1`**).
- **Kapsam Kuralı (`is_import_purchase_receipt == 1`):**
  - Yalnızca ithalat irsaliyeleri (`is_import_purchase_receipt == 1`, `is_return == 0`, `docstatus != 2`) bir `KTA Import Cost File`'a bağlanabilir. Yerli irsaliyeler (`is_import_purchase_receipt == 0`) ve iade belgeleri (`is_return == 1`) hem `KTA Import Cost File` seçicisinde hem de sunucu bağlama/doğrulama kurallarında reddedilir.
- **Workflow Yetki Koruması & Kontrollü Bağlama API'si *(Tasarımcı Kararı)*:**
  - Mevcut `KTA Mal Giris Sureci` iş akışında `Kabul Edildi` (`docstatus=1`) aşaması `allow_edit = "Quality Manager"` olarak kilitlidir ve `KTA Gümrük Sorumlusu` rolünün `Purchase Receipt` üzerinde doğrudan `submit`/`write` izni yoktur. İş akışındaki görevler ayrılığını (`test_purchase_receipt_workflow.py`) bozmamak için `workflow.json` ve `Custom DocPerm` izinleri genişletilmez.
  - Bunun yerine, **`KTA Gümrük Sorumlusu`**, `Purchase User`, `Purchase Manager`, `Stock Manager`, `Accounts Manager` ve `System Manager` rollerinin çağırabileceği kontrollü sunucu API'leri (`link_purchase_receipt_to_import_file`, `unlink_purchase_receipt_from_import_file`, `create_and_link_import_cost_file`) tanımlanır. Bu API'ler tüm şirket, `is_import_purchase_receipt == 1`, `is_return == 0` ve LCV kilit kurallarını doğruladıktan sonra `Purchase Receipt.custom_import_cost_file` alanını yetki kontrollü şekilde (`db_set` + özet yenileme) günceller.
  - Kullanıcı hem `KTA Import Cost File` formundaki **"İrsaliye Bağla / Çıkar"** aksiyonlarından (yalnızca `is_import_purchase_receipt == 1`, `is_return == 0`, `docstatus != 2`, aynı `company` filtreli) hem de `Purchase Receipt` formundaki **"İthalat Dosyası"** butonundan bu işlemi tek tıkla yapabilir (onaylı `Kabul Edildi` irsaliyelerde form kaydetme yetkisine takılmaz).
- **Sunucu Korumaları (`KTAPurchaseReceipt`):**
  - Şirket eşleşmesi ve ithalat koşulu: `custom_import_cost_file` dolu ise PR'ın `is_import_purchase_receipt == 1`, `is_return == 0` olması ve `custom_import_cost_file.company == Purchase Receipt.company` eşleşmesi zorunludur.
  - Değişiklik kilidi (`validate`, `before_update_after_submit` ve bağlama/çıkarma API'leri): Eğer bir `Purchase Receipt` için eski `custom_import_cost_file` üzerinden onaylı (`docstatus = 1`) bir `Landed Cost Voucher` zaten oluşturulmuşsa, o LCV iptal edilmeden `custom_import_cost_file` alanı değiştirilemez veya boşaltılamaz.
  - `Purchase Receipt` kaydedildiğinde / güncellendiğinde / iptal edildiğinde bağlı `KTA Import Cost File`'ın özet mal bedeli (`total_receipt_amount`) ve oranı (`cost_ratio_pct`) güncellenir.
- **İstemci Kısayolu (`purchase_receipt.js`):**
  - İthalat irsaliyesinde (`is_import_purchase_receipt == 1` veya `custom_import_cost_file` dolu ise) formda **"İthalat Dosyası"** aksiyon butonu gösterilir; dosya bağlıysa doğrudan o belgeyi açar, bağlı değilse kontrollü API üzerinden tek tıkla yeni bir `KTA Import Cost File` oluşturup irsaliyeye bağlar (veya mevcut bir dosyayı seçtirir).

---

### 4.4. Dağıtım Motoru (`Landed Cost Voucher` Orkestrasyonu)

Lojistikçinin muhasebe ve LCV yetkilerine ihtiyaç duymadan masrafları stok maliyetine aktarması için tüm LCV üretimi sunucu tarafında kontrollü API üzerinden çalışır.

#### A. `distribute_import_costs(import_cost_file_name)`
- **Yetkilendirme:** Yalnızca `KTA Gümrük Sorumlusu`, `Accounts Manager`, `Stock Manager` veya `System Manager` rolleri çağırabilir. Lojistik kullanıcısı doğrudan `Landed Cost Voucher` veya `Account` yazma iznine ihtiyaç duymaz; sunucu tüm doğrulamaları yaptıktan sonra LCV belgesini kontrollü yetkiyle (`flags.ignore_permissions = True`) oluşturup onaylar (`submit()`).
- **Ön Koşullar:**
  1. Dosya `Closed` olmamalıdır ve en az 1 adet `status == "Pending"` satır içermelidir.
  2. Dosyaya bağlı en az 1 adet iptal edilmemiş ithalat irsaliyesi (`is_import_purchase_receipt == 1`, `is_return == 0`, `docstatus != 2`) bulunmalıdır.
  3. Dağıtılacak her `Pending` satırın `expense_type` tanımında dosya `company`'sine ait geçerli bir `expense_account` bulunmalıdır.
  4. **Dondurulmuş Dönem Ön Kontrolü (`Accounts Frozen Upto` / `Stock Frozen Upto`):**
     - ERPNext `LandedCostVoucher.update_landed_cost()`, stok (SLE) ve muhasebe (GL) kayıtlarını `lcv.posting_date` tarihine değil, ilgili **`Purchase Receipt.posting_date`** tarihine geriye dönük yeniden işler. Bu davranış için özel bir atlama/bypass mekanizması eklenmez; standart LCV ve dönem kilidi korunur.
     - Dağıtım ve iptal API'leri çalışmadan önce hedef `Purchase Receipt` belgelerinin `posting_date` değerlerini `Accounts Settings` (`acc_frozen_upto`, `frozen_accounts_modifier`) ve `Stock Settings` (`stock_frozen_upto`, `stock_frozen_upto_days`, `stock_auth_role`) kurallarına karşı kontrol eder. Mevcut kullanıcının yetkisi dışında kalan kilitli bir tarih varsa işlem başlamadan anlaşılır bir Türkçe hata fırlatılır (irsaliye no, irsaliye tarihi ve dondurulmuş tarih belirtilerek muhasebe/yetkili kullanıcıya yönlendirilir).
     - *Operasyonel Prosedür (Ay Atlayan Geç Faturalar İçin):* Mal kabul önceki kapalı ayda yapılmışsa ya (a) `frozen_accounts_modifier` + `stock_auth_role` yetkisine sahip bir kullanıcı dağıtımı tetikler, ya da (b) muhasebe `Accounts Frozen Upto` / `Stock Frozen Upto` tarihini geçici olarak kaldırır, dağıtım yapılır, arka plandaki `Repost Item Valuation` işleri tamamlandıktan sonra kilit tekrar konulur (ERPNext `check_pending_reposting` bitmeden kilidi kapatmaya zaten izin vermez). Geçmiş dönem stok/maliyet/WIP tutarlarının geriye dönük güncelleneceği muhasebe tarafından bilinmelidir.
- **Kapsam Gruplama ve `Kabul Edildi` Güvenlik Kuralı:**
  - `Pending` satırlar hedef kapsamına göre gruplanır:
    - **Genel Dosya Masrafları (`target_purchase_receipt` boş):** Dosyaya bağlı **tüm** iptal edilmemiş `Purchase Receipt`'lerin `docstatus == 1` (`Kabul Edildi`) olması **zorunludur**. Tek bir irsaliye bile taslak aşamasında (`Yolda`, `Antrepoda`, `Gümrüklemede`, `Mal Giriş`, `Mal Kabul Uyuşmazlığı`) bekliyorsa genel masraflar dağıtılmaz ve bekleyen irsaliyeler açıkça listelenir.
    - **İrsaliye Bazlı Masraflar (`target_purchase_receipt` dolu):** Her farklı `target_purchase_receipt` için ayrı LCV grubu oluşturulur; ilgili hedef PR'ın bu dosyaya bağlı ve `docstatus == 1` olması yeterlidir.
  - **Kısmi Durum Davranışı:** Dosyada henüz kabul edilmemiş başka bir irsaliye varken yalnızca `Kabul Edildi` durumundaki bir irsaliyeye hedefli (`target_purchase_receipt` dolu) `Pending` satır(lar) mevcutsa, sadece o hedefli grup(lar) dağıtılır; genel masraf satırları `Pending` olarak kalır ve kullanıcıya kaç satırın dağıtılıp kaç genel satırın beklemede bırakıldığı açıkça bildirilir. Eğer dağıtılabilir hiçbir grup yoksa işlem hata fırlatarak durur.
- **LCV Üretimi ve Kur Bütünlüğü (Tasarımcı Kararı):**
  - Her dağıtılabilir grup için bir standart `Landed Cost Voucher` oluşturulur:
    - `company = file.company`
    - `posting_date = today()`
    - `distribute_charges_based_on = file.distribute_charges_based_on` (`Amount` veya `Qty`)
    - `purchase_receipts`: Grubun hedef `Purchase Receipt` listesi
    - `doc.get_items_from_purchase_receipts()` çağrılır
    - `taxes` satırları: Her `Pending` masraf satırı için:
      - `expense_account`: `KTA Import Expense Type Account`'tan çözülen hesap
      - `description`: `f"[{file.name}] {row.expense_type}" + (f" - {row.invoice_no}" if row.invoice_no else "") + (f" ({row.supplier})" if row.supplier else "")`
      - **Tutar ve Para Birimi Aktarımı:** `KTA Import Cost Line` üzerinde orijinal döviz (`currency`, `exchange_rate`, `amount`) denetim izi olarak saklanır; `Landed Cost Voucher` vergi satırına ise `amount = row.base_amount` ve `account_currency` olarak ilgili muhasebe hesabının / şirketin para birimi (`company_currency`) yazılır (veya hesap yabancı dövizliyse LCV'nin `init_landed_taxes_and_totals` mekanizmasıyla uyumlu dönüştürülür). Böylece TRY bazlı gider hesaplarında `Landed Cost Taxes and Charges` kur uyuşmazlığı hatası oluşması kesin olarak önlenir.
  - LCV `insert()` ve `submit()` edildikten sonra ilgili `KTA Import Cost Line` satırları güncellenir (`status = "Distributed"`, `landed_cost_voucher = lcv.name`, `distributed_on = now_datetime()`), ardından dosyanın `status` ve özet toplamları güncellenir.

#### B. İptal ve Senkronizasyon (`cancel_distribution` + `Landed Cost Voucher.on_cancel`)
- `hooks.py` içinde `doc_events["Landed Cost Voucher"]["on_cancel"]` kancası tanımlanır.
- İster standart LCV ekranından muhasebeci tarafından, ister `KTA Import Cost File` ekranındaki **"Dağıtımı Geri Al"** aksiyonuyla yetkili kullanıcı tarafından bir LCV iptal edildiğinde:
  - O LCV'ye bağlı tüm `KTA Import Cost Line` satırları otomatik olarak `status = "Pending"`, `landed_cost_voucher = None`, `distributed_on = None` durumuna geri döner.
  - Üst `KTA Import Cost File` özet toplamları ve genel `status` alanı yeniden hesaplanır.
- **Muhasebe Dönem ve Stok Kilitleri:** Hem dağıtım hem de iptal (`cancel_distribution` / LCV `cancel`) işlemleri `Purchase Receipt.posting_date` üzerinden işlediği için ilgili tarih `Accounts Frozen Upto`, `Stock Frozen Upto` veya `Period Closing Voucher` tarafından kilitlenmişse standart ERPNext dönem koruması devreye girer ve yetkisiz kullanıcıların değişiklik yapmasına izin vermez. Yukarıdaki ön kontrol (pre-flight check) iptal işleminde de çalışır.

---

### 4.5. Kritik Teknik Ön Koşul: `KTAPurchaseReceipt` & Parti Bölme / WIP Uyumu

[KTAPurchaseReceipt.py](file:///home/frappe/frappe-bench/apps/erpnextkta/erpnextkta/overrides/KTAPurchaseReceipt.py#L658-L662) içinde şu an mevcut bir engel bulunmaktadır:

```python
def update_stock_ledger(
    self, allow_negative_stock=False, via_landed_cost_voucher=False
):
    # Base PurchaseReceipt.update_stock_ledger does not accept via_landed_cost_voucher, swallow it
    super().update_stock_ledger(allow_negative_stock=allow_negative_stock)
```

ERPNext v15 `BuyingController.update_stock_ledger` gerçekte `via_landed_cost_voucher` parametresini almakta ve `LandedCostVoucher.update_landed_cost()` akışında `Serial and Batch Bundle` yeniden kullanımını ve `make_sl_entries(..., via_landed_cost_voucher=via_landed_cost_voucher)` çağrısını bu bayrağa göre yönetmektedir. Bu parametrenin yutulması `Landed Cost Voucher` submit/cancel sırasında yanlış bundle davranışı veya stok defteri tutarsızlığına yol açabilmektedir.

- **Düzeltme:** `super().update_stock_ledger(allow_negative_stock=allow_negative_stock, via_landed_cost_voucher=via_landed_cost_voucher)` şeklinde iletilmesi.
- **Entegrasyon Testi Gereksinimleri:**
  1. Parti takipli (`has_batch_no=1`) ürünlerin `KTAPurchaseReceipt` ile `Kabul Edildi` yapılması → `BatchSplitManager` alt partilere bölme ve `Serial and Batch Bundle` üretimi → `KTA Import Cost File` üzerinden `Amount` ve `Qty` dağıtımı ile LCV submit → PR kalemi `landed_cost_voucher_amount`, `valuation_rate` ve `Stock Ledger Entry` değerlerinin doğru güncellenmesi.
  2. Aynı dosyaya mal kabulden sonra geç gelen ikinci bir masraf faturası eklenip tekrar dağıtılması → kümülatif `landed_cost_voucher_amount` toplamının korunması ve önceki LCV'nin etkilenmemesi.
  3. LCV iptal edildiğinde (`cancel_distribution` veya LCV `cancel`) `KTA Import Cost Line` satırlarının `Pending` durumuna dönmesi ve ürün `valuation_rate` değerinin başlangıca geri çekilmesi.
  4. Mal kabul sonrası ürünün bir kısmı üretime (`Material Consumption for Manufacture` / `KTAStockEntry`) tüketilmişken LCV dağıtıldığında `Repost Item Valuation` akışının hatasız çalışması.

---

### 4.6. Görünürlük, Dokümantasyon ve Çeviri

- **`KTA Import Cost File` Liste Görünümü:** Durum renk rozetleri (`Taslak`, `Dağıtım Bekliyor`, `Kısmi Dağıtıldı`, `Dağıtıldı`, `Kapatıldı`) ve listede görünen `pending_expense_amount`, `total_expense_amount`, `default_transporter` alanları ile lojistik ekibi henüz masrafı dağıtılmamış dosyaları tek bakışta filtreleyebilir.
- **`transit_ve_antrepo_hammadde_raporu`:** İsteğe bağlı ikincil geliştirme olarak irsaliye detay kartında `İthalat Dosyası` (`custom_import_cost_file`) bağlantısı gösterilebilir.
- **Portal Dokümantasyonu ve Çeviriler (`docs-i18n`):**
  - `erpnextkta/www/docs/` altında son kullanıcılar (lojistik/dış ticaret & muhasebe) için rehber sayfası ve `stok-lojistik.html` bağlantısı.
  - `docs/kta_stok_lojistik_kilavuzu.md` teknik güncellemesi.
  - `erpnextkta/translations/{tr,en,de}.csv` dosyalarına tüm yeni DocType, alan, durum, buton ve hata mesajlarının Title Case ve tam cümle kurallarına uygun eklenmesi.

---

## 5. Karar Sahipliği Özeti

### 5.1. Kullanıcı Tarafından Belirlenen Kararlar
- **Merkez Yaklaşım:** Seçenek A — İthalat Dosyası / Akreditif (`KTA Import Cost File`, `YYYY-0001`) merkezli canlı masraf dosyası.
- **İrsaliye Kapsamı:** Yalnızca ithalat irsaliyeleri (`is_import_purchase_receipt == 1`, `is_return == 0`); yerli irsaliyeler kapsam dışı.
- **Dönem Kilidi Davranışı:** Standart ERPNext `Landed Cost Voucher` (PR `posting_date` bazlı geriye dönük kayıt) ve `Accounts Frozen Upto` / `Stock Frozen Upto` kilitleri korunur; geç faturalar için ek mekanizma yerine yetkili rol veya geçici kilit kaldırma prosedürü kullanılır.
- **Numaralama ve ETASQL Uyumu:** Yıllık `YYYY-0001` formatı; ilk yükleme/irsaliye aşamasında ERPNext'ten numara üretebilme ve mevcut ETASQL akreditif numaralarıyla eşleşebilme.
- **Lojistik Deneyimi:** Muhasebe hesapları lojistik ekibinden tamamen gizli olacak; yalnızca `KTA Import Expense Type` seçilecek.
- **Dağıtım Kriteri:** Varsayılan `Amount` (Tutar) bazlı dağıtım (ağırlık bazlı dağıtım kapsam dışı).
- **Taşımacı / Tedarikçi Takibi:** Ardiye/ordino/nakliye faturalarını kesen taşımacı/lojistik tedarikçisinin (`Supplier`) dosya ve satır bazında takip edilmesi.
- **Kısmi Çekiş:** Kısmi antrepo çekişi nadir de olsa yaşandığı için genel güvenlik kuralı yanında satır bazlı opsiyonel `target_purchase_receipt` desteği.
- **ETASQL Toplu Aktarım:** Faz 1'de `invoice_no` / `external_ref` ile şema hazırlığı; gerçek ETASQL çıktısı incelendikten sonra Faz 2'de toplu içe aktarma aracı.

### 5.2. Tasarımın Önerdiği / Sabitlediği Varsayılanlar (Calls Made)
- **KDV Varsayılanı:** Stok maliyetine indirilecek KDV eklenmemesi için `KTA Import Cost Line.amount` alanı **KDV Hariç** net tutar olarak tasarlandı (lojistik/muhasebe teyidi sonrası KDV dahil giriş yardımcısı gerekirse plana geçmeden `gross_amount` + `vat_rate` eklenebilir).
- **Dondurulmuş Tarih Ön Kontrolü:** Dağıtım ve iptal öncesi `Accounts Frozen Upto` / `Stock Frozen Upto` tarihleri kontrol edilip net Türkçe hata mesajı verilmesi.
- Satır bazında çoklu döviz (`TRY`, `EUR`, `USD`) + fatura tarihli TCMB satış kuru otomatik çekimi (elle kur düzeltmeye açık) ve `Landed Cost Voucher` satırlarına şirket para birimi (`base_amount`) aktarımı.
- `Purchase Receipt.custom_import_cost_file` alanının `KTA Mal Giris Sureci` workflow yetkilerini (`Kabul Edildi` / `Quality Manager`) bozmadan, kontrollü sunucu API'leri aracılığıyla hem PR üzerindeki **"İthalat Dosyası"** butonundan hem de `KTA Import Cost File` üzerinden bağlanıp çıkarılabilmesi; üzerinde onaylı LCV varken değişimin kilitlenmesi.
- `KTA Import Expense Type.accounts` child table'ının `permlevel=1` ile muhasebe/yöneticiye kilitlenmesi.
- `Landed Cost Voucher` iptal edildiğinde (`on_cancel` hook) ilgili masraf satırlarının otomatik `Pending` durumuna geri döndürülmesi.
- `KTA Import Cost File` için `Closed` (Kapatıldı) / yeniden açma yaşam döngüsü.
- Açık (henüz `Kabul Edildi` olmamış) irsaliyeler varken yalnızca kabul edilmiş bir irsaliyeye hedefli (`target_purchase_receipt` dolu) satırların dağıtılabilmesi, genel satırların beklemede kalması.

### 5.3. Uygulamacıya (Builder) Bırakılan Detaylar
- Bağlı irsaliyeler HTML özet panelinin tam görsel/CSS tasarımı ve Frappe form yenileme tetikleyicileri.
- Client script içinde kur otomatik çekme ve satır kilitleme JS detayları.
- Varsayılan `KTA Import Expense Type` kayıtlarının `after_migrate` veya `patch` ile idempotent tohumlanması.
- `KTA Import Cost File` otomatik `YYYY-####` üretiminde eşzamanlılık/çakışma güvenli yardımcı fonksiyonun yazımı.
- Test fixture ve `KTABaseTestCase` entegrasyon testi yardımcılarının organizasyonu.

---

## 6. Departman Teyidi Bekleyen Maddeler (E-posta Checklist'i)

> **Durum Notu:** Tarih: 2026-12-03 — Muhasebe ve Lojistik/Dış Ticaret departmanlarına e-posta ile iletildi; geri dönüşler gelince işaretlenip uygulama planına (`writing-plans`) geçilecektir.

### 1. Muhasebe Ekibi

#### 1.1. Karşılık Muhasebe Hesabı (Stok maliyetine dağıtım yapılırken alacak çalışacak hesap)
- [ ] Tüm ithalat masrafları için tek bir yansıtma hesabı kullanılacak -> Hesap Kodu: `____________`
- [ ] Her masraf türü için ayrı alt hesap kullanılacak *(hesap kodları iletilecek)*

#### 1.2. KDV ve Maliyete Eklenen Özel Vergiler
- [ ] Stok maliyetine her zaman KDV hariç (net) tutar işlenecek
- [ ] İndirilemeyen ve maliyete doğrudan eklenen özel vergi/harç kalemleri de var:
  - [ ] Damga Vergisi
  - [ ] KKDF
  - [ ] İlave Gümrük Vergisi / Gözetim
  - [ ] Diğer: `____________`

#### 1.3. Dövizli Masraf Faturalarında (EUR/USD) Kur Esası
- [ ] Fatura tarihindeki TCMB Döviz Alış kuru *(gerektiğinde elle düzeltilebilir)*
- [ ] Fatura tarihindeki TCMB Döviz Satış kuru *(gerektiğinde elle düzeltilebilir)*
- [ ] Her zaman fatura üzerinde yazan kur elle girilecek

#### 1.4. Ay Atlayan Geç Masraf Faturaları (Dönem Kilidi / `Frozen Upto` Aktifken)
- [ ] Önceki ay kilidi geçici açılıp / yetkili rolle dağıtım yapılacak *(geçmiş ay maliyeti güncellenir)*
- [ ] Dönem kapandıktan sonra gelen geç faturalar ürün maliyetine dağıtılmayacak, doğrudan cari dönem giderine yazılacak
- [ ] Belirli bir tutarın üstündeyse geçmiş ay açılıp dağıtılacak, altındaysa cari dönem gideri yazılacak

#### 1.5. Dosya / Akreditif No (`2026-0001`) Üretimi
- [ ] Lojistik ERPNext'te otomatik üretip muhasebeye (ETASQL'e) bildirebilir
- [ ] Numarayı yalnızca muhasebe ETASQL'de üretir, lojistik aynı numarayı ERPNext'e elle girer
- [ ] Her ikisi de desteklensin *(mevcut dosyalar elle, yeni dosyalar ERPNext'ten)*

#### 1.6. ETASQL Dışa Aktarım Örneği (İkinci Aşama — Toplu Aktarım Hazırlığı)
- [ ] Bir akreditif dosyasına ait masrafların ETASQL Excel/CSV kolon yapısını gösteren (rakamları gizlenmiş) 1 adet örnek dosya paylaşılabilir
- [ ] Şu an ETASQL'den toplu aktarım planlanmıyor, ileride değerlendirilecek

### 2. Lojistik / Dış Ticaret Ekibi

#### 2.1. Kullanılacak Masraf Türleri *(Kullanılacakların tümünü işaretleyiniz)*
- [ ] Yurtdışı Nakliye (Navlun)
- [ ] Yurtiçi Nakliye
- [ ] Ardiye
- [ ] Ordino
- [ ] Gümrük Müşavirliği
- [ ] Gümrük Vergisi
- [ ] Sigorta
- [ ] Banka / Akreditif Komisyonu
- [ ] Damga Vergisi
- [ ] Demuraj
- [ ] Gözetim / TSE / TAREKS
- [ ] Diğer: `____________`

#### 2.2. Fatura Tutar Giriş Tercihi
- [ ] Faturadan KDV hariç net tutarı doğrudan girmek pratik ve yeterli
- [ ] KDV dahil genel toplam + KDV oranı (%0 / %20) girilsin, sistem net maliyeti otomatik hesaplasın

#### 2.3. İthalat Dosyası (`2026-0001`) Açılış Zamanı
- [ ] Sevkiyat "Yolda" aşamasına alınırken dosyayı açıp bağlı irsaliyeleri eklemek uygun
- [ ] Dosya yalnızca "Gümrüklemede" aşamasında açılsın
- [ ] Herhangi bir aşamada (Yolda, Antrepoda, Gümrüklemede veya Mal Kabul sonrası) açılabilsin

#### 2.4. Kısmi Antrepo Çekişi Uygulaması
- [ ] Kısmi çekişte aynı dosya numarasında (`2026-0001`) kalınır *(satır bazlı irsaliye seçimi gerekir)*
- [ ] Her kısmi çekiş için yeni/alt dosya numarası (`2026-0001-2` gibi) açılır

#### 2.5. Dağıtım Yöntemi
- [ ] Varsayılan Tutar (mal bedeli) bazlı, istisna durumlarda Adet seçilebilmesi yeterli
- [ ] Her zaman yalnızca Tutar (mal bedeli) bazlı olsun, seçim gerekmez
- [ ] Başka bir kriter de gerekli: `____________`

#### 2.6. İşlem Yetkileri (`KTA Gümrük Sorumlusu`)
- [ ] Tüm `KTA Gümrük Sorumlusu` kullanıcıları Masraf Girişi + Dağıtma + Geri Alma + Kapatma yapabilsin
- [ ] `KTA Gümrük Sorumlusu` Masraf Girişi + Dağıtma yapabilsin; Dağıtımı Geri Al / Kapat yalnızca yönetici veya muhasebede olsun

### 3. Ortak Karar (Muhasebe + Lojistik)

#### 3.1. İlk Aşamada ERPNext'e Masraf Girişinin Tek Sorumlusu
- [ ] Lojistik / Dış Ticaret fatura geldikçe ERPNext'e girecek
- [ ] Muhasebe faturaları ERPNext'e girecek
- [ ] Elle giriş yapılmayacak, doğrudan ETASQL'den toplu Excel/CSV aktarımı ile ilerlenecek
