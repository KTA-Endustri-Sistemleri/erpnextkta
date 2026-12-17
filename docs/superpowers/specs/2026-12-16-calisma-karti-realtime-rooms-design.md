# Çalışma Kartı Hedefli Realtime (Room) ve Yenileme Optimizasyonu — Tasarım Dokümanı (Proje 1)

- **Tarih:** 2026-12-16
- **Durum:** İnceleme / Onay Bekliyor
- **Bağlam / Sıralama:** İki bağımsız projenin ilki (Proje 1). Bu tasarım tamamlanıp doğrulandıktan sonra Proje 2 (`qr_scanner` modülünün `erpnextkta` içine alınması ve Çalışma Kartı ↔ QR Scanner entegrasyonu) ayrı tasarım ve branch olarak yürütülecektir.
- **Kapsam:** `erpnextkta/kta_calisma_karti/realtime.py`, `erpnextkta/boot.py`, `erpnextkta/kta_calisma_karti/doctype/calisma_karti/calisma_karti.py`, `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_settings/kta_calisma_karti_settings.json`, `erpnextkta/kta_calisma_karti/setup.py`, `erpnextkta/kta_calisma_karti/page/list_calisma_cards/list_calisma_cards.json`, `erpnextkta/kta_calisma_karti/page/view_calisma_karti/view_calisma_karti.json`, `erpnextkta/kta_calisma_karti/api_impl/**` (çift yayın temizliği), `erpnextkta/public/list-calisma-cards/**`, `erpnextkta/public/view-calisma-karti/**`, `erpnextkta/kta_calisma_karti/tests/**`, `erpnextkta/www/docs/**`, `docs/**`, `erpnextkta/translations/**`.

---

## 1. Amaç ve Sorun Tanımı

Mevcut Çalışma Kartı arayüzlerinde (`list-calisma-cards` ve `view-calisma-karti`) canlı yenileme mimarisi aşağıdaki somut performans, yetki ve kullanıcı deneyimi sorunlarını üretmektedir:

1. **Global yayın fırtınası (`realtime.py`):** `publish_calisma_karti_changed` fonksiyonu `kta_calisma_karti:list_changed` ve `kta_calisma_karti:doc_changed:{docname}` olaylarını `room` veya `user` hedeflemesi olmadan tüm bağlı kullanıcılara yayınlamaktadır. `list-calisma-cards/App.vue` gelen payload'ı yok saydığı için fabrikadaki herhangi bir operatörün kart değişikliği, kendi kartları hiç değişmeyen diğer tüm operatörlerin liste ekranını her `liste_yenileme_araligi_sn` (30 sn) döngüsünde yeniden yüklemektedir.
2. **Çift yayın (double emit):** `CalismaKarti.on_update` `doc.save()` sırasında `publish_calisma_karti_changed` çağırmakta, hemen ardından `islem_yap`, `alt_operasyon.py`, `create.py`, `qc.py` gibi uç noktalar ikinci kez çağrı yapmaktadır.
3. **Ekran titremesi ve kendini yenileme yankısı (self-echo):**
   - `list-calisma-cards/App.vue`, arka plan realtime yenilemesinde `loading = true` ve `minDelay = 1000ms` ile 1 saniyelik skeleton ekranı göstermektedir.
   - `view-calisma-karti` ekranında arka plan yenilemesi `"Yükleniyor..."` göstergesiyle kart gövdesini gizlemekte; ayrıca operatörün kendi işleminden (`refreshAfter`) hemen sonra sunucudan dönen `doc_changed` olayı ikinci bir gereksiz `load()` planlamaktadır.
   - `if (loading.value) return;` kontrolü, yükleme sürerken gelen gerçek bir dış güncellemeyi sessizce düşürmektedir.
