# KTA PDA Resimli Kullanım ve Eğitim Kılavuzu Tasarım Dokümanı

**Tarih:** 2026-12-05
**Durum:** Implemented
**Dal:** `docs/pda-illustrated-training-guide`
**Kapsam:** `erpnextkta/www/docs/pda-kilavuzu.html`, `erpnextkta/www/docs/kta_docs_base.html`, `erpnextkta/www/docs/index.html`, `erpnextkta/www/docs/stok-lojistik.html`, `erpnextkta/public/docs/pda/*.png`, `erpnextkta/public/docs/pda/KTA-PDA-Kullanim-ve-Egitim-Kilavuzu.pdf`

---

## 1. Amaç ve İş İhtiyacı

KTA depo ve lojistik sahasında kullanılan el terminali (`/pda`) uygulaması için hem sınıf içi operatör eğitimlerinde projeksiyonda kullanılabilen hem de vardiya istasyonlarında basılı kitapçık/referans kartı olarak dağıtılabilen, gerçek terminal ekran görüntüleriyle desteklenmiş adım adım resimli kullanım ve eğitim kılavuzu oluşturulması hedeflenmiştir.

Önceki durumda PDA özellikleri `erpnextkta/www/docs/stok-lojistik.html` içinde metin ağırlıklı özet tablo olarak yer alıyordu. Yeni kılavuz, mevcut teknik dokümantasyonu bozmadan operatörlerin ve vardiya sorumlularının sahada doğrudan yararlanabileceği görsel, etkileşimli ve yazdırılabilir bir eğitim portalı (`/docs/pda-kilavuzu`) ile eşzamanlı A4 PDF kitapçığı sunar.

---

## 2. Değerlendirilen Yaklaşımlar

| Yaklaşım | Özet | Artıları | Eksileri | Karar |
|---|---|---|---|---|
| **1. Web Portal (`/docs/pda-kilavuzu`) + Sınıf Projeksiyon Modu + WeasyPrint A4 PDF Kitapçığı (Seçildi)** | Tek HTML portal sayfasında normal doküman akışı, tam ekran 16:9 sınıf sunumu (`.pda-present-mode`), görsel büyütme modalı (Lightbox) ve `@media print` desteği sunulur; buna ek olarak dağıtım ve basım için `KTA-PDA-Kullanim-ve-Egitim-Kilavuzu.pdf` A4 kitapçığı `/assets/erpnextkta/docs/pda/` altından indirilebilir hale getirilir. | Hem canlı web portalından hem çevrimdışı basılı A4 kitapçıktan tutarlı eğitim; projeksiyon için 11 slaytlık tam ekran sunum modu; ekstra bağımlılık gerektirmeden mevcut `kta_docs_base.html` şablonuyla bütünleşme. | Web sayfası ve PDF kitapçığı içeriğinin senkron tutulması gerekir. | **Seçildi** |
| **2. Yalnızca Statik PDF Dosyası** | Sadece indirilebilir bir PDF dokümanı yayınlanır. | Tek çıktı üretimi. | Portal içi hızlı arama, tıklanabilir bölüm atlama, projeksiyon modunda slayt geçişi ve ekran görüntüsü yakınlaştırma (Lightbox) sunmaz. | Elendi |
| **3. Ayrı Vue SPA Eğitim Modülü** | Portal dışında ayrı bir frontend uygulaması derlenir. | Zengin bileşen yapısı. | `/docs/` portal navigasyonundan kopar, gereksiz build ve bakım maliyeti oluşturur. | Elendi |

---

## 3. İçerik Kapsamı ve Görsel Envanteri

### 3.1 Bölüm Mimarisi (8 Ana Bölüm + Saha Hata Tablosu + Hızlı Referans)

