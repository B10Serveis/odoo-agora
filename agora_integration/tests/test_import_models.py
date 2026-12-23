import json
from unittest.mock import Mock, patch

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestAgoraCatalogImports(TransactionCase):
    def setUp(self):
        super().setUp()
        self.config = self.env["pos.config"].create({
            "name": "Agora catalog test POS",
            "is_agora": True,
            "agora_api_url": "https://agora.example.test",
            "agora_api_token": "catalog-test-token",
        })

    def _response(self, key, rows):
        response = Mock(status_code=200)
        response.json.return_value = {key: rows}
        return response

    def test_family_update_keeps_mapping_and_refreshes_hierarchy(self):
        Family = self.env["pos.agora.family"]
        first_payload = [{
            "Id": 10,
            "Name": "Begudes",
            "ShowInPos": True,
        }, {
            "Id": 11,
            "Name": "Cafès",
            "ParentFamilyId": 10,
            "ShowInPos": True,
        }]
        with patch(
            "odoo.addons.agora_integration.models.pos_agora_family.requests.get",
            return_value=self._response("Families", first_payload),
        ):
            result = Family.import_from_pos_config(self.config)

        self.assertEqual(result, {"created": 2, "updated": 0, "deleted": 0})
        child = Family.search([
            ("pos_config_id", "=", self.config.id), ("agora_id", "=", 11),
        ])
        category = self.env["pos.category"].create({"name": "Cafès Odoo"})
        child.pos_category_id = category

        updated_payload = [{
            "Id": 10,
            "Name": "Begudes",
            "ShowInPos": True,
        }, {
            "Id": 11,
            "Name": "Cafès i infusions",
            "ParentFamilyId": 10,
            "ShowInPos": True,
        }]
        with patch(
            "odoo.addons.agora_integration.models.pos_agora_family.requests.get",
            return_value=self._response("Families", updated_payload),
        ):
            result = Family.import_from_pos_config(self.config)

        child.invalidate_recordset()
        self.assertEqual(result, {"created": 0, "updated": 2, "deleted": 0})
        self.assertEqual(child.name, "Cafès i infusions")
        self.assertEqual(child.parent_family_id.agora_id, 10)
        self.assertEqual(child.pos_category_id, category)

    def test_pricelist_update_keeps_odoo_mapping(self):
        Pricelist = self.env["pos.agora.pricelist"]
        payload = [{"Id": 3, "Name": "Terrassa", "VatIncluded": True}]
        with patch(
            "odoo.addons.agora_integration.models.pos_agora_pricelist.requests.get",
            return_value=self._response("PriceLists", payload),
        ):
            Pricelist.import_from_pos_config(self.config)

        imported = Pricelist.search([
            ("pos_config_id", "=", self.config.id), ("agora_id", "=", 3),
        ])
        mapped = self.env["product.pricelist"].create({
            "name": "Terrassa Odoo",
            "company_id": self.config.company_id.id,
            "currency_id": self.config.currency_id.id,
        })
        imported.odoo_pricelist_id = mapped

        payload[0]["Name"] = "Terrassa actualitzada"
        with patch(
            "odoo.addons.agora_integration.models.pos_agora_pricelist.requests.get",
            return_value=self._response("PriceLists", payload),
        ):
            result = Pricelist.import_from_pos_config(self.config)

        imported.invalidate_recordset()
        self.assertEqual(result, {"created": 0, "updated": 1, "deleted": 0})
        self.assertEqual(imported.name, "Terrassa actualitzada")
        self.assertEqual(imported.odoo_pricelist_id, mapped)

    def test_payment_import_retains_mapping_when_method_disappears(self):
        PaymentMethod = self.env["pos.agora.payment.method"]
        payload = [{"Id": 2, "Name": "Targeta", "IsValidForSale": True}]
        with patch(
            "odoo.addons.agora_integration.models.pos_agora_payment_method.requests.get",
            return_value=self._response("PaymentMethods", payload),
        ):
            result = PaymentMethod.import_from_pos_config(self.config)

        self.assertEqual(result, {"created": 2, "updated": 0, "not_returned": 0})
        cash = PaymentMethod.search([
            ("pos_config_id", "=", self.config.id), ("agora_id", "=", 1),
        ])
        source = PaymentMethod.search([
            ("pos_config_id", "=", self.config.id), ("agora_id", "=", 2),
        ])
        self.assertTrue(cash.is_synthetic)
        self.assertTrue(cash.present_in_last_import)

        odoo_method = self.env["pos.payment.method"].create({
            "name": "Targeta Odoo",
            "company_id": self.config.company_id.id,
            "config_ids": [(4, self.config.id)],
        })
        source.odoo_payment_method_id = odoo_method

        with patch(
            "odoo.addons.agora_integration.models.pos_agora_payment_method.requests.get",
            return_value=self._response("PaymentMethods", []),
        ):
            result = PaymentMethod.import_from_pos_config(self.config)

        source.invalidate_recordset()
        self.assertEqual(result, {"created": 0, "updated": 1, "not_returned": 1})
        self.assertFalse(source.present_in_last_import)
        self.assertEqual(source.mapping_status, "missing")
        self.assertEqual(source.odoo_payment_method_id, odoo_method)

    def test_terminal_catalog_refreshes_names_without_duplicate_rows(self):
        Terminal = self.env["pos.agora.terminal.lookup"]
        payload = {"WorkplacesSummary": [{
            "Id": 5,
            "Name": "Local",
            "PosGroups": [{"PointsOfSale": [{"Id": 8, "Name": "Barra"}]}],
        }]}
        self.assertEqual(Terminal._sync_workplaces_summary(self.config, payload), 1)
        terminal = Terminal.search([
            ("pos_config_id", "=", self.config.id), ("agora_pos_id", "=", 8),
        ])
        self.assertEqual(terminal.name, "Barra")
        self.assertEqual(terminal.workplace_name, "Local")

        payload["WorkplacesSummary"][0]["PosGroups"][0]["PointsOfSale"][0]["Name"] = "Barra 2"
        self.assertEqual(Terminal._sync_workplaces_summary(self.config, payload), 1)
        self.assertEqual(terminal.name, "Barra 2")
        self.assertEqual(Terminal.search_count([
            ("pos_config_id", "=", self.config.id), ("agora_pos_id", "=", 8),
        ]), 1)