4. **Ayar ve oda izni eksikleri (`setup.py`):**
   - `list-calisma-cards` ve `view-calisma-karti` ayarları istemciden `frappe.db.get_doc("KTA Calisma Karti Settings")` ile okumaya çalışmakta; `setup.py` bu DocType için `Manufacturing` ve `Kalite` rollerine `read` vermediği için bu roller sessiz `403` ile sabit varsayılanlara düşmektedir.
   - `KTA Kalite Kullanıcısı` ve `KTA Kalite Yöneticisi` için `setup.py`'de `Calisma Karti` üzerinde yalnızca `permlevel: 1` izni tanımlıdır; `permlevel: 0` `read: 1` güvencesi olmadan temiz kurulumlarda `doctype_subscribe("Calisma Karti")` sunucu yetki kontrolünden geçemez.
5. **Production `console.log` sızıntısı:** `list-calisma-cards/App.vue` (satır 99) her liste yüklemesinde tüm `rows.value` dizisini `console.log` ile tarayıcı konsoluna basmaktadır.

Bu proje, yakında gelecek yüksek frekanslı QR Scanner taramalarından önce mevcut tüm Çalışma Kartı ekranlarını oda bazlı (room-scoped), sessiz ve düşük trafikli bir realtime mimarisine taşımayı amaçlar.

---

## 2. Hedefler, Kapsam Dışı (Non-Goals) ve Anti-Hedefler (Anti-Goals)

### Hedefler
- Frappe v15 yerleşik Socket.IO odalarıyla (`user:{user}`, `doctype:Calisma Karti`, `doc:Calisma Karti/{name}`) gerçek transport katmanı izolasyonu sağlamak.
- Yalnızca kendi kartlarını gören kullanıcıların (`!has_admin_roles()`, ör. `KTA Çalışma Kartı Kullanıcısı`, `KTA Çalışma Kartı Yöneticisi`) başka operatörlerin olaylarıyla ne WebSocket paketi alması ne de ekranlarının yenilenmesi.
- Tüm kartları izleyen rollerin (`has_admin_roles()`, ör. `Manufacturing`, `Kalite`, `System Manager`) yalnızca `list-calisma-cards` sayfası açıkken `doctype:Calisma Karti` odasına abone olması ve `liste_yenileme_araligi_sn` ile throttle edilmesi.
- `list-calisma-cards` ve `view-calisma-karti` ekranlarında arka plan güncellemelerinin skeleton / `"Yükleniyor..."` flaşı olmadan sessizce yerinde yenilenmesi ve bekleyen güncelleme rozetinin tıklanabilir anında yenileme tetiklemesi.
- Ayarlar ve görünürlük bilgisinin `boot.py` üzerinden tek kaynakla taşınması (`403` ve fazladan HTTP çağrısının kalkması).
- Hem `liste_yenileme_araligi_sn` hem `detay_yenileme_araligi_sn` ayarlarının korunması (`detay_yenileme_araligi_sn` yeni kurulum varsayılanının `3` sn yapılması).
- İşlem başına çift realtime yayınının tekilleştirilmesi, kart operatör devrinde hem eski hem yeni operatörün bilgilendirilmesi ve ilerideki salt `+1` QR taramaları için `include_list=False` desteğinin hazır olması.
- `list-calisma-cards` ve `view-calisma-karti` ekranlarında `console.log` / `console.debug` çıktılarının production modunda (`frappe.boot.developer_mode == 0`) tamamen bastırılması.

### Kapsam Dışı (Non-Goals)
- Frappe çekirdek Socket.IO sunucusunu değiştirmek veya özel Socket.IO oda mekanizması yamalamak.
- `qr_scanner` modülünün `erpnextkta` içine taşınması veya QR ↔ Çalışma Kartı `+1` iş mantığı (Proje 2).
- `get_my_calisma_kartlari` / `get_calisma_karti_detail` yetki kuralını (`has_admin_roles()`) değiştirmek.
- Gerçek `catch` bloklarındaki `console.error` çağrılarını tamamen yok etmek (aşağıda karar notu olarak belirtilmiştir).

### Anti-Hedefler (Anti-Goals)
- Normal bir operatörün başka bir operatörün kart değişikliğiyle yenilenmesi veya WebSocket paketi alması.
- Socket.IO bağlantısı kopup yeniden bağlandığında (`connect`) oda aboneliklerinin sessizce kaybolması.
- Yükleme devam ederken gelen bir dış güncellemenin sessizce düşürülmesi.
- `KTA Kalite Kullanıcısı` veya `KTA Kalite Yöneticisi` rollerinde `doctype_subscribe` / `doc_subscribe` yetki reddi yaşanması.