1. **Giriş & Kapak Özeti (`Slayt 1`):** Eğitim hedefleri, anonim demo veri açıklaması ve saha operasyonlarında değişmez 3 altın kural (`1 Kutu = 1 Parti`, `Elle Yazma Yok`, `Vardiya Sonunda Devret`).
2. **Bölüm 1 — Giriş, Vardiya Devri ve PIN Kilidi (`Slayt 2`, `#bolum-1`):** Personel seçimi (`← Personel Değiştir`), 4 haneli PIN göstergesi, sayısal tuş takımı, 5 dk hareketsizlik kilidi (`05:00`), 5 hatalı denemede 300 sn bekleme koruması ve sağ üstten `Devret ↩`.
3. **Bölüm 2 — Ana Ekran ve Menü Navigasyonu (`Slayt 3`, `#bolum-2`):** `☰ Menü` çekmecesi, `Devret ↩` ve sayaç, `Hat İkmal Toplama` açık ikmal emri sayacı (`2 Açık Emir`), 5 modül kartı, yan çekmece içinden `STOCK` hızlı geçişi ve sabit `AYARLAR` (`Kullanıcı & Cihaz Ayarları`) girişi, `← Geri` ve alt konum çubuğu.
4. **Bölüm 3 — Hat İkmal Toplama (`Slayt 4`, `#bolum-3`):** Açık ikmal siparişi seçici (`LRO-2026-00142`), barkod okutma çubuğu ve doğal raf yürüyüş sırası (`W1A-02-01 → W1A-10-01 → W1B-04-02`), `Bekleyen / Toplanan / Atlanan` sekmeleri, `Transferi Tamamla` alt çubuğu ve FIFO Sapma Uyarı Modalı (`Önerilen FIFO` vs `Okutulan Koli`, `İptal` / `Yine de Kullan (FIFO Sapması)`).
5. **Bölüm 4 — Koli Bölme ve Etiketleme (`Slayt 5`, `#bolum-4`):** Kaynak koli okutma, bölünecek adet ve çoklu kutu için `+ Kutu Ekle`, kalan kaynak miktar hesaplama ile `Kalan kaynak etiketini de yeniden bas` seçeneği, `Koli Böl ve Etiket Bas` ile benzersiz `7+4` alt parti üretimi.
6. **Bölüm 5 — Koli Birleştirme (`Slayt 6`, `#bolum-5`):** Aynı malzemeye ait en az 2 koli okutma, seçili koliler listesi ve mor `Ana Lot` rozeti (`×` ile çıkarma), opsiyonel hedef raf barkodu, `Kolileri Birleştir` ve farklı ana lotlarda açılan Karma Lot Birleştirme Uyarısı Modalı (4 maddelik risk bildirimi, `Vazgeç` / `Onayla ve Birleştir`, `KARMA LOT` etiketi).
7. **Bölüm 6 — Depo Raf Transferi (Çoklu Koli Sepeti) (`Slayt 7`, `#bolum-6`):** Adım 1 sürekli odak korumalı seri koli okutma, `Transfer Sepeti` (`1 Kutu = 1 Parti` rozeti, `✕` ile tekil satır silme ve son koli silinince hedef rafın otomatik sıfırlanması), Adım 2 ayrı `Hedef Raf Barkodu` kartı (`110-W1A-...`, `170-W1F-...`), `X Koliyi Transfer Et` ile tek atomik `Stock Entry`.
8. **Bölüm 7 — Stok ve Etiket Sorgula (`Slayt 8`, `#bolum-7`):**
   - Tekil Koli / Parti (`11` hane `7+4`): Barkod okutma, özet & `Son Kullanma` tarihi, `Bulunduğu Depolar`.
   - 7 Haneli Ana Lot: Toplam bakiye & `Aktif Koli Sayısı`, depo bazlı özet, tıklanabilir `Alt Koliler` listesi.
   - Malzeme / Raf Sorgusu: Toplam stok, standart akış sırası (`110 HAMMADDE → 150 ÜRETİM → 170 BİTMİŞ ÜRÜN`) ve `Rezerve` bilgisi, `Parti Dağılımı` ve aktif bakiyesi olmayan (`0` stok) kayıtlar için hata koruması.
9. **Bölüm 8 — Kullanıcı & Cihaz Ayarları (`Slayt 9`, `#bolum-8`):** `Yeni PIN Tekrar` / `Operatör PIN'ini Sıfırla`, Zebra yazıcı tercihleri (`Varsayılan Yazıcı`, `Yedek Yazıcı`, `Bağlantıyı Test Et`, `Yazıcı Tercihlerini Kaydet`), terminal görünümü (`Açık Tema` / `Koyu Tema`, `Sesli Uyarılar`, `Türkçe / English / Deutsch` arayüz dili).
10. **Saha Hata & Çözüm Tablosu (`Slayt 10`, `#hata-cozum`):** Sahada en sık karşılaşılan 6+ uyarı (`Lütfen barkod okuyucu ile okutun`, `Depo pasif durumda`, `Taslak Stock Reconciliation kilidi`, `Kalite Kontrol (GKK) onayı`, `Bu parti için aktif stok bakiyesi bulunmamaktadır`, `5 hatalı PIN denemesi`) için olası neden ve adım adım saha çözüm rehberi.
11. **Tek Sayfalık Depo Panosu Hızlı Referans Kartı (`Slayt 11`, `#hizli-referans`):** 5 temel işlem için 3 adımlı özet kutuları ve 3 altın saha kuralı.