@tagged("post_install", "-at_install")
class TestAgoraProductAndCloseoutParsing(TransactionCase):
    def setUp(self):
        super().setUp()
        self.config = self.env["pos.config"].create({
            "name": "Agora parsing test POS",
            "is_agora": True,
            "agora_api_url": "https://agora.example.test",
            "agora_api_token": "parsing-test-token",
        })

    def test_product_stock_mode_zero_is_known_and_not_stock_controlled(self):
        Product = self.env["pos.agora.product"]
        values, prices = Product._normalize_agora_product({
            "Id": 1,
            "Name": "Cafè",
            "VatId": 1,
            "StockControlMode": 0,
        })
        self.assertEqual(prices, [])
        self.assertEqual(values["stock_control_mode"], 0)
        self.assertTrue(values["stock_control_mode_known"])

        imported = Product.create({
            **values,
            "pos_config_id": self.config.id,
        })
        self.assertFalse(imported.stock_controlled)

    def test_missing_stock_mode_stays_unknown_and_zero_price_is_retained(self):
        Product = self.env["pos.agora.product"]
        values, prices = Product._normalize_agora_product({
            "Id": 2,
            "Name": "Aigua",
            "VatId": 1,
            "Prices": [{"PriceListId": 4, "MainPrice": 0}],
        })
        self.assertNotIn("stock_control_mode_known", values)
        self.assertEqual(len(prices), 1)
        self.assertEqual(prices[0]["main_price"], 0.0)
        self.assertFalse(prices[0]["price_is_manual"])

        _values_without_prices, no_prices = Product._normalize_agora_product({
            "Id": 3,
            "Name": "Aigua petita",
            "VatId": 1,
        })
        self.assertEqual(no_prices, [])

    def test_closeout_parser_ignores_open_rows_and_keeps_payment_balances(self):
        Closeout = self.env["pos.agora.closeout"]
        self.assertFalse(Closeout._normalize_closeout({
            "Id": 30,
            "PosId": 8,
            "WorkplaceId": 5,
            "BusinessDay": "2026-12-23",
        }, self.config))

        values = Closeout._normalize_closeout({
            "Id": 31,
            "PosId": 8,
            "WorkplaceId": 5,
            "BusinessDay": "2026-12-23",
            "OpenDate": "2026-12-23T09:00:00",
            "CloseDate": "2026-12-23T17:00:00",
            "InitialAmount": 10.0,
            "ExpectedEndAmount": 42.0,
            "ActualEndAmount": 41.5,
            "Balances": [{
                "PaymentMethodId": 1,
                "InitialAmount": 10.0,
                "ExpectedEndAmount": 42.0,
                "ActualEndAmount": 41.5,
            }],
        }, self.config)
        self.assertEqual(values["agora_id"], 31)
        self.assertEqual(values["pos_id"], 8)
        self.assertEqual(len(values["balance_ids"]), 2)
        self.assertEqual(values["balance_ids"][1][2]["actual_end_amount"], 41.5)

    def test_duplicate_payment_balances_are_rejected(self):
        Closeout = self.env["pos.agora.closeout"]
        with self.assertRaises(UserError):
            Closeout._normalize_closeout({
                "Id": 32,
                "PosId": 8,
                "WorkplaceId": 5,
                "BusinessDay": "2026-12-23",
                "CloseDate": "2026-12-23T17:00:00",
                "Balances": [
                    {"PaymentMethodId": 1},
                    {"PaymentMethodId": 1},
                ],
            }, self.config)


