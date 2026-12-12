from urllib.parse import urljoin, urlsplit

import requests

from ..utils import parse_agora_datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosAgoraPricelist(models.Model):
    _name = "pos.agora.pricelist"
    _description = "Imported Agora Pricelist"
    _order = "pos_config_id, agora_id"
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "pos_config_id",
        "agora_id",
        "name",
        "vat_included",
        "deletion_date",
        "last_imported_at",
    }

    pos_config_id = fields.Many2one(
        "pos.config",
        string="Agora Point of Sale",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        domain=[("is_agora", "=", True)],
    )
    company_id = fields.Many2one(
        related="pos_config_id.company_id",
        string="Company",
        store=True,
        readonly=True,
        index=True,
    )
    company_currency_id = fields.Many2one(
        related="pos_config_id.company_id.currency_id",
        string="Company Currency",
        readonly=True,
    )
    agora_id = fields.Integer(
        string="Agora ID",
        required=True,
        readonly=True,
        group_operator=False,
    )
    name = fields.Char(string="Agora Pricelist Name", required=True, readonly=True)
    vat_included = fields.Boolean(
        string="Prices Include VAT in Agora",
        readonly=True,
        help=(
            "Agora indicates whether this pricelist includes VAT. This is retained "
            "to interpret prices when products are imported."
        ),
    )
    deletion_date = fields.Datetime(string="Archive Date in Agora", readonly=True)
    is_deleted = fields.Boolean(
        string="Archived in Agora",
        compute="_compute_is_deleted",
        store=True,
    )
    last_imported_at = fields.Datetime(
        string="Last Import",
        readonly=True,
        copy=False,
    )
    odoo_pricelist_id = fields.Many2one(
        "product.pricelist",
        string="Odoo Pricelist",
        domain=(
            "[('currency_id', '=', company_currency_id), '|', "
            "('company_id', '=', False), ('company_id', '=', company_id)]"
        ),
        help="Odoo pricelist linked to this Agora pricelist.",
    )
    mapping_status = fields.Selection(
        [("unmapped", _("Pending Mapping")), ("mapped", _("Mapped"))],
        string="Mapping Status",
        compute="_compute_mapping_status",
        store=True,
    )

    _sql_constraints = [
        (
            "pos_agora_pricelist_id_unique",
            "unique(pos_config_id, agora_id)",
            _("This Agora pricelist already exists for this point of sale."),
        ),
        (
            "pos_agora_pricelist_id_positive",
            "check(agora_id > 0)",
            _("An Agora pricelist ID must be greater than zero."),
        ),
        (
            "pos_agora_pricelist_mapping_unique",
            "unique(pos_config_id, odoo_pricelist_id)",
            _("An Odoo pricelist cannot be assigned to two Agora pricelists on the same POS."),
        ),
    ]

    @api.depends("deletion_date")
    def _compute_is_deleted(self):
        for pricelist in self:
            pricelist.is_deleted = bool(pricelist.deletion_date)

    @api.depends("odoo_pricelist_id")
    def _compute_mapping_status(self):
        for pricelist in self:
            pricelist.mapping_status = "mapped" if pricelist.odoo_pricelist_id else "unmapped"

    @api.constrains("odoo_pricelist_id", "company_id", "company_currency_id")
    def _check_odoo_pricelist(self):
        for record in self:
            target = record.odoo_pricelist_id
            if not target:
                continue
            if target.currency_id != record.company_currency_id:
                raise ValidationError(_(
                    "The Odoo pricelist must use the same currency as the POS company."
                ))
            if target.company_id and target.company_id != record.company_id:
                raise ValidationError(_(
                    "The Odoo pricelist must be shared or belong to the POS company."
                ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_pricelist_import")
        ):
            raise AccessError(_(
                "Imported Agora data can only be changed by updating the import."
            ))
        return super().write(values)

    def unlink(self):
        """Remove generated product-price rules before dropping their source tariff."""
        if (
            any(pricelist.odoo_pricelist_id for pricelist in self)
            and not self.env.context.get("_agora_pricelist_import")
        ):
            raise UserError(_(
                "Only Agora pricelists without an Odoo mapping can be deleted manually."
            ))
        price_lines = self.env["pos.agora.product.price"].sudo().search([
            ("pricelist_id", "in", self.ids),
        ])
        price_lines.mapped("odoo_pricelist_item_id").sudo().unlink()
        if price_lines:
            price_lines.with_context(_agora_product_price_import=True).write({
                "odoo_pricelist_item_id": False,
            })
        return super().unlink()

    @api.model
    def import_from_pos_config(self, pos_config, replace_existing=False):
        """Import the catalog, optionally replacing all local rows for this POS."""
        pos_config.ensure_one()
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Only point of sale managers can import Agora pricelists."
            ))
        pos_config.check_access_rights("read")
        pos_config.check_access_rule("read")
        if not pos_config.sudo().is_agora:
            raise UserError(_(
                "The selected point of sale is not configured for Agora."
            ))

        pos_config = pos_config.sudo()
        base_url = (pos_config.agora_api_url or "").strip()
        token = (pos_config.agora_api_token or "").strip()
        parsed_url = urlsplit(base_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise UserError(_(
                "Enter a valid HTTP or HTTPS URL in the POS settings."
            ))
        if not token:
            raise UserError(_(
                "Enter the Agora API token in the POS settings."
            ))

        endpoint = urljoin(base_url.rstrip("/") + "/", "/api/export-master/")
        try:
            response = requests.get(
                endpoint,
                params={"filter": "PriceLists"},
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=20,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_(
                "Timed out while querying Agora pricelists."
            )) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_(
                "Could not query the Agora API to import pricelists."
            )) from error

        if response.status_code != 200:
            if response.status_code in (401, 403):
                message = _(
                    "Agora rejected the API token (HTTP %(status)s).",
                    status=response.status_code,
                )
            else:
                message = _(
                    "The Agora server returned HTTP status %(status)s.",
                    status=response.status_code,
                )
            raise UserError(message)

        try:
            payload = response.json()
        except ValueError as error:
            raise UserError(_(
                "The Agora response does not contain a valid JSON document."
            )) from error

        rows = payload.get("PriceLists") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise UserError(_(
                "The Agora response does not contain the 'PriceLists' list."
            ))

        normalized_rows = []
        seen_ids = set()
        for row in rows:
            values = self._normalize_agora_pricelist(row)
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Agora returned pricelist ID %(id)s more than once.",
                    id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            normalized_rows.append(values)

        Pricelist = self.sudo().with_context(_agora_pricelist_import=True)
        existing = Pricelist.search([("pos_config_id", "=", pos_config.id)])
        existing_by_id = {pricelist.agora_id: pricelist for pricelist in existing}
        if replace_existing:
            existing.unlink()
            existing_by_id = {}

        imported_at = fields.Datetime.now()
        created_count = 0
        updated_count = 0
        for values in normalized_rows:
            values.update({
                "pos_config_id": pos_config.id,
                "last_imported_at": imported_at,
            })
            existing_pricelist = existing_by_id.get(values["agora_id"])
            if existing_pricelist:
                existing_pricelist.with_context(
                    _agora_pricelist_import=True
                ).sudo().write(values)
                updated_count += 1
            else:
                Pricelist.create(values)
                created_count += 1

        deleted_count = 0
        if not replace_existing:
            stale_pricelists = existing.filtered(
                lambda pricelist: pricelist.agora_id not in seen_ids
            )
            deleted_count = len(stale_pricelists)
            stale_pricelists.unlink()
        return {
            "created": created_count,
            "updated": updated_count,
            "deleted": deleted_count,
        }

    @api.model
    def _normalize_agora_pricelist(self, row):
        if not isinstance(row, dict):
            raise UserError(_("Agora returned a pricelist with an invalid format."))

        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_("The ID of a pricelist returned by Agora is invalid."))
        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "The name of pricelist ID %(id)s returned by Agora is invalid.",
                id=agora_id,
            ))
        vat_included = self._normalize_vat_included(row.get("VatIncluded"), agora_id)
        deletion_date = self._normalize_deletion_date(row.get("DeletionDate"), agora_id)
        return {
            "agora_id": agora_id,
            "name": name.strip(),
            "vat_included": vat_included,
            "deletion_date": deletion_date,
        }

    @api.model
    def _normalize_vat_included(self, value, agora_id):
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise UserError(_(
            "The VAT-included flag of pricelist %(id)s is invalid.", id=agora_id
        ))

    @api.model
    def _normalize_deletion_date(self, value, agora_id):
        try:
            return parse_agora_datetime(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "The archive date of pricelist %(id)s is invalid.", id=agora_id
            )) from error

    def action_create_odoo_pricelist(self):
        self.ensure_one()
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Only point of sale managers can create Odoo pricelists."
            ))
        if self.odoo_pricelist_id:
            pricelist = self.odoo_pricelist_id
        else:
            pricelist = self.env["product.pricelist"].create({
                "name": self.name,
                "company_id": self.company_id.id,
                "currency_id": self.company_currency_id.id,
            })
            self.write({"odoo_pricelist_id": pricelist.id})
        return {
            "type": "ir.actions.act_window",
            "name": _("Odoo Pricelist"),
            "res_model": "product.pricelist",
            "res_id": pricelist.id,
            "view_mode": "form",
            "target": "current",
        }