---

## 3. Değerlendirilen Yaklaşımlar

1. **Yaklaşım 1 — Frappe Yerleşik 3 Odalı Mimari (`user` + `doctype` + `doc`) + `boot.py` *(Seçilen)*:**
   - Normal operatör/kart yöneticisi (`!has_admin_roles()`): otomatik katıldığı `user:{user}` odasından `kta_calisma_karti:my_cards_changed` alır (`doctype_subscribe` çağırmaz).
   - Tüm kartları izleyen roller (`has_admin_roles()`): `list-calisma-cards` açıkken `doctype_subscribe("Calisma Karti")` ile `doctype:Calisma Karti` odasından `kta_calisma_karti:list_changed` alır; sayfadan çıkınca `doctype_unsubscribe` yapar.
   - Detay ekranı (`view-calisma-karti`): `doc_subscribe("Calisma Karti", name)` ile `doc:Calisma Karti/{name}` odasından `kta_calisma_karti:doc_changed` alır; çıkınca `doc_unsubscribe` yapar.
   - **Neden seçildi:** Hem Socket.IO ağ trafiğini hem DB/API yükünü transport seviyesinde izole eder, Frappe çekirdeğine dokunmaz ve Proje 2'nin yüksek frekanslı QR taramalarına temiz zemin hazırlar.
2. **Yaklaşım 2 — İstemci Filtreli Global Yayın *(Elendi)*:**
   - Mevcut global yayın korunup payload'a `operator` eklenir, istemci kendi filtresini uygular.
   - **Neden elendi:** API yükünü azaltsa da Socket.IO fan-out trafiğini ve ağ katmanında diğer operatörlere ait olayların tarayıcılara gitmesini engellemez.
3. **Diğer Elenenler:**
   - Özel Socket.IO odaları (Frappe v15 çekirdek müdahalesi gerektirir).
   - Yalnızca periyodik polling (anlık kalite/arıza/QR bildirimlerini geciktirir).

---

## 4. Detaylı Tasarım

### 4.1. Backend Realtime Yayını (`erpnextkta/kta_calisma_karti/realtime.py`)

Fonksiyon imzası geriye dönük uyumlu olacak şekilde genişletilir:

```python
def publish_calisma_karti_changed(
    docname: str,
    reason: str = "updated",
    operator: str | None = None,
    previous_operator: str | None = None,
    include_list: bool = True,
) -> None:
```

- **Operatör ve Kullanıcı Çözümleme:**
  - `operator` verilmemişse `frappe.db.get_value("Calisma Karti", docname, "operator")` ile çözülür.
  - Her benzersiz Employee ID (`{operator, previous_operator}`) için `_resolve_user_for_employee(emp)`:
    1. `Employee.user_id` doluysa ve `User` aktifse (`enabled == 1`) onu kullanır.
    2. Boşsa `Employee.company_email` ve `personal_email` ile aktif `User` arar (`_helpers.get_my_employee_or_none` mantığıyla simetrik).
- **3 Hedefli Oda Yayını (tümü `after_commit=True` ve güvenli try/except sarmalayıcıyla):**
  - Ortak payload: `{"name": docname, "reason": reason, "operator": operator, "triggered_by": frappe.session.user}`.
  1. **Operatör Odası (`user:{target_user}`):** Çözülen her benzersiz kullanıcı için:
     `frappe.publish_realtime("kta_calisma_karti:my_cards_changed", payload, user=target_user, after_commit=True)`
  2. **Tüm Kartlar Yönetici Odası (`doctype:Calisma Karti`):** Yalnızca `include_list=True` ise:
     `frappe.publish_realtime("kta_calisma_karti:list_changed", payload, room=get_doctype_room("Calisma Karti"), after_commit=True)`
  3. **Tekil Kart Detay Odası (`doc:Calisma Karti/{docname}`):** Her zaman:
     `frappe.publish_realtime("kta_calisma_karti:doc_changed", payload, room=get_doc_room("Calisma Karti", docname), after_commit=True)`
- **Çift Yayın Engelleme (Deduplication):**
  - `CalismaKarti.on_update` içinde `before = self.get_doc_before_save()` ile `previous_operator = getattr(before, "operator", None)` yakalanır ve `include_list = not bool(getattr(self.flags, "kta_skip_list_realtime", False))` ile yayınlanır; `getattr(self.flags, "kta_defer_realtime", False)` ise `on_update` yayını erteler.
  - `doc.save()` çağırıp ardından manuel `publish_calisma_karti_changed` yapan API metotları (`cards.py:islem_yap`, `cards.py:_auto_pause_other_active_cards`, `alt_operasyon.py`, `create.py`, `tasks.py`) ya `doc.flags.kta_defer_realtime = True` ile tek seferde anlamlı `reason` yayınlar ya da yalnızca `on_update` yayınına güvenir. Doğrudan `frappe.db.set_value` kullanan yerler (`qc.py`, `kta_asset_maintenance/events.py`) doğrudan `publish_calisma_karti_changed` çağırmaya devam eder.
  - Ek güvence: `publish_calisma_karti_changed` içinde aynı transaction (commit öncesi) içinde aynı `docname` için birden fazla çağrı olursa `frappe.local` buffer'ında birleştirilip (operatör kümesi birleşimi + `include_list = a or b`) `frappe.db.after_commit` tek seferde yayınlanır.
- **Taşıma Güvenliği:** Redis/Socket.IO hataları yakalanıp `frappe.log_error` ile kaydedilir; veritabanı işlemini asla bozmaz.

### 4.2. Boot Session (`erpnextkta/boot.py`)

`boot_session(bootinfo)` mevcut `kta_admin_roles` alanına ek olarak şunları sağlar (hata durumunda güvenli fallback ile):
- `bootinfo.kta_can_view_all_cards`: `bool` (`has_admin_roles()` sonucu — `get_my_calisma_kartlari` ile tek kaynak).
- `bootinfo.kta_my_employee`: `str | None` (`get_my_employee_or_none()` sonucu).
- `bootinfo.kta_calisma_karti_refresh`:
  - `liste_yenileme_araligi_sn`: `cint(...) or 30`
  - `detay_yenileme_araligi_sn`: `cint(...) or 3`

*(Frappe zaten `bootinfo.developer_mode` değerini `frappe.boot` içinde sunar.)*

### 4.3. Ayarlar ve Yetkiler (`kta_calisma_karti_settings.json`, `setup.py`, `list_calisma_cards.json`, `view_calisma_karti.json`)

- **`KTA Calisma Karti Settings`:**
  - `liste_yenileme_araligi_sn`: Varsayılan `30` korunur. Açıklama güncellenir: *"Tüm kartları izleyen yetkili kullanıcıların liste ekranı için minimum yenileme aralığı (saniye). Operatörler kendi kartları için anlık (kısa debounce ile) güncellenir."*
  - `detay_yenileme_araligi_sn`: Yeni kurulum varsayılanı `3` yapılır (mevcut canlı sitedeki kayıtlı değere dokunulmaz; admin istediği değeri ayarlayabilir). Açıklama güncellenir: *"Kart detay ekranına dışarıdan seri güncelleme geldiğinde uygulanacak minimum yenileme aralığı (saniye)."*
- **`setup.py`:**
  - `KTA Kalite Kullanıcısı`, `KTA Kalite Yöneticisi` ve `Quality Manager` için `Calisma Karti` üzerinde `permlevel: 0`, `read: 1` (yalnızca okuma; mevcut `permlevel: 1` `write: 1` izinleri aynen korunur) eklenir; ayrıca `Quality Manager` için `Calisma Karti` `permlevel: 1`, `read: 1, write: 1` izni tanımlanır (mevcut `admin_roles`, `qc_allowed_roles` ve `view_calisma_karti.json` ile tam tutarlılık). Böylece `doctype_subscribe("Calisma Karti")` ve `doc_subscribe("Calisma Karti", name)` temiz kurulumlarda yetki reddi almaz.
  - `setup_permissions()` içindeki `roles` listesine (`setup.py:157`) `"KTA Kalite Yöneticisi"` eklenir; böylece mevcut `Calisma Karti Alt Operasyon Kayitlari` `permlevel: 1` izin satırı (`setup.py:874`) artık sessizce atlanmaz.