@tagged("post_install", "-at_install")
class TestAgoraTicketTaxMapping(TransactionCase):
    def setUp(self):
        super().setUp()
        self.config = self.env["pos.config"].create({
            "name": "Agora invoice test POS",
            "is_agora": True,
        })
        tax_group = self.env.ref("account.tax_group_taxes")
        tax_values = {
            "company_id": self.config.company_id.id,
            "country_id": self.env.ref("base.es").id,
            "tax_group_id": tax_group.id,
            "type_tax_use": "sale",
            "amount_type": "percent",
        }
        self.vat = self.env["account.tax"].create({
            **tax_values, "name": "Agora VAT test", "amount": 21.0,
        })
        self.surcharge = self.env["account.tax"].create({
            **tax_values, "name": "Agora surcharge test", "amount": 5.2,
        })
        self.agora_tax = self.env["pos.agora.tax"].create({
            "pos_config_id": self.config.id,
            "agora_id": 4,
            "name": "General",
            "vat_rate": 0.21,
            "surcharge_rate": 0.052,
            "odoo_tax_id": self.vat.id,
            "odoo_surcharge_tax_id": self.surcharge.id,
        })
        self.closeout = self.env["pos.agora.closeout"].create({
            "pos_config_id": self.config.id,
            "agora_id": 41,
            "pos_id": 8,
            "workplace_id": 5,
            "business_day": "2026-12-23",
        })
        self.ticket = self.env["pos.agora.ticket"].create({
            "closeout_id": self.closeout.id,
            "serie": "T",
            "number": "1",
            "document_type": "BasicInvoice",
            "business_day": "2026-12-23",
        })

    def test_equivalence_surcharge_only_applies_when_customer_requests_it(self):
        line = {"VatId": 4, "VatRate": 0.21, "SurchargeRate": 0.052}
        without_surcharge = self.ticket._mapped_taxes(line, apply_surcharge=False)
        with_surcharge = self.ticket._mapped_taxes(line, apply_surcharge=True)

        self.assertEqual(without_surcharge, self.vat)
        self.assertEqual(with_surcharge, self.vat | self.surcharge)

    def test_invoice_total_includes_only_vat_without_surcharge(self):
        pricelist = self.env["product.pricelist"].create({
            "name": "Agora invoice test pricelist",
            "company_id": self.config.company_id.id,
            "currency_id": self.config.currency_id.id,
        })
        self.config.pricelist_id = pricelist

        journal = self.env["account.journal"].create({
            "name": "Agora test cash journal",
            "code": "AGTST",
            "type": "cash",
            "company_id": self.config.company_id.id,
        })
        payment_method = self.env["pos.payment.method"].create({
            "name": "Agora test cash",
            "company_id": self.config.company_id.id,
            "journal_id": journal.id,
            "config_ids": [(4, self.config.id)],
        })
        self.env["pos.agora.payment.method"].create({
            "pos_config_id": self.config.id,
            "agora_id": 1,
            "name": "Efectiu",
            "odoo_payment_method_id": payment_method.id,
        })

        template = self.env["product.template"].create({
            "name": "Agora test product",
            "company_id": False,
            "sale_ok": True,
            "available_in_pos": True,
            "taxes_id": [(6, 0, self.vat.ids)],
        })
        self.env["pos.agora.product"].create({
            "pos_config_id": self.config.id,
            "agora_id": 7,
            "name": "Product in Agora",
            "agora_tax_id": 4,
            "tax_id": self.agora_tax.id,
            "product_id": template.product_variant_id.id,
        })

        payload = {
            "DocumentType": "BasicInvoice",
            "Date": "2026-12-23T12:00:00",
            "Customer": {"ApplySurcharge": False},
            "InvoiceItems": [{
                "ContentType": "T",
                "VatIncluded": True,
                "Lines": [{
                    "Type": "Standard",
                    "ProductId": 7,
                    "VatId": 4,
                    "VatRate": 0.21,
                    "SurchargeRate": 0.052,
                    "Quantity": 1,
                    "TotalAmount": 1.38,
                }],
            }],
            "Totals": {"GrossAmount": 1.38, "VatAmount": 0.24},
            "Payments": [{"MethodId": 1, "Amount": 1.38}],
        }
        self.ticket.with_context(_agora_ticket_import=True).write({
            "source_payload": json.dumps(payload),
        })

        values = self.ticket._prepare_order_values()

        self.assertAlmostEqual(values["amount_total"], 1.38)
        self.assertEqual(values["lines"][0][2]["tax_ids"], [(6, 0, self.vat.ids)])
        self.assertAlmostEqual(values["lines"][0][2]["price_subtotal_incl"], 1.38)
        self.assertEqual(values["lines"][0][2]["customer_note"], False)