### 3.2 Gerçek Ekran Görüntüsü ve PDF Varlık Envanteri (`erpnextkta/public/docs/pda/`)

Tüm ekran görüntüleri anonimleştirilmiş demo verileri (`Ahmet Yılmaz`, `10025510`, `40.07.601`, `W1A-02-01 - KTA`, `170-W1F-12-01 - KTA`, `900A91C0001`, `26112400001`, `ZEBRA-DEPO-01`, `LRO-2026-00142`) içerir; gerçek firma, personel veya ticari fiyat bilgisi kesinlikle bulunmaz.

| Dosya Yolu (Portal URL) | İlgili Bölüm | Numaralı Rozetler (`1–4`) |
|---|---|---|
| `/assets/erpnextkta/docs/pda/01-pin-lock.png` | Bölüm 1 | `1` Personel Değiştir, `2` 4 Haneli PIN Göstergesi, `3` Sayısal Tuş Takımı |
| `/assets/erpnextkta/docs/pda/02-home-launcher.png` | Bölüm 2 | `1` Menü Butonu, `2` Devret & Sayaç, `3` Açık İkmal Sayacı, `4` Modül Kartları |
| `/assets/erpnextkta/docs/pda/03-menu-drawer.png` | Bölüm 2 | `1` Stok Modülleri Geçişi, `2` Kullanıcı & Cihaz Ayarları |
| `/assets/erpnextkta/docs/pda/04-picking-list.png` | Bölüm 3 | `1` Sipariş Seçici, `2` Barkod Okutma, `3` Bekleyen/Toplanan Sekmeleri, `4` Transferi Tamamla |
| `/assets/erpnextkta/docs/pda/05-picking-fifo-modal.png` | Bölüm 3 | `1` Önerilen FIFO vs Okutulan Koli, `2` İptal / Yine de Kullan (FIFO Sapması) |
| `/assets/erpnextkta/docs/pda/06-package-split.png` | Bölüm 4 | `1` Barkod Okutma, `2` + Kutu Ekle, `3` Kalan Kaynak Etiketi Seçeneği, `4` Koli Böl ve Etiket Bas |
| `/assets/erpnextkta/docs/pda/07-package-merge.png` | Bölüm 5 | `1` Koli Okutma, `2` Ana Lot & × Satır Silme, `3` Opsiyonel Hedef Raf, `4` Kolileri Birleştir |
| `/assets/erpnextkta/docs/pda/08-package-merge-mixed-modal.png` | Bölüm 5 | `1` Karma Lot Risk Bildirimi, `2` Vazgeç / Onayla ve Birleştir |
| `/assets/erpnextkta/docs/pda/09-material-transfer.png` | Bölüm 6 | `1` Seri Koli Okutma, `2` Transfer Sepeti & ✕ Silme, `3` Hedef Raf Barkodu, `4` X Koliyi Transfer Et |
| `/assets/erpnextkta/docs/pda/10-stock-lookup-box.png` | Bölüm 7 | `1` Barkod Okutma, `2` Tekil Koli Özeti & SKT, `3` Bulunduğu Depolar |
| `/assets/erpnextkta/docs/pda/11-stock-lookup-baselot.png` | Bölüm 7 | `1` Ana Lot Toplam & Aktif Koli, `2` Depo Özeti, `3` Tıklanabilir Alt Koliler |
| `/assets/erpnextkta/docs/pda/12-stock-lookup-item.png` | Bölüm 7 | `1` Malzeme Toplam Stok, `2` 110→150→170 Depo Sırası & Rezerve, `3` Parti Dağılımı |
| `/assets/erpnextkta/docs/pda/13-settings.png` | Bölüm 8 | `1` PIN Yönetimi, `2` Zebra Yazıcı & Test, `3` Tema / Sesli Uyarılar / Dil |
| `/assets/erpnextkta/docs/pda/KTA-PDA-Kullanim-ve-Egitim-Kilavuzu.pdf` | İndirilebilir A4 PDF | WeasyPrint ile üretilmiş 11 sayfalık A4 sınıf eğitimi ve pano referans kitapçığı |

