import re

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

from ..utils import parse_agora_datetime


class PosAgoraProductAttribute(models.Model):
    _name = "pos.agora.product.attribute"
    _description = "Imported Agora Product Attribute Value"
    _order = "pos_config_id, attribute_type, priority, name, agora_id"
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "pos_config_id",
        "attribute_type",
        "agora_id",
        "name",
        "priority",
        "color_value",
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
    attribute_type = fields.Selection(
        [("size", "Size"), ("color", "Color")],
        string="Attribute Type",
        required=True,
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
    priority = fields.Integer(string="Priority in Agora", readonly=True)
    color_value = fields.Char(string="Color in Agora", readonly=True)
    deletion_date = fields.Datetime(string="Archive Date in Agora", readonly=True)
    is_deleted = fields.Boolean(
        string="Archived in Agora",
        compute="_compute_is_deleted",
        store=True,
    )
    attribute_value_id = fields.Many2one(
        "product.attribute.value",
        string="Odoo Attribute Value",
        readonly=True,
        ondelete="set null",
        index=True,
    )
    last_imported_at = fields.Datetime(string="Last Import", readonly=True, copy=False)

    _sql_constraints = [
        (
            "pos_agora_product_attribute_unique",
            "unique(pos_config_id, attribute_type, agora_id)",
            _("This Agora attribute already exists for this point of sale."),
        ),
        (
            "pos_agora_product_attribute_id_positive",
            "check(agora_id > 0)",
            _("An Agora attribute ID must be greater than zero."),
        ),
    ]

    @api.depends("deletion_date")
    def _compute_is_deleted(self):
        for value in self:
            value.is_deleted = bool(value.deletion_date)

    @api.model
    def _normalize_source_row(self, row, attribute_type):
        if not isinstance(row, dict):
            raise UserError(_("Agora returned an invalid product attribute."))
        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_("Agora returned a product attribute with an invalid ID."))
        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "Agora product attribute %(id)s has an invalid name.", id=agora_id,
            ))

        priority = row.get("Priority")
        if priority is None:
            priority = 0
        if isinstance(priority, bool) or not isinstance(priority, int):
            raise UserError(_(
                "Priority of Agora product attribute %(id)s is invalid.", id=agora_id,
            ))

        color_value = row.get("Value")
        if attribute_type == "color" and color_value not in (None, ""):
            if not isinstance(color_value, str) or not re.fullmatch(
                r"#[0-9A-Fa-f]{6}", color_value.strip()
            ):
                raise UserError(_(
                    "Color value of Agora color %(id)s is invalid.", id=agora_id,
                ))
            color_value = color_value.strip().upper()
        else:
            color_value = False

        try:
            deletion_date = parse_agora_datetime(row.get("DeletionDate"))
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "Archive date of Agora product attribute %(id)s is invalid.",
                id=agora_id,
            )) from error

        return {
            "agora_id": agora_id,
            "attribute_type": attribute_type,
            "name": name.strip(),
            "priority": priority,
            "color_value": color_value,
            "deletion_date": deletion_date,
        }

    @api.model
    def _attribute_for_type(self, pos_config, attribute_type):
        field_name = (
            "agora_size_attribute_id"
            if attribute_type == "size"
            else "agora_color_attribute_id"
        )
        attribute = pos_config[field_name]
        if not attribute:
            return self.env["product.attribute"]
        if attribute.create_variant != "always":
            raise UserError(_(
                "Odoo product attribute %(attribute)s must create variants instantly.",
                attribute=attribute.display_name,
            ))
        return attribute

    @api.model
    def import_catalog(self, pos_config, size_rows, color_rows, imported_at):
        """Upsert Agora size and color values and link them to Odoo values."""
        pos_config.ensure_one()
        normalized_rows = []
        for attribute_type, rows in (("size", size_rows), ("color", color_rows)):
            if not isinstance(rows, list):
                raise UserError(_("Agora returned an invalid product attribute list."))
            seen_ids = set()
            for row in rows:
                values = self._normalize_source_row(row, attribute_type)
                if values["agora_id"] in seen_ids:
                    raise UserError(_(
                        "Agora returned %(type)s ID %(id)s more than once.",
                        type=attribute_type, id=values["agora_id"],
                    ))
                seen_ids.add(values["agora_id"])
                normalized_rows.append(values)

        types_in_use = {values["attribute_type"] for values in normalized_rows}
        if (
            "size" in types_in_use
            and "color" in types_in_use
            and pos_config.agora_size_attribute_id
            and pos_config.agora_color_attribute_id
            and pos_config.agora_size_attribute_id == pos_config.agora_color_attribute_id
        ):
            raise ValidationError(_(
                "Select different Odoo attributes for Agora sizes and colors."
            ))

        AttributeValue = self.env["product.attribute.value"].sudo()
        ImportedValue = self.sudo().with_context(_agora_product_attribute_import=True)
        existing = ImportedValue.search([("pos_config_id", "=", pos_config.id)])
        existing_by_key = {
            (value.attribute_type, value.agora_id): value for value in existing
        }
        imported_records = ImportedValue.browse()

        for values in normalized_rows:
            attribute = self._attribute_for_type(pos_config, values["attribute_type"])
            odoo_value = self.env["product.attribute.value"]
            if attribute:
                odoo_value = AttributeValue.search([
                    ("attribute_id", "=", attribute.id),
                    ("name", "=", values["name"]),
                ], limit=1)
                value_values = {
                    "attribute_id": attribute.id,
                    "name": values["name"],
                    "sequence": values["priority"],
                }
                if values["attribute_type"] == "color" and values["color_value"]:
                    value_values["html_color"] = values["color_value"]
                if odoo_value:
                    odoo_value.write(value_values)
                else:
                    odoo_value = AttributeValue.create(value_values)

            imported_values = dict(values)
            imported_values.update({
                "pos_config_id": pos_config.id,
                "attribute_value_id": odoo_value.id or False,
                "last_imported_at": imported_at,
            })
            imported_value = existing_by_key.get((values["attribute_type"], values["agora_id"]))
            if imported_value:
                imported_value.write(imported_values)
            else:
                imported_value = ImportedValue.create(imported_values)
                existing_by_key[(values["attribute_type"], values["agora_id"])] = imported_value
            imported_records |= imported_value

        return imported_records

    @api.constrains("attribute_type", "attribute_value_id", "pos_config_id")
    def _check_odoo_attribute_value(self):
        for value in self.filtered("attribute_value_id"):
            expected_attribute = (
                value.pos_config_id.agora_size_attribute_id
                if value.attribute_type == "size"
                else value.pos_config_id.agora_color_attribute_id
            )
            if value.attribute_value_id.attribute_id != expected_attribute:
                raise ValidationError(_(
                    "The Odoo attribute value must belong to the configured attribute."
                ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_product_attribute_import")
        ):
            raise AccessError(_(
                "Imported Agora attribute values can only be changed by updating the import."
            ))
        return super().write(values)

    def unlink(self):
        if any(self.env["pos.agora.product"].sudo().search_count([
            ("size_ids", "in", value.id),
        ]) or self.env["pos.agora.product"].sudo().search_count([
            ("color_ids", "in", value.id),
        ]) for value in self):
            raise UserError(_(
                "An Agora attribute used by a product cannot be deleted."
            ))
        return super().unlink()
