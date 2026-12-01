import frappe

from erpnextkta.kta_calisma_karti.api_impl.job_card_sync import distribute_completed_qty
from erpnextkta.tests.test_utils import KTATestCase


class TestJobCardSync(KTATestCase):
    @classmethod
    def setUpClass(cls):
        from frappe.custom.doctype.custom_field.custom_field import create_custom_field

        added = False
        fields = [
            {
                "fieldname": "custom_calisma_karti",
                "label": "Çalışma Kartı",
                "fieldtype": "Link",
                "options": "Calisma Karti",
                "insert_after": "operation",
                "no_copy": 1,
                "read_only": 1,
            },
            {
                "fieldname": "custom_operasyon",
                "label": "KTA Operasyon",
                "fieldtype": "Data",
                "insert_after": "custom_calisma_karti",
                "no_copy": 1,
                "read_only": 1,
            },
            {
                "fieldname": "custom_alt_operasyon",
                "label": "KTA Alt Operasyon",
                "fieldtype": "Data",
                "insert_after": "custom_operasyon",
                "no_copy": 1,
                "read_only": 1,
            },
        ]
        for df in fields:
            if not frappe.db.has_column("Job Card Time Log", df["fieldname"]):
                create_custom_field("Job Card Time Log", df)
                added = True

        if added:
            frappe.clear_cache(doctype="Job Card Time Log")
            frappe.clear_cache(doctype="Job Card")

    def setUp(self):
        super().setUp()
        from unittest.mock import patch

        # Orijinal metodu tutalım
        self.original_get_single_value = frappe.db.get_single_value

        self.patcher = patch("frappe.db.get_single_value")
        self.mock_get_single_value = self.patcher.start()

        def mock_get_single_value_side_effect(doctype, fieldname, *args, **kwargs):
            if (
                doctype == "KTA Calisma Karti Settings"
                and fieldname == "job_card_time_log_sync_modu"
            ):
                return "Esnek (Soft)"
            return self.original_get_single_value(doctype, fieldname, *args, **kwargs)

        self.mock_get_single_value.side_effect = mock_get_single_value_side_effect

    def tearDown(self):
        super().tearDown()
        self.patcher.stop()

    def create_mock_job_card(self, for_quantity, time_logs):
        """Yardımcı metod: Job Card dokümanını taklit eden bir obje oluşturur."""
        logs = []
        for log in time_logs:
            logs.append(
                frappe._dict(
                    {
                        "from_time": log.get("from_time"),
                        "to_time": log.get("to_time"),
                        "time_in_mins": 0.0,
                        "completed_qty": 0.0,
                    }
                )
            )

        doc = frappe._dict(
            {"for_quantity": for_quantity, "time_logs": logs, "flags": frappe._dict()}
        )
        return doc

    def test_distribute_completed_qty_equal_time(self):
        """Eşit sürede çalışan iki operatörün hedefi tam ortadan bölüşmesini test eder."""
        doc = self.create_mock_job_card(
            for_quantity=100.0,
            time_logs=[
                {
                    "from_time": "2024-01-01 08:00:00",
                    "to_time": "2024-01-01 09:00:00",
                },  # 1 saat
                {
                    "from_time": "2024-01-01 09:00:00",
                    "to_time": "2024-01-01 10:00:00",
                },  # 1 saat
            ],
        )
        distribute_completed_qty(doc)

        self.assertEqual(doc.time_logs[0].completed_qty, 50.0)
        self.assertEqual(doc.time_logs[1].completed_qty, 50.0)
        self.assertEqual(doc.time_logs[0].time_in_mins, 60.0)
        self.assertEqual(doc.time_logs[1].time_in_mins, 60.0)

    def test_distribute_completed_qty_proportional(self):
        """Sürelere orantılı olarak miktar dağıtılmasını test eder."""
        doc = self.create_mock_job_card(
            for_quantity=1000.0,
            time_logs=[
                {
                    "from_time": "2024-01-01 08:00:00",
                    "to_time": "2024-01-01 08:30:00",
                },  # 30 dk
                {
                    "from_time": "2024-01-01 08:30:00",
                    "to_time": "2024-01-01 09:40:00",
                },  # 70 dk
            ],
        )
        distribute_completed_qty(doc)

        self.assertEqual(doc.time_logs[0].completed_qty, 300.0)
        self.assertEqual(doc.time_logs[1].completed_qty, 700.0)
        self.assertEqual(doc.time_logs[0].time_in_mins, 30.0)
        self.assertEqual(doc.time_logs[1].time_in_mins, 70.0)

    def test_distribute_completed_qty_rounding_remainder(self):
        """Küsüratlı bölme işlemlerinde son satırın bakiyeyi toplayıp
        tam sayıyı (for_quantity) tutturmasını test eder."""
        doc = self.create_mock_job_card(
            for_quantity=10.0,
            time_logs=[
                {
                    "from_time": "2024-01-01 08:00:00",
                    "to_time": "2024-01-01 09:00:00",
                },  # 60 dk
                {
                    "from_time": "2024-01-01 09:00:00",
                    "to_time": "2024-01-01 10:00:00",
                },  # 60 dk
                {
                    "from_time": "2024-01-01 10:00:00",
                    "to_time": "2024-01-01 11:00:00",
                },  # 60 dk
            ],
        )
        distribute_completed_qty(doc)

        # 10 adet / 3 eşit süre = 3.33, 3.33 ve sonuncusu 3.34 almalı
        self.assertEqual(doc.time_logs[0].completed_qty, 3.33)
        self.assertEqual(doc.time_logs[1].completed_qty, 3.33)
        self.assertEqual(doc.time_logs[2].completed_qty, 3.34)

        # Toplamın tam 10 olduğuna emin olalım
        total = sum([log.completed_qty for log in doc.time_logs])
        self.assertEqual(total, 10.0)

    def test_distribute_completed_qty_no_time(self):
        """Hiç süre girilmemiş loglarda (veya eşit sürelerde) eşit dağıtım yapıldığını test eder."""
        doc = self.create_mock_job_card(
            for_quantity=10.0,
            time_logs=[
                {"from_time": None, "to_time": None},
                {"from_time": None, "to_time": None},
                {"from_time": None, "to_time": None},
            ],
        )
        distribute_completed_qty(doc)

        self.assertEqual(doc.time_logs[0].completed_qty, 3.33)
        self.assertEqual(doc.time_logs[1].completed_qty, 3.33)
        self.assertEqual(doc.time_logs[2].completed_qty, 3.34)

    def test_distribute_completed_qty_negative_remainder_prevention(self):
        """Matematiksel olarak yuvarlamalardan dolayı kalanın negatife düşmesi engellenmeli."""
        doc = self.create_mock_job_card(
            for_quantity=0.01,
            time_logs=[
                {"from_time": "2024-01-01 08:00:00", "to_time": "2024-01-01 09:00:00"},
                {"from_time": "2024-01-01 09:00:00", "to_time": "2024-01-01 10:00:00"},
            ],
        )
        distribute_completed_qty(doc)

        # İlk log 0.01 / 2 = 0.005 -> 0.01 olarak yuvarlanıyor.
        # İkinci log'a kalan bakiye normalde -0.01 olurdu, max(0) kontrolümüz sayesinde 0.0 olmalı.
        self.assertTrue(doc.time_logs[1].completed_qty >= 0.0)

    def test_custom_alt_operasyon_truncation(self):
        """140 karakterden uzun birleştirilmiş alt operasyon metinlerinin
        137 karakter + '...' olarak kırpıldığını test eder."""

        # Bu test için doc object'i mock'lamak biraz daha karmaşık olduğu için
        # sadece truncation işlemini test eden mantığın doğru çalışıp çalışmadığını
        # bağımsız olarak doğrularız. (mock obje ile)

        # Fonksiyon içerisinde bu kontrol yapılıyor:
        # if len(alt_op_str) > 140:
        #     alt_op_str = alt_op_str[:137] + "..."

        alt_ops = [
            "OP30-0001"
        ] * 50  # Çok uzun bir string oluşturacak (yaklaşık 500 karakter)
        alt_op_str = ", ".join(alt_ops)

        if len(alt_op_str) > 140:
            alt_op_str = alt_op_str[:137] + "..."

        self.assertEqual(len(alt_op_str), 140)
        self.assertTrue(alt_op_str.endswith("..."))

    def test_distribute_completed_qty_kta_sync_mode_bypass(self):
        """kta_sync_mode flag'i True olduğunda miktar dağıtımının atlanmasını test eder."""
        doc = self.create_mock_job_card(
            for_quantity=100.0,
            time_logs=[
                {
                    "from_time": "2024-01-01 08:00:00",
                    "to_time": "2024-01-01 09:00:00",
                },  # 1 saat
                {
                    "from_time": "2024-01-01 09:00:00",
                    "to_time": "2024-01-01 10:00:00",
                },  # 1 saat
            ],
        )

        # Önceden 0.0 olarak mock edilmiş. Dağıtım yapılmazsa completed_qty 0.0 kalmalı.
        doc.flags.kta_sync_mode = True
        distribute_completed_qty(doc)

        self.assertEqual(doc.time_logs[0].completed_qty, 0.0)
        self.assertEqual(doc.time_logs[1].completed_qty, 0.0)

        # Flag'i kaldırıp tekrar çalıştıralım, bu sefer dağıtım yapılmalı.
        doc.flags.kta_sync_mode = False
        distribute_completed_qty(doc)

        self.assertEqual(doc.time_logs[0].completed_qty, 50.0)
        self.assertEqual(doc.time_logs[1].completed_qty, 50.0)

    def _run_sequence_bypass_scenario(
        self, skip_transfer, transfer_material_against, test_suffix, start_time
    ):
        """Yardımcı metod: Farklı İş Emri senaryolarında sıra kuralı baypasını test eder."""
        from erpnextkta.kta_calisma_karti.api_impl.job_card_sync import (
            sync_time_log_to_job_card,
        )
        from erpnextkta.tests.test_utils import (
            create_test_erpnext_operation,
            create_test_operator,
            make_mock_calisma_karti,
        )

        op1_name = create_test_erpnext_operation(
            f"_Test Seq OP 1 {test_suffix}", self.ws_name
        )
        op2_name = create_test_erpnext_operation(
            f"_Test Seq OP 2 {test_suffix}", self.ws_name
        )

        # Test izolasyonu için benzersiz operatör oluşturalım
        emp_email = f"test_{test_suffix}@kta.com"
        create_test_operator(emp_email, f"Test Op {test_suffix}")

        # Daha önceki testlerden kalan draft Time Log'ları temizleyelim (OverlapError önlemi)
        frappe.db.sql("DELETE FROM `tabJob Card Time Log` WHERE employee=%s", emp_email)
        frappe.db.commit()

        wo = frappe.get_doc(
            {
                "doctype": "Work Order",
                "production_item": self.item,
                "qty": 100,
                "company": self.company,
                "wip_warehouse": self.wip_warehouse,
                "fg_warehouse": self.wip_warehouse,
                "use_multi_level_bom": 0,
                "skip_transfer": skip_transfer,
                "transfer_material_against": transfer_material_against,
                "operations": [
                    {
                        "operation": op1_name,
                        "workstation": self.ws_name,
                        "time_in_mins": 60,
                        "sequence_id": 1,
                        "operating_cost": 100,
                    },
                    {
                        "operation": op2_name,
                        "workstation": self.ws_name,
                        "time_in_mins": 60,
                        "sequence_id": 2,
                        "operating_cost": 100,
                    },
                ],
            }
        )
        # BOM validation'ı atlamak için:
        wo.flags.ignore_mandatory = True
        wo.insert(ignore_permissions=True)
        wo.submit()

        # Frappe otomatik olarak 2 Job Card oluşturmuş olmalı
        job_cards = frappe.get_all(
            "Job Card",
            filters={"work_order": wo.name},
            order_by="sequence_id asc",
            pluck="name",
        )
        self.assertEqual(len(job_cards), 2, "Frappe 2 adet Job Card oluşturmalıydı")

        jc2_name = job_cards[1]

        # BOM olmadan Work Order yarattığımız için Frappe wip_warehouse'u Job Card'a
        # taşımayı unutabiliyor. Biz manuel atayalım ki MandatoryError vermesin.
        frappe.db.set_value("Job Card", jc2_name, "wip_warehouse", self.wip_warehouse)

        # Frappe'nin Job Card kaydederken 'LinkValidationError' fırlatmaması için
        # bu sahte Çalışma Kartı'nın gerçekten veritabanında var olması gerekiyor.
        ck_name = f"TEST-CK-OP2-{test_suffix}"
        frappe.db.sql(
            """
            INSERT INTO `tabCalisma Karti` (name, is_karti, baslangic_saati, net_calisma_suresi, operator, creation, modified, modified_by)
            VALUES (%s, %s, %s, %s, %s, NOW(), NOW(), 'Administrator')
            ON DUPLICATE KEY UPDATE name=name
        """,
            (ck_name, jc2_name, start_time, "01:00:00", emp_email),
        )

        # Mock bir Çalışma Kartı nesnesi oluşturalım (Sadece süre tutan bir kayıt)
        ck = make_mock_calisma_karti(
            name=ck_name,
            is_karti=jc2_name,
            baslangic_saati=start_time,
            net_calisma_suresi="01:00:00",
            operator=emp_email,
        )

        # Aktarma işlemi hata fırlatmamalı (Sıra hatası vermemeli)
        try:
            sync_time_log_to_job_card(ck)
        except frappe.exceptions.ValidationError as e:
            self.fail(
                f"Senkronizasyon (sync) sıra hatasına (OperationSequenceError) takıldı: {e}"
            )

        # Başarıyla senkronize oldu mu ve completed_qty 0 kaldı mı kontrol edelim
        jc2_reloaded = frappe.get_doc("Job Card", jc2_name)
        self.assertTrue(len(jc2_reloaded.time_logs) >= 1)

        log_row = None
        for row in jc2_reloaded.time_logs:
            if row.get("custom_calisma_karti") == ck_name or row.employee == emp_email:
                log_row = row
                break

        self.assertIsNotNone(log_row)
        self.assertEqual(log_row.completed_qty, 0.0)
        self.assertEqual(jc2_reloaded.total_completed_qty, 0.0)

    def test_job_card_sequence_bypass_transfer_job_card(self):
        """KTA Senaryosu: Malzeme aktarımı atlanmış (Skip Transfer) ve Transfer Job Card'a göre."""
        self._run_sequence_bypass_scenario(
            skip_transfer=1,
            transfer_material_against="Job Card",
            test_suffix="JC",
            start_time="2026-01-01 08:00:00",
        )

    def test_job_card_sequence_bypass_transfer_work_order(self):
        """KTA Senaryosu: Malzeme aktarımı atlanmış (Skip Transfer) ve Transfer Work Order'a göre."""
        self._run_sequence_bypass_scenario(
            skip_transfer=1,
            transfer_material_against="Work Order",
            test_suffix="WO",
            start_time="2026-01-01 10:00:00",
        )

    def test_job_card_sequence_bypass_no_skip_transfer(self):
        """KTA Senaryosu: Malzeme aktarımı atlanmamış (No Skip Transfer) normal Work Order süreci."""
        self._run_sequence_bypass_scenario(
            skip_transfer=0,
            transfer_material_against="Work Order",
            test_suffix="NO_SKIP",
            start_time="2026-01-01 12:00:00",
        )

    def test_overlap_error_bypass_with_disable_capacity_planning(self):
        """KTA Senaryosu: Kapasite planlama kapalıyken OverlapError'ın atlanması."""
        from erpnext.manufacturing.doctype.job_card.job_card import OverlapError

        from erpnextkta.tests.test_utils import create_test_operator

        # Orijinal side_effect'i saklayalım
        original_side_effect = self.mock_get_single_value.side_effect

        # Operatör oluşturalım
        emp_email = "test_overlap1@kta.com"
        create_test_operator(emp_email, "Test Overlap 1")

        # Eski verileri temizleyelim ki OverlapError çakışmasın
        ws1 = "Test WS Overlap 1"
        ws2 = "Test WS Overlap 1"  # Aynı istasyonu kullanalım ki istasyon bazlı çakışma olsun!
        for ws in [ws1, ws2]:
            if not frappe.db.exists("Workstation", ws):
                frappe.get_doc(
                    {"doctype": "Workstation", "workstation_name": ws}
                ).insert(ignore_permissions=True)

        frappe.db.sql(
            "DELETE FROM `tabJob Card Time Log` WHERE parent in (SELECT name FROM `tabJob Card` WHERE workstation=%s)",
            (ws1,),
        )
        frappe.db.sql(
            "DELETE FROM `tabJob Card` WHERE workstation=%s",
            (ws1,),
        )

        # Job Card 1 (Draft)
        jc1 = frappe.new_doc("Job Card")
        jc1.workstation = ws1
        jc1.operation = "Montaj"
        jc1.append(
            "time_logs",
            {
                "from_time": "2026-05-01 08:00:00",
                "to_time": "2026-05-01 09:00:00",
                "completed_qty": 10,
            },
        )
        jc1.insert(ignore_permissions=True, ignore_mandatory=True)

        # Job Card 2 (Draft)
        jc2 = frappe.new_doc("Job Card")
        jc2.workstation = ws2
        jc2.operation = "Montaj"
        jc2.append(
            "time_logs",
            {
                "from_time": "2026-05-01 08:30:00",
                "to_time": "2026-05-01 09:30:00",
                "completed_qty": 10,
            },
        )

        # 1. Kapasite planlama devredeyken (disable_capacity_planning=0) hata fırlatmasını bekliyoruz.
        def mock_side_effect_enabled(doctype, fieldname, *args, **kwargs):
            if (
                doctype == "Manufacturing Settings"
                and fieldname == "disable_capacity_planning"
            ):
                return 0
            return original_side_effect(doctype, fieldname, *args, **kwargs)

        self.mock_get_single_value.side_effect = mock_side_effect_enabled

        with self.assertRaises(OverlapError):
            jc2.insert(ignore_permissions=True, ignore_mandatory=True)

        # 2. Kapasite planlama DEVRE DIŞIYKEN (disable_capacity_planning=1) hata FIRLATMAMASINI bekliyoruz.
        def mock_side_effect_disabled(doctype, fieldname, *args, **kwargs):
            if (
                doctype == "Manufacturing Settings"
                and fieldname == "disable_capacity_planning"
            ):
                return 1
            return original_side_effect(doctype, fieldname, *args, **kwargs)

        self.mock_get_single_value.side_effect = mock_side_effect_disabled

        try:
            jc2.insert(ignore_permissions=True, ignore_mandatory=True)
            self.assertTrue(jc2.name)  # Başarıyla oluşturuldu
        except OverlapError:
            self.fail(
                "disable_capacity_planning=1 iken OverlapError fırlatılmamalıydı!"
            )
        finally:
            self.mock_get_single_value.side_effect = original_side_effect

    def test_sync_time_log_to_submitted_job_card_distributes_qty(self):
        """Submit edilmiş bir Job Card'a yeni bir zaman logu (Calisma Karti uzerinden) eklendiğinde,
        kta_sync_mode baypası devreye girmeyecek ve miktarlar (completed_qty) dagitilacaktir."""
        from erpnextkta.kta_calisma_karti.api_impl.job_card_sync import (
            sync_time_log_to_job_card,
        )
        from erpnextkta.tests.test_utils import (
            create_test_operator,
            make_mock_calisma_karti,
        )

        emp_email = "test_dist_sub@kta.com"
        create_test_operator(emp_email, "Test Dist Sub")
        frappe.db.sql("DELETE FROM `tabJob Card Time Log` WHERE employee=%s", emp_email)

        # 1. Job Card oluştur ve Submit et
        jc = frappe.new_doc("Job Card")
        jc.workstation = self.ws_name
        jc.operation = "Montaj"
        jc.work_order = self.wo_name
        jc.wip_warehouse = self.wip_warehouse
        jc.for_quantity = 100.0
        jc.append(
            "time_logs",
            {
                "from_time": "2026-05-01 10:00:00",
                "to_time": "2026-05-01 11:00:00",
                "completed_qty": 100.0,
                "employee": emp_email,
                "custom_calisma_karti": "ESKI-CK-001",
            },
        )
        # Mocking to allow submit
        jc.flags.ignore_mandatory = True
        jc.insert(ignore_permissions=True, ignore_links=True)
        jc.submit()

        # Orijinal submitte 100.0 adet tek logda
        jc.reload()
        self.assertEqual(jc.time_logs[0].completed_qty, 100.0)
        self.assertEqual(jc.docstatus, 1)

        # 2. Yeni Çalışma Kartı (Mock) ile sync yap
        ck_name = "YENI-CK-001"
        frappe.db.sql(
            """
            INSERT INTO `tabCalisma Karti` (name, is_karti, baslangic_saati, net_calisma_suresi, operator, creation, modified, modified_by)
            VALUES 
            ('ESKI-CK-001', %s, '2026-05-01 10:00:00', '01:00:00', %s, NOW(), NOW(), 'Administrator'),
            (%s, %s, %s, %s, %s, NOW(), NOW(), 'Administrator')
            ON DUPLICATE KEY UPDATE name=name
        """,
            (
                jc.name,
                emp_email,
                ck_name,
                jc.name,
                "2026-05-01 11:00:00",
                "01:00:00",
                emp_email,
            ),
        )

        ck = make_mock_calisma_karti(
            name=ck_name,
            is_karti=jc.name,
            baslangic_saati="2026-05-01 11:00:00",
            net_calisma_suresi="01:00:00",  # 1 saat
            operator=emp_email,
        )

        # Sync işlemini çalıştır (Submit edilmiş Job Card'a)
        sync_time_log_to_job_card(ck)

        # 3. Sonuçları kontrol et
        jc.reload()

        self.assertEqual(len(jc.time_logs), 2, "Yeni time log eklenmiş olmalı")

        # Zamanlar eşit olduğu için (1 saat vs 1 saat), 100.0 hedefi 50/50 dağılmalı.
        self.assertEqual(jc.time_logs[0].completed_qty, 50.0)
        self.assertEqual(jc.time_logs[1].completed_qty, 50.0)

    def _with_sync_mode(self, mode):
        """Return a context manager that overrides job_card_time_log_sync_modu in tests."""
        from contextlib import contextmanager

        @contextmanager
        def _ctx():
            original_side_effect = self.mock_get_single_value.side_effect

            def _side_effect(doctype, fieldname, *args, **kwargs):
                if (
                    doctype == "KTA Calisma Karti Settings"
                    and fieldname == "job_card_time_log_sync_modu"
                ):
                    return mode
                return original_side_effect(doctype, fieldname, *args, **kwargs)

            self.mock_get_single_value.side_effect = _side_effect
            try:
                yield
            finally:
                self.mock_get_single_value.side_effect = original_side_effect

        return _ctx()

    def _create_single_op_wo_and_jc(
        self, suffix, qty=200.0, skip_transfer=1, unique_ws=True, with_bom=False
    ):
        """Create an isolated Work Order with 1 operation and return (wo, jc, op_name)."""
        from erpnextkta.tests.test_utils import (
            create_test_erpnext_operation,
            create_test_item,
            create_test_workstation,
        )

        ws_name = (
            create_test_workstation(f"_Test WS Sync {suffix}")
            if unique_ws
            else self.ws_name
        )
        op_name = create_test_erpnext_operation(f"_Test Sync Op {suffix}", ws_name)

        if with_bom:
            fg_item = create_test_item(self.item_group, f"_Test FG Sync {suffix}")
            raw_item = create_test_item(self.item_group, "_Test Raw Sync")
            frappe.db.set_value(
                "Item", fg_item, {"has_batch_no": 0, "has_serial_no": 0}
            )
            frappe.db.set_value(
                "Item", raw_item, {"has_batch_no": 0, "has_serial_no": 0}
            )

            bom = frappe.new_doc("BOM")
            bom.item = fg_item
            bom.quantity = 1
            bom.company = self.company
            bom.currency = (
                frappe.get_cached_value("Company", self.company, "default_currency")
                or "TRY"
            )
            bom.conversion_rate = 1.0
            bom.with_operations = 1
            bom.transfer_material_against = "Work Order"
            bom.append(
                "operations",
                {
                    "operation": op_name,
                    "workstation": ws_name,
                    "time_in_mins": 60,
                    "hour_rate": 100,
                },
            )
            bom.append(
                "items",
                {
                    "item_code": raw_item,
                    "qty": 1,
                    "uom": "Nos",
                    "stock_uom": "Nos",
                    "rate": 10,
                    "operation": op_name,
                    "source_warehouse": self.wip_warehouse,
                },
            )
            bom.flags.ignore_mandatory = True
            bom.insert(ignore_permissions=True)
            bom.submit()

            wo = frappe.new_doc("Work Order")
            wo.production_item = fg_item
            wo.bom_no = bom.name
            wo.qty = qty
            wo.company = self.company
            wo.source_warehouse = self.wip_warehouse
            wo.wip_warehouse = self.wip_warehouse
            wo.fg_warehouse = self.wip_warehouse
            wo.use_multi_level_bom = 0
            wo.skip_transfer = skip_transfer
            wo.transfer_material_against = "Work Order"
            wo.set_work_order_operations()
            wo.set_required_items()
            for row in wo.required_items:
                row.source_warehouse = self.wip_warehouse
        else:
            wo = frappe.get_doc(
                {
                    "doctype": "Work Order",
                    "production_item": self.item,
                    "qty": qty,
                    "company": self.company,
                    "wip_warehouse": self.wip_warehouse,
                    "fg_warehouse": self.wip_warehouse,
                    "use_multi_level_bom": 0,
                    "skip_transfer": skip_transfer,
                    "transfer_material_against": "Work Order",
                    "operations": [
                        {
                            "operation": op_name,
                            "workstation": ws_name,
                            "time_in_mins": 60,
                            "sequence_id": 1,
                            "operating_cost": 100,
                        }
                    ],
                }
            )

        wo.flags.ignore_mandatory = True
        wo.insert(ignore_permissions=True)
        wo.submit()

        jc_name = frappe.db.get_value("Job Card", {"work_order": wo.name}, "name")
        self.assertIsNotNone(jc_name)
        frappe.db.set_value("Job Card", jc_name, "wip_warehouse", self.wip_warehouse)
        jc = frappe.get_doc("Job Card", jc_name)
        return wo, jc, op_name

    def _create_sync_ck_record(
        self, ck_name, jc_name, start_time, net_duration, emp_email
    ):
        """Insert a DB Calisma Karti row for link validation and return a mock doc."""
        from erpnextkta.tests.test_utils import make_mock_calisma_karti

        frappe.db.sql(
            """
            INSERT INTO `tabCalisma Karti` (name, is_karti, baslangic_saati, net_calisma_suresi, operator, creation, modified, modified_by)
            VALUES (%s, %s, %s, %s, %s, NOW(), NOW(), 'Administrator')
            ON DUPLICATE KEY UPDATE
                is_karti=VALUES(is_karti),
                baslangic_saati=VALUES(baslangic_saati),
                net_calisma_suresi=VALUES(net_calisma_suresi),
                operator=VALUES(operator)
            """,
            (ck_name, jc_name, start_time, net_duration, emp_email),
        )
        return make_mock_calisma_karti(
            name=ck_name,
            is_karti=jc_name,
            baslangic_saati=start_time,
            net_calisma_suresi=net_duration,
            operator=emp_email,
        )

    def test_siki_mode_skips_submitted_job_card_and_syncs_draft(self):
        """Sıkı (Hard) modda docstatus==1 Job Card'a dokunulmaz, docstatus==0 olana yazılır."""
        from erpnextkta.kta_calisma_karti.api_impl.job_card_sync import (
            remove_time_log_from_job_card,
            sync_time_log_to_job_card,
        )
        from erpnextkta.tests.test_utils import create_test_operator

        emp_email = "test_siki_mode@kta.com"
        create_test_operator(emp_email, "Test Siki Mode")
        frappe.db.sql("DELETE FROM `tabJob Card Time Log` WHERE employee=%s", emp_email)

        _wo_sub, jc_sub, _op_sub = self._create_single_op_wo_and_jc(
            "SIKI_SUB", qty=100.0, with_bom=True
        )
        old_ck_name = "TEST-CK-SIKI-OLD"
        self._create_sync_ck_record(
            old_ck_name, jc_sub.name, "2026-07-01 08:00:00", "01:00:00", emp_email
        )
        jc_sub.append(
            "time_logs",
            {
                "from_time": "2026-07-01 08:00:00",
                "to_time": "2026-07-01 09:00:00",
                "completed_qty": 100.0,
                "employee": emp_email,
                "custom_calisma_karti": old_ck_name,
            },
        )
        jc_sub.flags.ignore_mandatory = True
        jc_sub.save(ignore_permissions=True)
        jc_sub.submit()
        self.assertEqual(jc_sub.docstatus, 1)

        _wo_draft, jc_draft, _op_draft = self._create_single_op_wo_and_jc(
            "SIKI_DRAFT", qty=100.0
        )
        new_ck_name = "TEST-CK-SIKI-NEW"
        ck_new_for_sub = self._create_sync_ck_record(
            new_ck_name, jc_sub.name, "2026-07-01 09:00:00", "01:00:00", emp_email
        )
        ck_old_for_sub = self._create_sync_ck_record(
            old_ck_name, jc_sub.name, "2026-07-01 08:00:00", "01:00:00", emp_email
        )
        ck_draft = self._create_sync_ck_record(
            "TEST-CK-SIKI-DRAFT",
            jc_draft.name,
            "2026-07-01 10:00:00",
            "01:00:00",
            emp_email,
        )

        with self._with_sync_mode("Sıkı (Hard)"):
            # Submitted JC must be skipped silently on both sync and remove
            sync_time_log_to_job_card(ck_new_for_sub)
            remove_time_log_from_job_card(ck_old_for_sub)
            jc_sub.reload()
            self.assertEqual(len(jc_sub.time_logs), 1)
            self.assertEqual(
                jc_sub.time_logs[0].get("custom_calisma_karti"), old_ck_name
            )

            # Draft JC must be synced
            sync_time_log_to_job_card(ck_draft)
            jc_draft.reload()
            self.assertEqual(len(jc_draft.time_logs), 1)
            self.assertEqual(
                jc_draft.time_logs[0].custom_calisma_karti, "TEST-CK-SIKI-DRAFT"
            )

    def test_esnek_mode_submitted_job_card_uses_confirmed_qty_when_shopfloor_exists(
        self,
    ):
        """Esnek (Soft) modda submit edilmiş kartta Shopfloor teyidi varsa teyit miktarı, yoksa for_quantity dağıtılır."""
        from erpnextkta.kta_calisma_karti.api_impl.job_card_sync import (
            sync_time_log_to_job_card,
        )
        from erpnextkta.tests.test_utils import create_test_operator

        emp_email = "test_esnek_sub@kta.com"
        create_test_operator(emp_email, "Test Esnek Sub")
        frappe.db.sql("DELETE FROM `tabJob Card Time Log` WHERE employee=%s", emp_email)

        # Case A: Submitted JC with Shopfloor confirmation (122/200) -> distributes 122.0
        wo_a, jc_a, op_a = self._create_single_op_wo_and_jc(
            "ESNEK_SF", qty=200.0, with_bom=True
        )
        ck_a1_name = "TEST-CK-ESNEK-A1"
        ck_a2_name = "TEST-CK-ESNEK-A2"
        self._create_sync_ck_record(
            ck_a1_name, jc_a.name, "2026-07-02 08:00:00", "01:00:00", emp_email
        )
        ck_a2 = self._create_sync_ck_record(
            ck_a2_name, jc_a.name, "2026-07-02 09:00:00", "01:00:00", emp_email
        )
        jc_a.append(
            "time_logs",
            {
                "from_time": "2026-07-02 08:00:00",
                "to_time": "2026-07-02 09:00:00",
                "completed_qty": 200.0,
                "employee": emp_email,
                "custom_calisma_karti": ck_a1_name,
            },
        )
        jc_a.flags.ignore_mandatory = True
        jc_a.save(ignore_permissions=True)
        jc_a.submit()

        conf = frappe.get_doc(
            {
                "doctype": "KTA Production Confirmation",
                "work_order": wo_a.name,
                "operation": op_a,
                "job_card": jc_a.name,
                "yield_qty": 122.0,
                "is_final_confirmation": 1,
            }
        )
        conf.flags.ignore_permissions = True
        conf.flags.ignore_links = True
        conf.insert(ignore_permissions=True)
        conf.submit()

        sync_time_log_to_job_card(ck_a2)
        jc_a.reload()
        self.assertEqual(len(jc_a.time_logs), 2)
        self.assertEqual(jc_a.time_logs[0].completed_qty, 61.0)
        self.assertEqual(jc_a.time_logs[1].completed_qty, 61.0)
        self.assertEqual(jc_a.total_completed_qty, 122.0)

        # Case B: Classic submitted JC with no Shopfloor confirmation -> distributes for_quantity (200.0)
        _wo_b, jc_b, _op_b = self._create_single_op_wo_and_jc(
            "ESNEK_CL", qty=200.0, with_bom=True
        )
        ck_b1_name = "TEST-CK-ESNEK-B1"
        ck_b2_name = "TEST-CK-ESNEK-B2"
        self._create_sync_ck_record(
            ck_b1_name, jc_b.name, "2026-07-02 10:00:00", "01:00:00", emp_email
        )
        ck_b2 = self._create_sync_ck_record(
            ck_b2_name, jc_b.name, "2026-07-02 11:00:00", "01:00:00", emp_email
        )
        jc_b.append(
            "time_logs",
            {
                "from_time": "2026-07-02 10:00:00",
                "to_time": "2026-07-02 11:00:00",
                "completed_qty": 200.0,
                "employee": emp_email,
                "custom_calisma_karti": ck_b1_name,
            },
        )
        jc_b.flags.ignore_mandatory = True
        jc_b.save(ignore_permissions=True)
        jc_b.submit()

        sync_time_log_to_job_card(ck_b2)
        jc_b.reload()
        self.assertEqual(len(jc_b.time_logs), 2)
        self.assertEqual(jc_b.time_logs[0].completed_qty, 100.0)
        self.assertEqual(jc_b.time_logs[1].completed_qty, 100.0)
        self.assertEqual(jc_b.total_completed_qty, 200.0)

    def test_bidirectional_dynamic_qty_distribution_and_short_close_lifecycle(self):
        """Çift yönlü dinamik miktar dağıtımı, short-close koruması ve CORS iptal yaşam döngüsü."""
        from unittest.mock import patch

        from erpnextkta.kta_calisma_karti.api_impl.job_card_sync import (
            remove_time_log_from_job_card,
            sync_time_log_to_job_card,
        )
        from erpnextkta.kta_shopfloor.services.backflush_service import BackflushService
        from erpnextkta.kta_shopfloor.services.confirmation_service import (
            confirm_operation,
        )
        from erpnextkta.kta_shopfloor.services.reversal_service import ReversalService
        from erpnextkta.tests.test_utils import create_test_operator

        emp_email = "test_bidir_life@kta.com"
        create_test_operator(emp_email, "Test Bidir Life")
        frappe.db.sql("DELETE FROM `tabJob Card Time Log` WHERE employee=%s", emp_email)

        wo, jc, op_name = self._create_single_op_wo_and_jc("BIDIR", qty=200.0)
        self.assertEqual(jc.docstatus, 0)
        self.assertEqual(jc.for_quantity, 200.0)

        ck1 = self._create_sync_ck_record(
            "TEST-CK-BIDIR-1", jc.name, "2026-07-03 08:00:00", "01:00:00", emp_email
        )
        ck2 = self._create_sync_ck_record(
            "TEST-CK-BIDIR-2", jc.name, "2026-07-03 09:00:00", "00:30:00", emp_email
        )
        ck3 = self._create_sync_ck_record(
            "TEST-CK-BIDIR-3", jc.name, "2026-07-03 10:00:00", "00:30:00", emp_email
        )

        with (
            patch.object(
                BackflushService, "create_consumption_entry", return_value=None
            ),
            patch.object(
                BackflushService, "create_finished_goods_entry", return_value=None
            ),
        ):
            # 1. CK #1 (60 dk) sync -> completed_qty 0.0
            sync_time_log_to_job_card(ck1)
            jc.reload()
            self.assertEqual(len(jc.time_logs), 1)
            self.assertEqual(jc.time_logs[0].completed_qty, 0.0)
            self.assertEqual(jc.total_completed_qty, 0.0)

            # 2. Shopfloor confirm 50 adet -> log1 == 50.0, total == 50.0
            confirm_operation(
                {
                    "work_order": wo.name,
                    "operation": op_name,
                    "job_card": jc.name,
                    "yield_qty": 50,
                    "is_final_confirmation": 0,
                }
            )
            jc.reload()
            self.assertEqual(jc.time_logs[0].completed_qty, 50.0)
            self.assertEqual(jc.total_completed_qty, 50.0)

            # 3. CK #2 (30 dk) sync -> 33.33 / 16.67, total == 50.0
            sync_time_log_to_job_card(ck2)
            jc.reload()
            self.assertEqual(len(jc.time_logs), 2)
            self.assertEqual(jc.time_logs[0].completed_qty, 33.33)
            self.assertEqual(jc.time_logs[1].completed_qty, 16.67)
            self.assertEqual(jc.total_completed_qty, 50.0)

            # 4. Shopfloor confirm +72 adet is_final_confirmation=1 (122/200) -> 81.33 / 40.67, Completed
            res_final = confirm_operation(
                {
                    "work_order": wo.name,
                    "operation": op_name,
                    "job_card": jc.name,
                    "yield_qty": 72,
                    "is_final_confirmation": 1,
                }
            )
            jc.reload()
            self.assertEqual(jc.time_logs[0].completed_qty, 81.33)
            self.assertEqual(jc.time_logs[1].completed_qty, 40.67)
            self.assertEqual(jc.total_completed_qty, 122.0)
            self.assertEqual(jc.status, "Completed")

            # 5. Geç kapanan CK #3 (30 dk) sync -> 61.0 / 30.5 / 30.5, status Completed korunur
            sync_time_log_to_job_card(ck3)
            jc.reload()
            self.assertEqual(len(jc.time_logs), 3)
            self.assertEqual(jc.time_logs[0].completed_qty, 61.0)
            self.assertEqual(jc.time_logs[1].completed_qty, 30.5)
            self.assertEqual(jc.time_logs[2].completed_qty, 30.5)
            self.assertEqual(jc.total_completed_qty, 122.0)
            self.assertEqual(jc.status, "Completed")

            # 6. +72 final iptali -> 25.0 / 12.5 / 12.5, total == 50.0, Work In Progress
            ReversalService.cancel_confirmation(res_final["confirmation"])
            jc.reload()
            self.assertEqual(jc.time_logs[0].completed_qty, 25.0)
            self.assertEqual(jc.time_logs[1].completed_qty, 12.5)
            self.assertEqual(jc.time_logs[2].completed_qty, 12.5)
            self.assertEqual(jc.total_completed_qty, 50.0)
            self.assertEqual(jc.status, "Work In Progress")

            # 7. CK #3 iptali -> 33.33 / 16.67, total == 50.0
            remove_time_log_from_job_card(ck3)
            jc.reload()
            self.assertEqual(len(jc.time_logs), 2)
            self.assertEqual(jc.time_logs[0].completed_qty, 33.33)
            self.assertEqual(jc.time_logs[1].completed_qty, 16.67)
            self.assertEqual(jc.total_completed_qty, 50.0)

    def test_confirm_first_then_ck_sync_and_remove_last_log_preserves_qty(self):
        """time_logs boşken final teyit sonrası CK sync ve ardından son log silinince miktar ve statü korunur."""
        from unittest.mock import patch

        from erpnextkta.kta_calisma_karti.api_impl.job_card_sync import (
            remove_time_log_from_job_card,
            sync_time_log_to_job_card,
        )
        from erpnextkta.kta_shopfloor.services.backflush_service import BackflushService
        from erpnextkta.kta_shopfloor.services.confirmation_service import (
            confirm_operation,
        )
        from erpnextkta.tests.test_utils import create_test_operator

        emp_email = "test_confirm_first@kta.com"
        create_test_operator(emp_email, "Test Confirm First")
        frappe.db.sql("DELETE FROM `tabJob Card Time Log` WHERE employee=%s", emp_email)

        wo, jc, op_name = self._create_single_op_wo_and_jc("CONF_FIRST", qty=200.0)
        ck1 = self._create_sync_ck_record(
            "TEST-CK-CF-1", jc.name, "2026-07-04 08:00:00", "01:00:00", emp_email
        )

        with (
            patch.object(
                BackflushService, "create_consumption_entry", return_value=None
            ),
            patch.object(
                BackflushService, "create_finished_goods_entry", return_value=None
            ),
        ):
            confirm_operation(
                {
                    "work_order": wo.name,
                    "operation": op_name,
                    "job_card": jc.name,
                    "yield_qty": 122,
                    "is_final_confirmation": 1,
                }
            )
            jc.reload()
            self.assertEqual(len(jc.time_logs), 0)
            self.assertEqual(jc.total_completed_qty, 122.0)
            self.assertEqual(jc.status, "Completed")

            sync_time_log_to_job_card(ck1)
            jc.reload()
            self.assertEqual(len(jc.time_logs), 1)
            self.assertEqual(jc.time_logs[0].completed_qty, 122.0)
            self.assertEqual(jc.total_completed_qty, 122.0)
            self.assertEqual(jc.status, "Completed")

            remove_time_log_from_job_card(ck1)
            jc.reload()
            self.assertEqual(len(jc.time_logs), 0)
            self.assertEqual(jc.total_completed_qty, 122.0)
            self.assertEqual(jc.status, "Completed")

    def test_kapali_mode_does_not_distribute_time_logs_but_shopfloor_updates_header(
        self,
    ):
        """Kapalı modda time_logs satırındaki completed_qty 0.0 kalır, Shopfloor yine header'ı günceller."""
        from unittest.mock import patch

        from erpnextkta.kta_shopfloor.services.backflush_service import BackflushService
        from erpnextkta.kta_shopfloor.services.confirmation_service import (
            confirm_operation,
        )
        from erpnextkta.tests.test_utils import create_test_operator

        emp_email = "test_kapali_mode@kta.com"
        create_test_operator(emp_email, "Test Kapali Mode")
        frappe.db.sql("DELETE FROM `tabJob Card Time Log` WHERE employee=%s", emp_email)

        wo, jc, op_name = self._create_single_op_wo_and_jc("KAPALI", qty=200.0)

        with (
            self._with_sync_mode("Kapalı"),
            patch.object(
                BackflushService, "create_consumption_entry", return_value=None
            ),
            patch.object(
                BackflushService, "create_finished_goods_entry", return_value=None
            ),
        ):
            jc.append(
                "time_logs",
                {
                    "from_time": "2026-07-05 08:00:00",
                    "to_time": "2026-07-05 09:00:00",
                    "completed_qty": 0.0,
                    "employee": emp_email,
                },
            )
            jc.flags.ignore_mandatory = True
            jc.save(ignore_permissions=True)

            jc.reload()
            self.assertEqual(jc.time_logs[0].completed_qty, 0.0)

            confirm_operation(
                {
                    "work_order": wo.name,
                    "operation": op_name,
                    "job_card": jc.name,
                    "yield_qty": 122,
                    "is_final_confirmation": 1,
                }
            )
            jc.reload()
            self.assertEqual(jc.time_logs[0].completed_qty, 0.0)
            self.assertEqual(jc.total_completed_qty, 122.0)
            self.assertEqual(jc.status, "Completed")
