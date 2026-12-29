import json
import math
from urllib.parse import urljoin, urlsplit

import requests

from ..utils import parse_agora_datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosAgoraCustomer(models.Model):
    _name = "pos.agora.customer"
    _description = "Imported Agora Customer"
    _order = "pos_config_id, fiscal_name, agora_id"
    _parent_name = "parent_customer_id"
    _rec_name = "fiscal_name"

    _AGORA_DATA_FIELDS = {
        "pos_config_id",
        "agora_id",
        "fiscal_name",
        "business_name",
        "cif",
        "country_code",
        "document_id_type",
        "street",
        "city",
        "region",
        "zip_code",
        "discount_rate",
        "apply_surcharge",
        "card_number",
        "require_identification_card",
        "agora_pricelist_id",
        "agora_type_id",
        "parent_agora_id",
        "parent_customer_id",
        "telephone",
        "email",
        "contact_person",
        "notes",
        "show_notes",
        "send_mailing",
        "account_code",
        "offers_json",
        "pos_groups_json",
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
    agora_id = fields.Integer(
        string="Agora ID",
        required=True,
        readonly=True,
        group_operator=False,
    )
    fiscal_name = fields.Char(string="Fiscal Name in Agora", required=True, readonly=True)
    business_name = fields.Char(string="Business Name in Agora", readonly=True)
    cif = fields.Char(string="CIF / DNI / NIE in Agora", readonly=True)
    country_code = fields.Char(string="Country Code in Agora", size=2, readonly=True)
    document_id_type = fields.Char(string="Document ID Type in Agora", readonly=True)
    street = fields.Char(string="Street in Agora", readonly=True)
    city = fields.Char(string="City in Agora", readonly=True)
    region = fields.Char(string="Region in Agora", readonly=True)
    zip_code = fields.Char(string="ZIP Code in Agora", readonly=True)
    discount_rate = fields.Float(string="Discount Rate in Agora", readonly=True)
    apply_surcharge = fields.Boolean(string="Applies Surcharge in Agora", readonly=True)
    card_number = fields.Char(string="Card Number in Agora", readonly=True)
    require_identification_card = fields.Boolean(
        string="Requires Identification Card in Agora", readonly=True,
    )
    agora_pricelist_id = fields.Integer(
        string="Agora Pricelist ID", readonly=True, group_operator=False,
    )
    agora_type_id = fields.Integer(
        string="Agora Customer Type ID", readonly=True, group_operator=False,
    )
    parent_agora_id = fields.Integer(
        string="Parent Customer ID in Agora", readonly=True, group_operator=False,
    )
    parent_customer_id = fields.Many2one(
        "pos.agora.customer",
        string="Parent Customer in Agora",
        readonly=True,
        ondelete="set null",
        domain="[('pos_config_id', '=', pos_config_id)]",
    )
    telephone = fields.Char(string="Telephone in Agora", readonly=True)
    email = fields.Char(string="Email in Agora", readonly=True)
    contact_person = fields.Char(string="Contact Person in Agora", readonly=True)
    notes = fields.Text(string="Notes in Agora", readonly=True)
    show_notes = fields.Boolean(string="Shows Notes in Agora", readonly=True)
    send_mailing = fields.Boolean(string="Receives Mailing in Agora", readonly=True)
    account_code = fields.Char(string="Account Code in Agora", readonly=True)
    offers_json = fields.Text(string="Offers in Agora", readonly=True)
    pos_groups_json = fields.Text(string="POS Groups in Agora", readonly=True)
    deletion_date = fields.Datetime(string="Archive Date in Agora", readonly=True)
    is_deleted = fields.Boolean(
        string="Archived in Agora", compute="_compute_is_deleted", store=True,
    )
    last_imported_at = fields.Datetime(
        string="Last Import", readonly=True, copy=False,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Odoo Contact",
        ondelete="set null",
        index=True,
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        help="The Odoo contact linked to this customer in this Agora point of sale.",
    )
    mapping_status = fields.Selection(
        [
            ("unmapped", _("Pending Mapping")),
            ("mapped", _("Mapped")),
            ("deleted", _("Archived in Agora")),
        ],
        string="Mapping Status",
        compute="_compute_mapping_status",
        store=True,
    )

    _sql_constraints = [
        (
            "pos_agora_customer_id_unique",
            "unique(pos_config_id, agora_id)",
            _("This Agora customer already exists for this point of sale."),
        ),
        (
            "pos_agora_customer_id_positive",
            "check(agora_id > 0)",
            _("An Agora customer ID must be greater than zero."),
        ),
        (
            "pos_agora_customer_partner_unique_per_pos",
            "unique(pos_config_id, partner_id)",
            _("An Odoo contact can only be mapped once per Agora point of sale."),
        ),
    ]

    @api.depends("deletion_date")
    def _compute_is_deleted(self):
        for customer in self:
            customer.is_deleted = bool(customer.deletion_date)

    @api.depends("partner_id", "is_deleted")
    def _compute_mapping_status(self):
        for customer in self:
            if customer.is_deleted:
                customer.mapping_status = "deleted"
            else:
                customer.mapping_status = "mapped" if customer.partner_id else "unmapped"

    @api.constrains("parent_customer_id", "pos_config_id")
    def _check_parent_customer(self):
        for customer in self:
            if (
                customer.parent_customer_id
                and customer.parent_customer_id.pos_config_id != customer.pos_config_id
            ):
                raise ValidationError(_(
                    "The parent customer must belong to the same Agora point of sale."
                ))
        if not self._check_recursion():
            raise ValidationError(_("Agora customers cannot form a circular hierarchy."))

    @api.constrains("partner_id", "company_id")
    def _check_partner_company(self):
        for customer in self:
            if (
                customer.partner_id.company_id
                and customer.partner_id.company_id != customer.company_id
            ):
                raise ValidationError(_(
                    "The Odoo contact must be shared or belong to the POS company."
                ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_customer_import")
        ):
            raise AccessError(_(
                "Imported Agora data can only be changed by updating the import."
            ))
        return super().write(values)

    def unlink(self):
        if not self.env.context.get("_agora_customer_import"):
            if any(customer.partner_id for customer in self):
                raise UserError(_(
                    "Only Agora customers without an Odoo contact mapping can be deleted manually."
                ))
            if any(not customer.is_deleted for customer in self):
                raise UserError(_(
                    "Only customers archived in Agora can be deleted manually."
                ))
        return super().unlink()

    @api.model
    def import_from_pos_config(self, pos_config):
        """Fetch and update customer snapshots for one Agora POS."""
        pos_config.ensure_one()
        self._check_manager_access()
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
                params={"filter": "Customers"},
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=20,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_(
                "Timed out while querying Agora customers."
            )) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_(
                "Could not query the Agora API to import customers."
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

        rows = payload.get("Customers") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise UserError(_(
                "The Agora response does not contain the 'Customers' list."
            ))

        normalized_rows = []
        seen_ids = set()
        for row in rows:
            values = self._normalize_agora_customer(row)
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Agora returned customer ID %(id)s more than once.",
                    id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            normalized_rows.append(values)

        Customer = self.sudo().with_context(_agora_customer_import=True)
        existing = Customer.search([("pos_config_id", "=", pos_config.id)])
        existing_by_id = {customer.agora_id: customer for customer in existing}
        imported_at = fields.Datetime.now()
        created_count = 0
        updated_count = 0
        imported_by_id = {}

        # Import each snapshot first, then resolve parent IDs so the order of
        # records returned by Agora does not matter.
        for values in normalized_rows:
            customer_values = dict(values)
            parent_id = customer_values.pop("parent_agora_id")
            customer_values.update({
                "pos_config_id": pos_config.id,
                "last_imported_at": imported_at,
                "parent_agora_id": parent_id,
                "parent_customer_id": False,
            })
            customer = existing_by_id.get(values["agora_id"])
            if customer:
                customer.with_context(_agora_customer_import=True).write(customer_values)
                updated_count += 1
            else:
                customer = Customer.create(customer_values)
                created_count += 1
            imported_by_id[customer.agora_id] = customer

        for values in normalized_rows:
            parent_id = values.get("parent_agora_id")
            customer = imported_by_id[values["agora_id"]]
            parent = imported_by_id.get(parent_id) or existing_by_id.get(parent_id)
            customer.with_context(_agora_customer_import=True).write({
                "parent_customer_id": parent.id if parent else False,
            })

        return {"created": created_count, "updated": updated_count}

    @api.model
    def _normalize_agora_customer(self, row):
        if not isinstance(row, dict):
            raise UserError(_("Agora returned a customer with an invalid format."))

        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_("The ID of a customer returned by Agora is invalid."))
        fiscal_name = row.get("FiscalName")
        if not isinstance(fiscal_name, str) or not fiscal_name.strip():
            raise UserError(_(
                "The fiscal name of Agora customer %(id)s is invalid.", id=agora_id,
            ))

        country_code = self._optional_text(row.get("CountryCode"), "CountryCode", agora_id)
        country_code = (country_code or "ES").upper()
        if len(country_code) != 2:
            raise UserError(_(
                "The country code of Agora customer %(id)s is invalid.", id=agora_id,
            ))

        document_id_type = self._optional_text(
            row.get("DocumentIdType"), "DocumentIdType", agora_id,
        )
        if document_id_type:
            document_id_type = document_id_type.upper()

        parent_agora_id = self._optional_id(
            row.get("ParentCustomerId"), "ParentCustomerId", agora_id,
        )
        if parent_agora_id == agora_id:
            raise UserError(_(
                "Agora customer %(id)s cannot be its own parent.", id=agora_id,
            ))

        return {
            "agora_id": agora_id,
            "fiscal_name": fiscal_name.strip(),
            "business_name": self._optional_text(
                row.get("BusinessName"), "BusinessName", agora_id,
            ),
            "cif": self._optional_text(row.get("Cif"), "Cif", agora_id),
            "country_code": country_code,
            "document_id_type": document_id_type,
            "street": self._optional_text(row.get("Street"), "Street", agora_id),
            "city": self._optional_text(row.get("City"), "City", agora_id),
            "region": self._optional_text(row.get("Region"), "Region", agora_id),
            "zip_code": self._optional_text(row.get("ZipCode"), "ZipCode", agora_id),
            "discount_rate": self._normalize_discount_rate(
                row.get("DiscountRate"), agora_id,
            ),
            "apply_surcharge": self._normalize_boolean(
                row.get("ApplySurcharge"), "ApplySurcharge", agora_id,
            ),
            "card_number": self._optional_text(
                row.get("CardNumber"), "CardNumber", agora_id,
            ),
            "require_identification_card": self._normalize_boolean(
                row.get("RequireIdentificationCard"),
                "RequireIdentificationCard",
                agora_id,
            ),
            "agora_pricelist_id": self._optional_id(
                row.get("PriceListId"), "PriceListId", agora_id,
            ),
            "agora_type_id": self._optional_id(row.get("TypeId"), "TypeId", agora_id),
            "parent_agora_id": parent_agora_id,
            "telephone": self._optional_text(row.get("Telephone"), "Telephone", agora_id),
            "email": self._optional_text(row.get("Email"), "Email", agora_id),
            "contact_person": self._optional_text(
                row.get("ContactPerson"), "ContactPerson", agora_id,
            ),
            "notes": self._optional_text(row.get("Notes"), "Notes", agora_id),
            "show_notes": self._normalize_boolean(
                row.get("ShowNotes"), "ShowNotes", agora_id,
            ),
            "send_mailing": self._normalize_boolean(
                row.get("SendMailing"), "SendMailing", agora_id,
            ),
            "account_code": self._optional_text(
                row.get("AccountCode"), "AccountCode", agora_id,
            ),
            "offers_json": self._normalize_json_collection(
                row.get("Offers"), "Offers", agora_id,
            ),
            "pos_groups_json": self._normalize_json_collection(
                row.get("PosGroups"), "PosGroups", agora_id,
            ),
            "deletion_date": self._normalize_deletion_date(
                row.get("DeletionDate"), agora_id,
            ),
        }

    @api.model
    def _optional_text(self, value, field_name, agora_id):
        if value in (None, ""):
            return False
        if isinstance(value, (dict, list, tuple)):
            raise UserError(_(
                "The %(field)s value of Agora customer %(id)s is invalid.",
                field=field_name, id=agora_id,
            ))
        return str(value).strip() or False

    @api.model
    def _optional_id(self, value, field_name, agora_id):
        if value in (None, "", 0, "0"):
            return False
        if isinstance(value, bool):
            raise UserError(_(
                "The %(field)s value of Agora customer %(id)s is invalid.",
                field=field_name, id=agora_id,
            ))
        if isinstance(value, float) and not value.is_integer():
            raise UserError(_(
                "The %(field)s value of Agora customer %(id)s is invalid.",
                field=field_name, id=agora_id,
            ))
        try:
            result = int(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "The %(field)s value of Agora customer %(id)s is invalid.",
                field=field_name, id=agora_id,
            )) from error
        if result <= 0:
            raise UserError(_(
                "The %(field)s value of Agora customer %(id)s is invalid.",
                field=field_name, id=agora_id,
            ))
        return result

    @api.model
    def _normalize_discount_rate(self, value, agora_id):
        if value in (None, ""):
            return 0.0
        if isinstance(value, bool):
            raise UserError(_(
                "The discount rate of Agora customer %(id)s is invalid.", id=agora_id,
            ))
        try:
            rate = float(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "The discount rate of Agora customer %(id)s is invalid.", id=agora_id,
            )) from error
        if not math.isfinite(rate) or rate < 0 or rate > 1:
            raise UserError(_(
                "The discount rate of Agora customer %(id)s is invalid.", id=agora_id,
            ))
        return rate

    @api.model
    def _normalize_boolean(self, value, field_name, agora_id):
        if value is None:
            return False
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise UserError(_(
            "The %(field)s flag of Agora customer %(id)s is invalid.",
            field=field_name, id=agora_id,
        ))

    @api.model
    def _normalize_json_collection(self, value, field_name, agora_id):
        if value in (None, ""):
            return False
        if not isinstance(value, (dict, list)):
            raise UserError(_(
                "The %(field)s data of Agora customer %(id)s is invalid.",
                field=field_name, id=agora_id,
            ))
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    @api.model
    def _normalize_deletion_date(self, value, agora_id):
        try:
            return parse_agora_datetime(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "The archive date of Agora customer %(id)s is invalid.", id=agora_id,
            )) from error

    def _check_manager_access(self):
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Only point of sale managers can manage Agora customers."
            ))

    def action_create_odoo_partner(self):
        self.ensure_one()
        self._check_manager_access()
        if self.partner_id:
            partner = self.partner_id
            return {
                "type": "ir.actions.act_window",
                "name": partner.display_name,
                "res_model": "res.partner",
                "res_id": partner.id,
                "view_mode": "form",
                "target": "current",
            }
        if self.is_deleted:
            raise UserError(_(
                "An archived Agora customer cannot be used to create an Odoo contact."
            ))

        parent_partner = self.env["res.partner"]
        if self.parent_agora_id:
            parent_mapping = self.parent_customer_id
            if not parent_mapping:
                parent_mapping = self.search([
                    ("pos_config_id", "=", self.pos_config_id.id),
                    ("agora_id", "=", self.parent_agora_id),
                ], limit=1)
            if not parent_mapping:
                raise UserError(_(
                    "Agora parent customer %(id)s has not been imported.",
                    id=self.parent_agora_id,
                ))
            if not parent_mapping.partner_id:
                parent_mapping.action_create_odoo_partner()
            parent_partner = parent_mapping.partner_id
            if not parent_partner.active:
                raise UserError(_(
                    "The Odoo contact mapped to the parent Agora customer is archived."
                ))

        country = self.env["res.country"].search([
            ("code", "=", self.country_code or "ES"),
        ], limit=1)
        state = self.env["res.country.state"].search([
            ("name", "ilike", self.region),
            ("country_id", "=", country.id),
        ], limit=1) if self.region and country else self.env["res.country.state"]
        is_company = bool(self.business_name and not parent_partner)
        values = {
            "name": self.fiscal_name,
            "is_company": is_company,
            "parent_id": parent_partner.id or False,
            "type": "contact",
            "street": self.street or False,
            "city": self.city or False,
            "state_id": state.id or False,
            "zip": self.zip_code or False,
            "country_id": country.id or False,
            "vat": self.cif or False,
            "phone": self.telephone or False,
            "email": self.email or False,
            "ref": self.account_code or False,
            "comment": self.notes or False,
        }
        partner = self.env["res.partner"].create(values)
        self.write({"partner_id": partner.id})
        return {
            "type": "ir.actions.act_window",
            "name": partner.display_name,
            "res_model": "res.partner",
            "res_id": partner.id,
            "view_mode": "form",
            "target": "current",
        }

    def _get_customers_for_bulk_action(self):
        self._check_manager_access()
        configs = self.mapped("pos_config_id")
        if len(configs) > 1:
            raise UserError(_(
                "Bulk customer actions can only run for one Agora point of sale."
            ))
        config = configs[:1]
        if not config:
            config_id = self.env.context.get("default_pos_config_id")
            config = self.env["pos.config"].browse(config_id).exists() if config_id else config
        if not config or not config.is_agora:
            raise UserError(_(
                "Open the customer mapping for an Agora point of sale first."
            ))
        return self.search([("pos_config_id", "=", config.id)])

    def action_create_missing_odoo_partners(self):
        records = self._get_customers_for_bulk_action()
        candidates = records.filtered(
            lambda customer: not customer.partner_id and not customer.is_deleted
        )
        created = 0
        failed = 0
        issues = []
        mapped_record_ids = set(records.filtered("partner_id").ids)
        for customer in candidates:
            if customer.partner_id:
                continue
            try:
                with self.env.cr.savepoint():
                    customer.action_create_odoo_partner()
                newly_mapped_ids = set(records.filtered("partner_id").ids) - mapped_record_ids
                created += len(newly_mapped_ids)
                mapped_record_ids.update(newly_mapped_ids)
            except Exception as error:
                failed += 1
                issues.append("%s: %s" % (customer.display_name, error))

        skipped = len(records) - len(candidates)
        if skipped:
            issues.insert(0, _(
                "Skipped %(count)s mapped or archived customers.", count=skipped,
            ))
        shown_issues = issues[:10]
        message = _(
            "Created %(created)s Odoo contacts; %(failed)s failed.",
            created=created,
            failed=failed,
        )
        if shown_issues:
            message += "\n" + "\n".join(shown_issues)
        if len(issues) > len(shown_issues):
            message += "\n" + _(
                "And %(count)s more issues; review the mapping list for details.",
                count=len(issues) - len(shown_issues),
            )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Bulk Contact Creation Complete"),
                "message": message,
                "type": "warning" if issues else "success",
                "sticky": bool(issues),
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }
