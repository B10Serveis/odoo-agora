from urllib.parse import urljoin, urlsplit

import requests

from ..utils import parse_agora_datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosAgoraPricelist(models.Model):
    _name = "pos.agora.pricelist"
    _description = "Tarifa importada d'Àgora"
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
        string="Punt de venda Àgora",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        domain=[("is_agora", "=", True)],
    )
    company_id = fields.Many2one(
        related="pos_config_id.company_id",
        string="Empresa",
        store=True,
        readonly=True,
        index=True,
    )
    company_currency_id = fields.Many2one(
        related="pos_config_id.company_id.currency_id",
        string="Moneda de l'empresa",
        readonly=True,
    )
    agora_id = fields.Integer(
        string="ID d'Àgora",
        required=True,
        readonly=True,
        group_operator=False,
    )
    name = fields.Char(string="Nom de la tarifa d'Àgora", required=True, readonly=True)
    vat_included = fields.Boolean(
        string="Preus amb IVA inclòs a Àgora",
        readonly=True,
        help=(
            "Àgora indica si els preus d'aquesta tarifa inclouen l'IVA. "
            "Es conserva per interpretar els preus quan s'importin els articles."
        ),
    )
    deletion_date = fields.Datetime(string="Data de baixa a Àgora", readonly=True)
    is_deleted = fields.Boolean(
        string="De baixa a Àgora",
        compute="_compute_is_deleted",
        store=True,
    )
    last_imported_at = fields.Datetime(
        string="Última importació",
        readonly=True,
        copy=False,
    )
    odoo_pricelist_id = fields.Many2one(
        "product.pricelist",
        string="Tarifa d'Odoo",
        domain=(
            "[('currency_id', '=', company_currency_id), '|', "
            "('company_id', '=', False), ('company_id', '=', company_id)]"
        ),
        help="Tarifa d'Odoo associada a aquesta tarifa d'Àgora.",
    )
    mapping_status = fields.Selection(
        [("unmapped", "Pendent de mapar"), ("mapped", "Mapejada")],
        string="Estat del mapping",
        compute="_compute_mapping_status",
        store=True,
    )

    _sql_constraints = [
        (
            "pos_agora_pricelist_id_unique",
            "unique(pos_config_id, agora_id)",
            "Aquesta tarifa d'Àgora ja existeix per a aquest punt de venda.",
        ),
        (
            "pos_agora_pricelist_id_positive",
            "check(agora_id > 0)",
            "L'ID d'una tarifa d'Àgora ha de ser més gran que zero.",
        ),
        (
            "pos_agora_pricelist_mapping_unique",
            "unique(pos_config_id, odoo_pricelist_id)",
            "Una tarifa d'Odoo no es pot assignar a dues tarifes d'Àgora del mateix POS.",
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
                    "La tarifa d'Odoo ha de tenir la mateixa moneda que l'empresa del POS."
                ))
            if target.company_id and target.company_id != record.company_id:
                raise ValidationError(_(
                    "La tarifa d'Odoo ha de ser compartida o pertànyer a l'empresa del POS."
                ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_pricelist_import")
        ):
            raise AccessError(_(
                "Les dades importades d'Àgora només es poden modificar actualitzant la importació."
            ))
        return super().write(values)

    def unlink(self):
        """Remove generated product-price rules before dropping their source tariff."""
        if (
            any(pricelist.odoo_pricelist_id for pricelist in self)
            and not self.env.context.get("_agora_pricelist_import")
        ):
            raise UserError(_(
                "Només es poden eliminar manualment tarifes d'Àgora sense mapping amb Odoo."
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
                "Només els responsables del punt de venda poden importar tarifes d'Àgora."
            ))
        pos_config.check_access_rights("read")
        pos_config.check_access_rule("read")
        if not pos_config.sudo().is_agora:
            raise UserError(_(
                "El punt de venda seleccionat no està configurat com a Àgora."
            ))

        pos_config = pos_config.sudo()
        base_url = (pos_config.agora_api_url or "").strip()
        token = (pos_config.agora_api_token or "").strip()
        parsed_url = urlsplit(base_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise UserError(_(
                "Indica una URL vàlida amb el protocol HTTP o HTTPS a la configuració del POS."
            ))
        if not token:
            raise UserError(_(
                "Indica el token de l'API d'Àgora a la configuració del POS."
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
                "Temps d'espera esgotat en consultar les tarifes d'Àgora."
            )) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_(
                "No s'ha pogut consultar l'API d'Àgora per importar les tarifes."
            )) from error

        if response.status_code != 200:
            if response.status_code in (401, 403):
                message = _(
                    "Àgora ha rebutjat el token de l'API (HTTP %(status)s).",
                    status=response.status_code,
                )
            else:
                message = _(
                    "El servidor d'Àgora ha respost amb l'estat HTTP %(status)s.",
                    status=response.status_code,
                )
            raise UserError(message)

        try:
            payload = response.json()
        except ValueError as error:
            raise UserError(_(
                "La resposta d'Àgora no conté un document JSON vàlid."
            )) from error

        rows = payload.get("PriceLists") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise UserError(_(
                "La resposta d'Àgora no conté la llista de tarifes 'PriceLists'."
            ))

        normalized_rows = []
        seen_ids = set()
        for row in rows:
            values = self._normalize_agora_pricelist(row)
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Àgora ha retornat més d'una vegada la tarifa amb ID %(id)s.",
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
            raise UserError(_("Àgora ha retornat una tarifa amb un format incorrecte."))

        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_("L'ID d'una tarifa retornada per Àgora no és vàlid."))
        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "El nom de la tarifa amb ID %(id)s retornada per Àgora no és vàlid.",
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
            "L'indicador d'IVA inclòs de la tarifa %(id)s no és vàlid.", id=agora_id
        ))

    @api.model
    def _normalize_deletion_date(self, value, agora_id):
        try:
            return parse_agora_datetime(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "La data de baixa de la tarifa %(id)s no és vàlida.", id=agora_id
            )) from error

    def action_create_odoo_pricelist(self):
        self.ensure_one()
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Només els responsables del punt de venda poden crear tarifes d'Odoo."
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
            "name": _("Tarifa d'Odoo"),
            "res_model": "product.pricelist",
            "res_id": pricelist.id,
            "view_mode": "form",
            "target": "current",
        }
