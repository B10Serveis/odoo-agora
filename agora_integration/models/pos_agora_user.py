from urllib.parse import urljoin, urlsplit

import requests

from ..utils import parse_agora_datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosAgoraUser(models.Model):
    _name = "pos.agora.user"
    _description = "Imported Agora User"
    _order = "pos_config_id, full_name, name, agora_id"
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "pos_config_id",
        "agora_id",
        "name",
        "full_name",
        "button_text",
        "profile",
        "is_trainee",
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
    name = fields.Char(string="Name in Agora", required=True, readonly=True)
    full_name = fields.Char(string="Full Name in Agora", readonly=True)
    button_text = fields.Char(string="Button Text in Agora", readonly=True)
    profile = fields.Char(string="Profile in Agora", readonly=True)
    is_trainee = fields.Boolean(string="Trainee in Agora", readonly=True)
    deletion_date = fields.Datetime(string="Archive Date in Agora", readonly=True)
    is_deleted = fields.Boolean(
        string="Archived in Agora", compute="_compute_is_deleted", store=True,
    )
    last_imported_at = fields.Datetime(
        string="Last Import", readonly=True, copy=False,
    )
    employee_id = fields.Many2one(
        "hr.employee",
        string="Odoo Employee",
        check_company=True,
        ondelete="set null",
        index=True,
        domain="[('company_id', '=', company_id)]",
        help="The Odoo employee linked to this Agora user for this point of sale.",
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
            "pos_agora_user_id_unique",
            "unique(pos_config_id, agora_id)",
            _("This Agora user already exists for this point of sale."),
        ),
        (
            "pos_agora_user_id_positive",
            "check(agora_id > 0)",
            _("An Agora user ID must be greater than zero."),
        ),
    ]

    @api.depends("deletion_date")
    def _compute_is_deleted(self):
        for agora_user in self:
            agora_user.is_deleted = bool(agora_user.deletion_date)

    @api.depends("employee_id", "is_deleted")
    def _compute_mapping_status(self):
        for agora_user in self:
            if agora_user.is_deleted:
                agora_user.mapping_status = "deleted"
            else:
                agora_user.mapping_status = "mapped" if agora_user.employee_id else "unmapped"

    @api.constrains("employee_id", "company_id")
    def _check_employee_company(self):
        for agora_user in self:
            if (
                agora_user.employee_id
                and agora_user.employee_id.company_id != agora_user.company_id
            ):
                raise ValidationError(_(
                    "The Odoo employee must belong to the POS company."
                ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_user_import")
        ):
            raise AccessError(_(
                "Imported Agora data can only be changed by updating the import."
            ))
        return super().write(values)

    def unlink(self):
        if not self.env.context.get("_agora_user_import"):
            if any(agora_user.employee_id for agora_user in self):
                raise UserError(_(
                    "Only Agora users without an Odoo employee mapping can be deleted manually."
                ))
            if any(not agora_user.is_deleted for agora_user in self):
                raise UserError(_(
                    "Only users archived in Agora can be deleted manually."
                ))
        return super().unlink()

    @api.model
    def import_from_pos_config(self, pos_config):
        """Fetch and update Agora user identity data for one POS."""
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
                params={"filter": "Users"},
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=20,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_("Timed out while querying Agora users.")) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_(
                "Could not query the Agora API to import users."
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

        rows = payload.get("Users") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise UserError(_(
                "The Agora response does not contain the 'Users' list."
            ))

        normalized_rows = []
        seen_ids = set()
        for row in rows:
            values = self._normalize_agora_user(row)
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Agora returned user ID %(id)s more than once.",
                    id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            normalized_rows.append(values)

        User = self.sudo().with_context(_agora_user_import=True)
        existing = User.search([("pos_config_id", "=", pos_config.id)])
        existing_by_id = {agora_user.agora_id: agora_user for agora_user in existing}
        imported_at = fields.Datetime.now()
        created_count = 0
        updated_count = 0
        for values in normalized_rows:
            user_values = dict(values)
            user_values.update({
                "pos_config_id": pos_config.id,
                "last_imported_at": imported_at,
            })
            agora_user = existing_by_id.get(values["agora_id"])
            if agora_user:
                agora_user.with_context(_agora_user_import=True).write(user_values)
                updated_count += 1
            else:
                User.create(user_values)
                created_count += 1

        return {"created": created_count, "updated": updated_count}

    @api.model
    def _normalize_agora_user(self, row):
        if not isinstance(row, dict):
            raise UserError(_("Agora returned a user with an invalid format."))

        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_("The ID of a user returned by Agora is invalid."))
        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "The name of Agora user %(id)s is invalid.", id=agora_id,
            ))

        return {
            "agora_id": agora_id,
            "name": name.strip(),
            "full_name": self._optional_text(row.get("FullName"), "FullName", agora_id),
            "button_text": self._optional_text(row.get("ButtonText"), "ButtonText", agora_id),
            "profile": self._optional_text(row.get("Profile"), "Profile", agora_id),
            "is_trainee": self._normalize_boolean(row.get("IsTrainee"), agora_id),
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
                "The %(field)s value of Agora user %(id)s is invalid.",
                field=field_name, id=agora_id,
            ))
        return str(value).strip() or False

    @api.model
    def _normalize_boolean(self, value, agora_id):
        if value is None:
            return False
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise UserError(_(
            "The trainee flag of Agora user %(id)s is invalid.", id=agora_id,
        ))

    @api.model
    def _normalize_deletion_date(self, value, agora_id):
        try:
            return parse_agora_datetime(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "The archive date of Agora user %(id)s is invalid.", id=agora_id,
            )) from error

    def _check_manager_access(self):
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Only point of sale managers can manage Agora users."
            ))