---

## 4. Portal Özellikleri ve Navigasyon Entegrasyonu

### 4.1 `erpnextkta/www/docs/pda-kilavuzu.html`
- **Şablon Mirası:** `{% extends "erpnextkta/www/docs/kta_docs_base.html" %}` ve `{% set active_page = "pda-kilavuzu" %}`.
- **Sabit/Belirgin Üst Eylem Çubuğu:**
  - `📽️ Projeksiyon (Sunum) Modu` (`#pda-present-toggle`): `document.body` ve kök kapsayıcı üzerinde `.pda-present-mode` sınıfını açıp kapatır; sol `.kta-docs-sidebar`, `.kta-docs-mobile-toggle` ve portal chrome elemanlarını gizleyerek yüksek kontrastlı 16:9 sınıf sunumu düzenini etkinleştirir. Toplam 11 slayt (`Kapak/Özet` + `Bölüm 1..8` + `Hata Çözüm Tablosu` + `Hızlı Referans`) arasında sabit kontrol çubuğu (`← Önceki`, `1 / 11` sayacı, `Sonraki →`, `✕ Sunumdan Çık (Esc)`) ve klavye kısayolları (`ArrowRight`/`PageDown`, `ArrowLeft`/`PageUp`, `Escape`) ile gezinilir.
  - `📥 A4 PDF İndir`: `/assets/erpnextkta/docs/pda/KTA-PDA-Kullanim-ve-Egitim-Kilavuzu.pdf` dosyasını `download="KTA-PDA-Kullanim-ve-Egitim-Kilavuzu.pdf"` ile indirir.
  - `🖨️ Yazdır`: `window.print()` tetikler; `@media print` kurallarıyla kenar çubuklarını/araç çubuklarını gizler ve her bölüm başında temiz sayfa kırılımı (`page-break-before: always`) uygular.
- **Hızlı Bölüm Atlama Çubuğu:** `#bolum-1` .. `#bolum-8`, `#hata-cozum` ve `#hizli-referans` bağlantı hapları.
- **Lightbox Modal:** Telefon çerçevesi içinde orantısı korunarak sergilenen her ekran görüntüsüne tıklandığında tam çözünürlüklü önizleme penceresi açılır; `✕` butonu, arka plan tıklaması veya `Escape` tuşu (sunum modundayken önce lightbox'ı kapatacak öncelikle) ile kapanır.

### 4.2 Portal Navigasyon Bağlantıları
- `erpnextkta/www/docs/kta_docs_base.html`: `stock_pages` listesine `'pda-kilavuzu'` eklenir ve `Stok & Lojistik` alt menüsünde `📱 PDA Kullanım Kılavuzu` bağlantısı tanımlanır.
- `erpnextkta/www/docs/index.html`: `.role-grid` içerisine Depo / PDA eğitimine doğrudan geçiş sağlayan `PDA Kullanım Kılavuzu (Resimli & PDF)` rol kartı eklenir.
- `erpnextkta/www/docs/stok-lojistik.html`: `11. Bağımsız PDA Depo Merkezi (/pda)` başlığının hemen altına resimli web kılavuzu (`/docs/pda-kilavuzu`) ve A4 PDF indirme bağlantısı içeren belirgin yönlendirme kutusu yerleştirilir.

---

## 5. Doğrulama Kriterleri

- Python `html.parser` ile `pda-kilavuzu.html`, `kta_docs_base.html`, `index.html` ve `stok-lojistik.html` dosyalarında etiket dengesi ve HTML yapısal geçerliliği doğrulanır.
- Tüm HTML dosyalarında referans verilen 13 adet `.png` ve 1 adet `.pdf` yolunun `erpnextkta/public/docs/pda/` altındaki gerçek dosyalarla birebir eşleştiği doğrulanır.
- Hiçbir dosyada gerçek firma, gerçek personel veya ticari fiyat bilgisinin bulunmadığı doğrulanır.