- **`list_calisma_cards.json` ve `view_calisma_karti.json`:**
  - `Quality Manager`, `KTA Çalışma Kartı Yöneticisi` ve `KTA Kalite Yöneticisi` rolleri hem `list_calisma_cards.json` hem `view_calisma_karti.json` içinde yer alır; böylece listeden kart detayına geçişte sayfa yetkisi uyuşmazlığı yaşanmaz.

### 4.4. Liste Ekranı (`erpnextkta/public/list-calisma-cards/App.vue`)

- **Ayar ve Yetki Kaynağı:** `loadSettings()` içindeki `frappe.db.get_doc("KTA Calisma Karti Settings")` çağrısı kaldırılır; değerler `window.frappe?.boot` üzerinden okunur.
- **Yetkiye Göre Oda Aboneliği ve Desk Route Farkındalığı (`frappe.router`):**
  - `list_calisma_cards.js` Vue uygulamasını tek sefer mount eder; kullanıcı başka bir Desk rotasına geçtiğinde (örn. kart detayına veya Ana Sayfaya) Frappe Desk `#page-list-calisma-cards` sayfasını unmount etmez, yalnızca gizler. Bu nedenle `list-calisma-cards/App.vue` (`view-calisma-karti/App.vue:28-49` deseniyle uyumlu olarak) `frappe.router.on("change", handleRouteChange)` dinleyicisiyle aktif rotanın `frappe.get_route()?.[0] === "list-calisma-cards"` olup olmadığını izler.
  - `canViewAll === true` (`boot.kta_can_view_all_cards`):
    - Sayfa aktifken (`onMounted` + rota `list-calisma-cards` iken ve `rt.on("connect", subscribeRoom)` anında) `rt.doctype_subscribe?.("Calisma Karti")` çağrılır.
    - `kta_calisma_karti:list_changed` olayı `liste_yenileme_araligi_sn * 1000` throttle ile dinlenir.
  - `canViewAll === false` (Operatörler ve Çalışma Kartı Yöneticileri):
    - `doctype_subscribe` **çağrılmaz**.
    - Sayfa aktifken yalnızca `kta_calisma_karti:my_cards_changed` olayı **1500ms** kısa sabit debounce ile dinlenir (`30 sn` gecikme yaşanmaz).
  - **Sayfadan Ayrılırken (Route Leave):** `doctype_unsubscribe("Calisma Karti")` (eğer `canViewAll`) çağrılır, `list_changed` / `my_cards_changed` dinleyicileri ayrılır (pause edilir) ve bekleyen throttle timer'ları temizlenir; Vue bileşeni mount edilmiş hâlde kaldığı için filtreler, arama metni, sayfalama ve kaydırma konumu korunur.
  - **Sayfaya Dönerken (Route Return):** Oda/olay abonelikleri yeniden bağlanır ve yokken gerçekleşmiş olabilecek değişiklikleri filtre ve kaydırma konumunu bozmadan hemen yansıtmak için tek bir `load({ silent: true })` çalıştırılır (skeleton flaşı olmaz).
  - **`onUnmounted`:** Savunma amaçlı son temizlik olarak kalır (router dinleyicisi, realtime oda/olayları ve timer'lar temizlenir).
- **Sessiz Arka Plan Yenileme (Seçenek A):**
  - `load({ append = false, silent = false })`:
    - `silent = false` (ilk yükleme, filtre değişimi, daha fazla yükle): mevcut `loading` skeleton akışı çalışır.
    - `silent = true` (realtime, rota dönüşü ve bekleyen rozet tıklaması): ayrı bir `silentRefreshing` kilidi kullanılır; `loading.value` `true` yapılmaz (1 sn skeleton flaşı yok), kaydırma konumu korunur, mevcut yüklü aralık (`limit = max(rows.value.length, pageLength.value)`) tek sorguda güncellenip `rows.value` yerinde değiştirilir.
  - Yükleme sırasında (`loading.value || silentRefreshing.value`) yeni bir realtime olayı gelirse düşürülmez; `queuedSilentRefresh = true` işaretlenip mevcut istek biter bitmez tek bir sessiz yenileme çalıştırılır.
  - `"Bekleyen güncellemeler var..."` rozeti tıklanabilir `<button>` yapılır; tıklandığında bekleme sayacı iptal edilip anında `load({ silent: true })` çalışır.
- **Production `console.log` Koruması:**
  - `list-calisma-cards/App.vue:99`'daki `console.log(rows.value)` çağrısı, yalnızca `Boolean(window.frappe?.boot?.developer_mode)` doğruyken çalışan `devLog(...)` yardımcısına geçirilir (veya production'da sıfır çıktı verecek şekilde sarılır).

