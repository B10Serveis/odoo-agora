import math

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.float_utils import float_compare, float_is_zero


class PosAgoraTax(models.Model):
    _name = "pos.agora.tax"
    _description = "Imported Agora Tax"
    _order = "connection_id, agora_id"
    _check_company_auto = True
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "agora_id",
        "name",
        "vat_rate",
        "surcharge_rate",
        "enabled",
        "last_imported_at",
        "connection_id",
    }

    connection_id = fields.Many2one(
        "pos.agora.connection",
        string="Agora Connection",
        required=False,
        index=True,
        ondelete="restrict",
        readonly=True,
    )
    company_id = fields.Many2one(
        related="connection_id.company_id",
        string="Company",
        store=True,
        readonly=True,
        index=True,
    )
    agora_id = fields.Integer(
        string="Agora ID",
        required=True,
        readonly=True,
        group_operator=False,
    )
    name = fields.Char(string="Name in Agora", required=True, readonly=True)
    vat_rate = fields.Float(
        string="Agora VAT",
        digits=(16, 6),
        required=True,
        readonly=True,
        group_operator=False,
    )
    surcharge_rate = fields.Float(
        string="Agora Equivalence Surcharge",
        digits=(16, 6),
        required=True,
        readonly=True,
        group_operator=False,
    )
    enabled = fields.Boolean(string="Active in Agora", readonly=True)
    last_imported_at = fields.Datetime(
        string="Last Import",
        readonly=True,
        copy=False,
    )
    odoo_tax_id = fields.Many2one(
        "account.tax",
        string="Odoo VAT Tax",
        check_company=True,
        domain="[('company_id', '=', company_id), ('type_tax_use', '=', 'sale')]",
    )
    odoo_surcharge_tax_id = fields.Many2one(
        "account.tax",
        string="Odoo Surcharge Tax",
        check_company=True,
        domain="[('company_id', '=', company_id), ('type_tax_use', '=', 'sale')]",
    )
    mapping_status = fields.Selection(
        [
            ("unmapped", _("Pending Mapping")),
            ("partial", _("Partial Mapping")),
            ("mapped", _("Mapped Correctly")),
            ("rate_mismatch", _("Different Tax Rate")),
        ],
        string="Mapping Status",
        compute="_compute_mapping_status",
        store=True,
    )

    _sql_constraints = [
        (
            "pos_agora_tax_connection_id_unique",
            "unique(connection_id, agora_id)",
            _("This Agora tax already exists for this connection."),
        ),
        (
            "pos_agora_tax_id_range",
            "check(agora_id >= 1 and agora_id <= 10)",
            _("An Agora tax ID must be between 1 and 10."),
        ),
    ]

    @api.depends(
        "vat_rate",
        "surcharge_rate",
        "odoo_tax_id",
        "odoo_tax_id.amount",
        "odoo_tax_id.amount_type",
        "odoo_surcharge_tax_id",
        "odoo_surcharge_tax_id.amount",
        "odoo_surcharge_tax_id.amount_type",
    )
    def _compute_mapping_status(self):
        for tax in self:
            has_surcharge = not float_is_zero(tax.surcharge_rate, precision_digits=6)
            if not tax.odoo_tax_id and not tax.odoo_surcharge_tax_id:
                tax.mapping_status = "unmapped"
            elif not tax.odoo_tax_id or (has_surcharge and not tax.odoo_surcharge_tax_id):
                tax.mapping_status = "partial"
            elif (
                not self._odoo_tax_matches_rate(tax.odoo_tax_id, tax.vat_rate)
                or (
                    has_surcharge
                    and not self._odoo_tax_matches_rate(
                        tax.odoo_surcharge_tax_id, tax.surcharge_rate
                    )
                )
                or (not has_surcharge and tax.odoo_surcharge_tax_id)
            ):
                tax.mapping_status = "rate_mismatch"
            else:
                tax.mapping_status = "mapped"

    @api.model
    def _odoo_tax_matches_rate(self, odoo_tax, agora_rate):
        return bool(
            odoo_tax
            and odoo_tax.amount_type == "percent"
            and float_compare(
                odoo_tax.amount,
                agora_rate * 100,
                precision_digits=4,
            ) == 0
        )

    @api.constrains("connection_id", "odoo_tax_id", "odoo_surcharge_tax_id", "company_id")
    def _check_odoo_tax_mappings(self):
        for record in self:
            if not record.connection_id:
                raise ValidationError(_("An imported Agora tax must belong to a connection."))
            for tax in (record.odoo_tax_id, record.odoo_surcharge_tax_id):
                if tax and tax.type_tax_use != "sale":
                    raise ValidationError(_(
                        "Only Odoo taxes for sales can be mapped."
                    ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_tax_import")
        ):
            raise AccessError(_(
                "Imported Agora data can only be changed by updating the import."
            ))
        return super().write(values)

    def unlink(self):
        if (
            any(tax.enabled for tax in self)
            and not self.env.context.get("_agora_tax_import")
        ):
            raise UserError(_(
                "Only taxes disabled in Agora can be deleted manually."
            ))
        return super().unlink()

    @api.model
    def import_from_pos_config(self, pos_config, replace_existing=False):
        """Import the VAT catalog, optionally replacing its local mappings."""
        pos_config.ensure_one()
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Only point of sale managers can import Agora taxes."
            ))
        pos_config.check_access_rights("read")
        pos_config.check_access_rule("read")
        if not pos_config.sudo().is_agora:
            raise UserError(_(
                "The selected point of sale is not configured for Agora."
            ))

        # POS managers may run the import without being able to read the stored
        # credentials; the request is made server-side and never returns them.
        pos_config = pos_config.sudo()
        connection = pos_config.agora_connection_id
        if not connection:
            raise UserError(_("Select an Agora connection on the Odoo POS first."))
        payload = connection._get_json("/api/export-master/", {"filter": "Vats"}, timeout=20)

        vat_rows = payload.get("Vats") if isinstance(payload, dict) else None
        if not isinstance(vat_rows, list):
            raise UserError(_(
                "The Agora response does not contain the 'Vats' list."
            ))

        normalized_rows = []
        seen_ids = set()
        for row in vat_rows:
            normalized_rows.append(self._normalize_agora_vat(row, seen_ids))

        Tax = self.sudo().with_context(_agora_tax_import=True)
        existing_taxes = Tax.search([("connection_id", "=", connection.id)])
        taxes_by_agora_id = {tax.agora_id: tax for tax in existing_taxes}
        if replace_existing:
            existing_taxes.unlink()
            taxes_by_agora_id = {}

        imported_at = fields.Datetime.now()
        created_count = 0
        updated_count = 0
        for values in normalized_rows:
            values.update({
                "connection_id": connection.id,
                "last_imported_at": imported_at,
            })
            existing = taxes_by_agora_id.get(values["agora_id"])
            if existing:
                existing.with_context(_agora_tax_import=True).sudo().write(values)
                updated_count += 1
            else:
                Tax.create(values)
                created_count += 1

        deleted_count = 0
        if not replace_existing:
            stale_taxes = existing_taxes.filtered(
                lambda tax: tax.agora_id not in seen_ids
            )
            deleted_count = len(stale_taxes)
            stale_taxes.unlink()
        return {
            "created": created_count,
            "updated": updated_count,
            "deleted": deleted_count,
        }

    @api.model
    def _normalize_agora_vat(self, row, seen_ids):
        if not isinstance(row, dict):
            raise UserError(_("Agora returned a tax with an invalid format."))

        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int):
            raise UserError(_("The ID of a tax returned by Agora is invalid."))
        if not 1 <= agora_id <= 10:
            raise UserError(_(
                "ID %(id)s returned by Agora is outside the allowed range (1–10).",
                id=agora_id,
            ))
        if agora_id in seen_ids:
            raise UserError(_(
                "Agora returned tax ID %(id)s more than once.",
                id=agora_id,
            ))
        seen_ids.add(agora_id)

        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "The name of tax ID %(id)s returned by Agora is invalid.",
                id=agora_id,
            ))

        vat_rate = self._normalize_rate(row.get("VatRate"), "VatRate", agora_id)
        surcharge_rate = self._normalize_rate(
            row.get("SurchargeRate"), "SurchargeRate", agora_id
        )
        enabled = row.get("Enabled", True)
        if not isinstance(enabled, bool):
            raise UserError(_(
                "The status of tax ID %(id)s returned by Agora is invalid.",
                id=agora_id,
            ))
        return {
            "agora_id": agora_id,
            "name": name.strip(),
            "vat_rate": vat_rate,
            "surcharge_rate": surcharge_rate,
            "enabled": enabled,
        }

    @api.model
    def _normalize_rate(self, value, field_name, agora_id):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise UserError(_(
                "Field %(field)s of tax %(id)s returned by Agora is invalid.",
                field=field_name,
                id=agora_id,
            ))
        rate = float(value)
        if not math.isfinite(rate) or rate < 0:
            raise UserError(_(
                "Field %(field)s of tax %(id)s returned by Agora is invalid.",
                field=field_name,
                id=agora_id,
            ))
        return rate
