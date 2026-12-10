from urllib.parse import urljoin, urlsplit

import requests

from ..utils import parse_agora_datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosAgoraFamily(models.Model):
    _name = "pos.agora.family"
    _description = "Família importada d'Àgora"
    _order = "pos_config_id, agora_order_is_set desc, agora_order, agora_id"
    _parent_name = "parent_family_id"
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "pos_config_id",
        "agora_id",
        "name",
        "button_text",
        "color",
        "agora_order",
        "agora_order_is_set",
        "show_in_pos",
        "deletion_date",
        "parent_agora_id",
        "parent_family_id",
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
    agora_id = fields.Integer(
        string="ID d'Àgora",
        required=True,
        readonly=True,
        group_operator=False,
    )
    name = fields.Char(string="Nom de la família", required=True, readonly=True)
    button_text = fields.Char(string="Text del botó a Àgora", readonly=True)
    color = fields.Char(string="Color a Àgora", readonly=True)
    agora_order = fields.Integer(
        string="Ordre a Àgora",
        readonly=True,
        group_operator=False,
    )
    agora_order_is_set = fields.Boolean(readonly=True)
    show_in_pos = fields.Boolean(string="Visible al TPV d'Àgora", readonly=True)
    deletion_date = fields.Datetime(string="Data de baixa a Àgora", readonly=True)
    parent_agora_id = fields.Integer(
        string="ID de la família pare a Àgora",
        readonly=True,
        group_operator=False,
    )
    parent_family_id = fields.Many2one(
        "pos.agora.family",
        string="Família pare d'Àgora",
        readonly=True,
        ondelete="cascade",
        domain="[('pos_config_id', '=', pos_config_id)]",
    )
    last_imported_at = fields.Datetime(
        string="Última importació",
        readonly=True,
        copy=False,
    )
    pos_category_id = fields.Many2one(
        "pos.category",
        string="Categoria de TPV d'Odoo",
        help="Categoria d'Odoo associada a aquesta família d'Àgora.",
    )
    is_deleted = fields.Boolean(
        string="De baixa a Àgora",
        compute="_compute_is_deleted",
        store=True,
    )
    mapping_status = fields.Selection(
        [("unmapped", "Pendent de mapar"), ("mapped", "Mapejada")],
        string="Estat del mapping",
        compute="_compute_mapping_status",
        store=True,
    )

    _sql_constraints = [
        (
            "pos_agora_family_id_unique",
            "unique(pos_config_id, agora_id)",
            "Aquesta família d'Àgora ja existeix per a aquest punt de venda.",
        ),
        (
            "pos_agora_family_id_positive",
            "check(agora_id > 0)",
            "L'ID d'una família d'Àgora ha de ser més gran que zero.",
        ),
    ]

    @api.depends("deletion_date")
    def _compute_is_deleted(self):
        for family in self:
            family.is_deleted = bool(family.deletion_date)

    @api.depends("pos_category_id")
    def _compute_mapping_status(self):
        for family in self:
            family.mapping_status = "mapped" if family.pos_category_id else "unmapped"

    @api.constrains("parent_family_id", "pos_config_id")
    def _check_parent_family(self):
        for family in self:
            if (
                family.parent_family_id
                and family.parent_family_id.pos_config_id != family.pos_config_id
            ):
                raise ValidationError(_(
                    "La família pare ha de pertànyer al mateix punt de venda d'Àgora."
                ))
        if not self._check_recursion():
            raise ValidationError(_("Les famílies d'Àgora no poden formar una jerarquia circular."))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_family_import")
        ):
            raise AccessError(_(
                "Les dades importades d'Àgora només es poden modificar actualitzant la importació."
            ))
        return super().write(values)

    def unlink(self):
        if not self.env.context.get("_agora_family_import"):
            if any(family.pos_category_id for family in self):
                raise UserError(_(
                    "Només es poden eliminar manualment famílies d'Àgora sense mapping amb Odoo."
                ))
            if any(family.show_in_pos and not family.is_deleted for family in self):
                raise UserError(_(
                    "Només es poden eliminar manualment famílies inactives a Àgora "
                    "(donades de baixa o no visibles al TPV)."
                ))

        children = self.search([("parent_family_id", "in", self.ids)])
        remaining_children = children - self
        if remaining_children:
            raise UserError(_(
                "No es pot eliminar una família que encara té subfamílies importades. "
                "Elimina primer les subfamílies que també estiguin donades de baixa i sense mapping."
            ))
        return super().unlink()

    @api.model
    def import_from_pos_config(self, pos_config, replace_existing=False):
        """Import the family catalog, optionally replacing its local mappings."""
        pos_config.ensure_one()
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Només els responsables del punt de venda poden importar famílies d'Àgora."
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
                params={"filter": "Families"},
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=20,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_(
                "Temps d'espera esgotat en consultar les famílies d'Àgora."
            )) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_(
                "No s'ha pogut consultar l'API d'Àgora per importar les famílies."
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

        family_rows = payload.get("Families") if isinstance(payload, dict) else None
        if not isinstance(family_rows, list):
            raise UserError(_(
                "La resposta d'Àgora no conté la llista de famílies 'Families'."
            ))

        normalized_rows = []
        seen_ids = set()
        for row in family_rows:
            values = self._normalize_agora_family(row)
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Àgora ha retornat més d'una vegada la família amb ID %(id)s.",
                    id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            normalized_rows.append(values)

        parents_by_id = {
            values["agora_id"]: values["parent_agora_id"] or None
            for values in normalized_rows
        }
        self._validate_family_hierarchy(parents_by_id)

        Family = self.sudo().with_context(_agora_family_import=True)
        existing = Family.search([("pos_config_id", "=", pos_config.id)])
        existing_by_id = {family.agora_id: family for family in existing}
        if replace_existing:
            existing.unlink()
            existing_by_id = {}

        family_by_id = dict(existing_by_id)
        imported_at = fields.Datetime.now()
        created_count = 0
        updated_count = 0
        for values in normalized_rows:
            family_values = dict(values)
            family_values.update({
                "pos_config_id": pos_config.id,
                "last_imported_at": imported_at,
                "parent_family_id": False,
            })
            family = family_by_id.get(values["agora_id"])
            if family:
                family.with_context(_agora_family_import=True).sudo().write(family_values)
                updated_count += 1
            else:
                family = Family.create(family_values)
                family_by_id[family.agora_id] = family
                created_count += 1

        for values in normalized_rows:
            family = family_by_id[values["agora_id"]]
            parent_id = values["parent_agora_id"]
            parent = family_by_id.get(parent_id) if parent_id else False
            if parent_id and not parent:
                raise UserError(_(
                    "No s'ha trobat la família pare %(id)s de la família %(family)s.",
                    id=parent_id,
                    family=family.name,
                ))
            if family.parent_family_id != parent:
                family.with_context(_agora_family_import=True).sudo().write({
                    "parent_family_id": parent.id if parent else False,
                })

        deleted_count = 0
        if not replace_existing:
            stale_families = existing.filtered(
                lambda family: family.agora_id not in seen_ids
            )
            deleted_count = len(stale_families)
            stale_families.unlink()
        return {
            "created": created_count,
            "updated": updated_count,
            "deleted": deleted_count,
        }

    @api.model
    def _normalize_agora_family(self, row):
        if not isinstance(row, dict):
            raise UserError(_("Àgora ha retornat una família amb un format incorrecte."))

        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_("L'ID d'una família retornada per Àgora no és vàlid."))
        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "El nom de la família amb ID %(id)s retornada per Àgora no és vàlid.",
                id=agora_id,
            ))

        button_text = row.get("ButtonText")
        color = row.get("Color")
        if button_text is not None and not isinstance(button_text, str):
            raise UserError(_(
                "El text del botó de la família %(id)s no és vàlid.", id=agora_id
            ))
        if color is not None and not isinstance(color, str):
            raise UserError(_(
                "El color de la família %(id)s no és vàlid.", id=agora_id
            ))

        parent_id = self._normalize_optional_id(row.get("ParentFamilyId"), agora_id)
        if parent_id == agora_id:
            raise UserError(_(
                "La família %(id)s no pot ser pare de si mateixa.", id=agora_id
            ))
        order_value = row.get("Order")
        if order_value is None:
            order_is_set = False
            order_value = 0
        elif isinstance(order_value, bool) or not isinstance(order_value, int):
            raise UserError(_(
                "L'ordre de la família %(id)s retornada per Àgora no és vàlid.",
                id=agora_id,
            ))
        else:
            order_is_set = True

        deletion_date = self._normalize_deletion_date(row.get("DeletionDate"), agora_id)
        return {
            "agora_id": agora_id,
            "name": name.strip(),
            "button_text": (button_text or "").strip(),
            "color": (color or "").strip(),
            "agora_order": order_value,
            "agora_order_is_set": order_is_set,
            "show_in_pos": self._normalize_show_in_pos(row.get("ShowInPos"), agora_id),
            "deletion_date": deletion_date,
            "parent_agora_id": parent_id,
        }

    @api.model
    def _normalize_optional_id(self, value, agora_id):
        if value in (None, ""):
            return False
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise UserError(_(
                "La família pare de la família %(id)s no és vàlida.", id=agora_id
            ))
        return value

    @api.model
    def _normalize_show_in_pos(self, value, agora_id):
        if value is None:
            return True
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise UserError(_(
            "La visibilitat al TPV de la família %(id)s no és vàlida.", id=agora_id
        ))

    @api.model
    def _normalize_deletion_date(self, value, agora_id):
        try:
            return parse_agora_datetime(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "La data de baixa de la família %(id)s no és vàlida.", id=agora_id
            )) from error

    @api.model
    def _validate_family_hierarchy(self, parents_by_id):
        for family_id, parent_id in parents_by_id.items():
            if parent_id and parent_id not in parents_by_id:
                raise UserError(_(
                    "No s'ha trobat la família pare %(id)s de la família %(family)s.",
                    id=parent_id,
                    family=family_id,
                ))
            ancestors = set()
            current_id = family_id
            while current_id:
                if current_id in ancestors:
                    raise UserError(_(
                        "La jerarquia de famílies d'Àgora conté un cicle a l'ID %(id)s.",
                        id=current_id,
                    ))
                ancestors.add(current_id)
                current_id = parents_by_id.get(current_id)

    def _ensure_pos_category(self):
        self.ensure_one()
        if self.pos_category_id:
            return self.pos_category_id
        parent_category = self.parent_family_id._ensure_pos_category() if self.parent_family_id else False
        category_values = {
            "name": self.button_text or self.name,
            "sequence": self.agora_order if self.agora_order_is_set else 9999,
        }
        if parent_category:
            category_values["parent_id"] = parent_category.id
        category = self.env["pos.category"].create(category_values)
        self.write({"pos_category_id": category.id})
        return category

    def action_create_pos_category(self):
        self.ensure_one()
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Només els responsables del punt de venda poden crear categories d'Odoo."
            ))
        category = self._ensure_pos_category()
        return {
            "type": "ir.actions.act_window",
            "name": _("Categoria de TPV d'Odoo"),
            "res_model": "pos.category",
            "res_id": category.id,
            "view_mode": "form",
            "target": "current",
        }