### 4.5. Detay Ekranı (`erpnextkta/public/view-calisma-karti/`)

- **Ayar Kaynağı:** `useCalismaKarti.ts` içindeki `frappe.db.get_doc("KTA Calisma Karti Settings")` çağrısı kaldırılır; `detay_yenileme_araligi_sn` `window.frappe?.boot?.kta_calisma_karti_refresh` üzerinden okunur (fallback `3`).
- **Oda Aboneliği (`doc_subscribe`):**
  - `bindDocRealtime(name)` ve `rt.on("connect", subscribeDocRoom)` anında `rt.doc_subscribe?.("Calisma Karti", name)` çağrılır.
  - `kta_calisma_karti:doc_changed` dinlenir; `payload?.name && payload.name !== boundDocname` ise yok sayılır.
  - `unbindDocRealtime(name)` anında `rt.doc_unsubscribe?.("Calisma Karti", name)` ve listener temizliği yapılır.
- **Kendi İşlemi Yankısını (Self-Echo) Bastırma:**
  - `refreshAfter(fn)` tamamlandığında `lastLocalMutationAt = Date.now()` kaydedilir.
  - `doc_changed` olayında `payload?.triggered_by === window.frappe?.session?.user` ve `(Date.now() - lastLocalMutationAt) < 2000` ise bu yankı yok sayılır (10 sn / 3 sn sonrasına ikinci gereksiz `load()` planlanmaz).
- **Sessiz Arka Plan Yenileme & Kuyruklama:**
  - `load({ silent = false })`: İlk kart açılışında `loading = true` (`"Yükleniyor..."`), realtime yenilemede ve `refreshAfter` içinde `silent = true` kullanılır (kart gövdesi kaybolmaz).
  - İstek sürerken olay gelirse düşürülmez (`queuedSilentRefresh = true`).
  - `view-calisma-karti/App.vue`'deki `pendingUpdate` rozeti tıklanabilir anında yenileme butonu yapılır.
- **Production `console.log` Koruması:**
  - `view-calisma-karti` için de `devLog(...)` yardımcısı sağlanır ve SPA içinde korumasız `console.log` / `console.debug` bırakılmaz.

### 4.6. Dokümantasyon ve Çeviriler
- `erpnextkta/www/docs/calisma-karti-ayarlar.html` ve `docs/kta_calisma_karti_ayarlar_rehberi.md` güncellenir (3 odalı realtime mimarisi, rol bazlı yenileme davranışı, yeni varsayılanlar).
- Yeni arayüz metinleri (ör. tıklanabilir rozet ipucu) `tr.csv`, `en.csv`, `de.csv` dosyalarına Title Case standardıyla eklenir.

---

## 5. Geliştiriciye / Builder'a Bırakılan Detaylar ve Tasarım Kararları

- **Karar (Tasarımcı Önerisi — Yetki Tutarlılığı):** `Quality Manager` zaten varsayılan `admin_roles`, `qc_allowed_roles` ve `view_calisma_karti.json` içinde yer aldığı için `Calisma Karti` üzerinde `permlevel: 0` yalnızca okuma (`read: 1`) + `permlevel: 1` kalite alanları + `list_calisma_cards.json` erişimi verilmesi; ayrıca `KTA Çalışma Kartı Yöneticisi` ve `KTA Kalite Yöneticisi` rollerinin hem liste hem detay sayfasında tutarlı tanımlanıp `setup_permissions()` `roles` listesine `KTA Kalite Yöneticisi` eklenmesi.
- **Karar (Tasarımcı Önerisi — Desk Route Farkındalığı):** `list-calisma-cards` sayfasının Frappe Desk önbelleklemesi altında gizliyken WebSocket/API trafiği üretmemesi için `frappe.router` ile route-aware abonelik duraklatma ve dönüşte tek sessiz yenileme uygulanması.
- **Karar (Tasarımcı Notu):** Gerçek `catch` bloklarındaki `console.error(...)` çağrıları hata teşhisi için korunur; yalnızca veri/durum basan `console.log` / `console.debug` çıktıları `frappe.boot.developer_mode` ile production'da bastırılır (`Settings load failed` hataları ise `boot.py` geçişiyle zaten tamamen ortadan kalkar).
- **Karar (Tasarımcı Notu):** `devLog` yardımcısının ortak bir utility dosyasında mı yoksa her iki SPA içinde küçük birer modülde mi duracağı `erpnextkta`'nın esbuild paketleme yapısına göre builder tarafından belirlenir.
- **Karar (Tasarımcı Notu):** `realtime.py`'deki per-commit coalescing yapısının test edilebilirlik ve `frappe.db.after_commit` yaşam döngüsüne göre temiz uygulanma detayları builder tarafından netleştirilir.

---

## 6. Doğrulama Kriterleri

1. **Birim Testleri (`erpnextkta/kta_calisma_karti/tests/test_realtime.py`):**
   - `publish_calisma_karti_changed` hiçbir zaman global (`room=None, user=None`) yayın yapmaz; sırasıyla `user={operator_user}` (`my_cards_changed`), `room=get_doctype_room("Calisma Karti")` (`list_changed`) ve `room=get_doc_room("Calisma Karti", name)` (`doc_changed`) yayınlarını yapar.
   - `include_list=False` verildiğinde `list_changed` yayınlanmaz, `my_cards_changed` ve `doc_changed` yayınlanır.
   - `previous_operator != operator` olduğunda her iki operatörün `user` odasına ayrı ayrı `my_cards_changed` gider.
   - Aynı işlemde çift yayın oluşmaz (tekilleştirme doğrulaması).
   - `boot_session` `kta_can_view_all_cards`, `kta_my_employee` ve `kta_calisma_karti_refresh` alanlarını doğru üretir.
   - `setup_permissions` sonrası `KTA Kalite Kullanıcısı`, `KTA Kalite Yöneticisi` ve `Quality Manager` rollerinde `Calisma Karti` `permlevel: 0` `read: 1` mevcuttur; ayrıca `Quality Manager` (`Calisma Karti` `permlevel: 1` `read/write`) ve `KTA Kalite Yöneticisi` (`Calisma Karti Alt Operasyon Kayitlari` `permlevel: 1`) izinleri aktif hâldedir.
2. **Statik ve Ön Yüz Doğrulama:**
   - `ruff check` ve `ruff format --check` tüm değişen Python dosyalarında hatasız geçer.
   - `list-calisma-cards` ve `view-calisma-karti` içinde korumasız `console.log` kalmaz.
   - `list-calisma-cards` rotadan çıkıldığında (`route-leave`) oda aboneliğini (`doctype_unsubscribe`) ve olay dinleyicilerini duraklatır; rotaya dönüldüğünde (`route-return`) yeniden abone olup mevcut filtre/kaydırmayı koruyarak tek bir sessiz yenileme (`load({ silent: true })`) çalıştırır.
   - Bench/CI ortamında `bench build --app erpnextkta --production` hatasız tamamlanır.
