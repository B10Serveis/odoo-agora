import hashlib
import json
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosAgoraConnection(models.Model):
    _name = "pos.agora.connection"
    _description = "Agora API Connection"
    _order = "company_id, name, id"
    _rec_name = "name"

    name = fields.Char(required=True, default=lambda self: _("Agora Connection"))
    api_url = fields.Char(string="Agora API URL", required=True, groups="base.group_system")
    api_token = fields.Char(string="Agora API Token", required=True, groups="base.group_system")
    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="restrict")
    normalized_url = fields.Char(
        compute="_compute_normalized_url", store=True, index=True, copy=False,
        groups="base.group_system",
    )
    credential_key = fields.Char(
        compute="_compute_credential_key", store=True, index=True, copy=False,
        groups="base.group_system",
    )
    pos_config_ids = fields.One2many("pos.config", "agora_connection_id", string="Odoo POS")
    terminal_ids = fields.One2many("pos.agora.terminal", "connection_id", string="Agora Terminals")

    _sql_constraints = [
        (
            "agora_connection_credentials_unique",
            "unique(company_id, credential_key)",
            _("An Agora URL and token must use the same shared connection within one company."),
        ),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get("api_url"):
                values["api_url"] = values["api_url"].strip()
            if values.get("api_token"):
                values["api_token"] = values["api_token"].strip()
        return super().create(vals_list)

    def write(self, values):
        values = dict(values)
        if values.get("api_url"):
            values["api_url"] = values["api_url"].strip()
        if values.get("api_token"):
            values["api_token"] = values["api_token"].strip()
        return super().write(values)

    @api.depends("api_url")
    def _compute_normalized_url(self):
        for connection in self:
            value = (connection.api_url or "").strip()
            parsed = urlsplit(value)
            if parsed.scheme and parsed.netloc:
                normalized = urlunsplit((
                    parsed.scheme.lower(), parsed.netloc.lower(),
                    parsed.path.rstrip("/"), parsed.query, "",
                ))
            else:
                normalized = value.rstrip("/")
            connection.normalized_url = normalized or False

    @api.depends("normalized_url", "api_token")
    def _compute_credential_key(self):
        for connection in self:
            if not connection.normalized_url or not connection.api_token:
                connection.credential_key = False
                continue
            data = json.dumps(
                [connection.normalized_url, connection.api_token.strip()],
                ensure_ascii=False, separators=(",", ":"),
            ).encode("utf-8")
            connection.credential_key = hashlib.sha256(data).hexdigest()

    @api.depends("name")
    def _compute_display_name(self):
        for connection in self:
            connection.display_name = connection.name or _("Agora Connection")

    @api.constrains("api_url", "api_token", "company_id")
    def _check_connection(self):
        for connection in self:
            parsed = urlsplit((connection.api_url or "").strip())
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValidationError(_("Enter a valid Agora URL using HTTP or HTTPS."))
            if not (connection.api_token or "").strip():
                raise ValidationError(_("Enter the Agora API token."))
            if any(config.company_id != connection.company_id for config in connection.pos_config_ids):
                raise ValidationError(_(
                    "All Odoo POS configurations using one Agora connection must belong to "
                    "the same company."
                ))

    @api.model
    def _check_manager_access(self):
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_("Only administrators can manage Agora connections."))

    def _get_json(self, path, params, timeout=30):
        self.ensure_one()
        endpoint = urljoin(self.api_url.rstrip("/") + "/", "/" + path.lstrip("/"))
        try:
            response = requests.get(
                endpoint,
                params=params,
                headers={"Api-Token": self.api_token, "Accept": "application/json"},
                timeout=timeout,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_("The Agora server did not respond within the time limit.")) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_("Could not query the Agora API.")) from error
        if response.status_code != 200:
            if response.status_code in (401, 403):
                message = _("Agora rejected the API token (HTTP %(status)s).", status=response.status_code)
            else:
                message = _("The Agora server returned HTTP status %(status)s.", status=response.status_code)
            raise UserError(message)
        try:
            payload = response.json()
        except ValueError as error:
            raise UserError(_("The Agora response does not contain valid JSON.")) from error
        if not isinstance(payload, dict):
            raise UserError(_("The Agora response has an invalid format."))
        return payload

    def action_test_agora_connection(self, pos_config):
        self.ensure_one()
        self._check_manager_access()
        pos_config.ensure_one()
        if pos_config.agora_connection_id != self or pos_config.company_id != self.company_id:
            raise ValidationError(_("The Odoo POS must use this connection and company."))

        payload = self._get_json("/api/export-master/", {"filter": "WorkplacesSummary"}, timeout=10)
        rows = payload.get("WorkplacesSummary")
        if not isinstance(rows, list):
            raise UserError(_("Agora did not return a valid WorkplacesSummary list."))

        terminal_values = self._normalize_terminal_rows(rows)

        Terminal = self.env["pos.agora.terminal"].sudo().with_context(_agora_terminal_import=True)
        imported_at = fields.Datetime.now()
        seen_ids = set()
        for values in terminal_values:
            agora_pos_id = values["agora_pos_id"]
            if agora_pos_id in seen_ids:
                raise UserError(_("Agora returned terminal ID %(id)s more than once.", id=agora_pos_id))
            seen_ids.add(agora_pos_id)
            values.update({"connection_id": self.id, "present_in_last_import": True, "last_imported_at": imported_at})
            terminal = Terminal.search([
                ("connection_id", "=", self.id), ("agora_pos_id", "=", agora_pos_id),
            ], limit=1)
            if terminal:
                terminal.write(values)
            else:
                Terminal.create(values)

        stale = self.terminal_ids.filtered(lambda terminal: terminal.agora_pos_id not in seen_ids)
        stale.with_context(_agora_terminal_import=True).write({"present_in_last_import": False})
        return {
            "type": "ir.actions.act_window",
            "name": _("Select Agora POS Terminals"),
            "res_model": "pos.agora.terminal.selection.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_connection_id": self.id,
                "default_pos_config_id": pos_config.id,
                "default_terminal_ids": [(6, 0, pos_config.agora_terminal_ids.ids)],
            },
        }

    @api.model
    def _normalize_terminal_rows(self, workplaces):
        result = []
        for workplace in workplaces:
            if not isinstance(workplace, dict):
                continue
            workplace_id = self._optional_positive_id(workplace.get("Id"))
            workplace_name = workplace.get("Name") or False
            groups = workplace.get("PosGroups") or []
            if not isinstance(groups, list):
                continue
            for group in groups:
                if not isinstance(group, dict):
                    continue
                points = group.get("PointsOfSale") or []
                if not isinstance(points, list):
                    continue
                for point in points:
                    if not isinstance(point, dict):
                        continue
                    terminal_id = self._optional_positive_id(point.get("Id"))
                    if not terminal_id or point.get("DeletionDate"):
                        continue
                    eligibility = self._terminal_eligibility(point)
                    result.append({
                        "agora_pos_id": terminal_id,
                        "name": point.get("Name") or _("Agora POS %(id)s", id=terminal_id),
                        "workplace_id": workplace_id or False,
                        "workplace_name": workplace_name,
                        "pos_group_id": self._optional_positive_id(group.get("Id")) or False,
                        "pos_group_name": group.get("Name") or False,
                        "has_master_association": eligibility["has_master"],
                        "cash_closing_enabled": eligibility["cash_closing"],
                        "source_payload": json.dumps(point, ensure_ascii=False, sort_keys=True),
                    })
        return result

    @api.model
    def _terminal_eligibility(self, point):
        master_keys = (
            "MasterID", "MasterId", "MasterPosId", "MasterPointOfSaleId", "MasterTerminalId",
            "MasterPointOfSale", "MasterPOS",
        )
        cash_keys = (
            "AllowCashTransactions", "CashClosingEnabled", "CashCloseoutEnabled", "PosCloseOutEnabled",
            "DoCashClosing", "CashCountOnClose", "CashArqueoEnabled",
        )
        master_key = next((key for key in master_keys if key in point), None)
        cash_key = next((key for key in cash_keys if key in point), None)
        if master_key is None or cash_key is None:
            missing = []
            if master_key is None:
                missing.append("master association")
            if cash_key is None:
                missing.append("cash closing setting")
            raise UserError(_(
                "Agora did not return the terminal %(id)s %(fields)s in WorkplacesSummary.",
                id=point.get("Id"), fields=" and ".join(missing),
            ))
        master_value = point.get(master_key)
        if isinstance(master_value, dict):
            master_value = master_value.get("Id")
        has_master = master_value not in (None, False, "", 0, "0")
        cash_closing = self._parse_api_boolean(point.get(cash_key))
        return {"has_master": has_master, "cash_closing": cash_closing}

    @api.model
    def _optional_positive_id(self, value):
        if value in (None, "") or isinstance(value, bool):
            return False
        try:
            result = int(value)
        except (TypeError, ValueError):
            return False
        return result if result > 0 else False

    @api.model
    def _parse_api_boolean(self, value):
        if isinstance(value, bool):
            return value
        if value in (1, "1", "true", "True", "TRUE"):
            return True
        return False


class PosAgoraTerminal(models.Model):
    _name = "pos.agora.terminal"
    _description = "Agora POS Terminal"
    _order = "connection_id, workplace_name, pos_group_name, name, agora_pos_id"
    _rec_name = "name"

    _SOURCE_FIELDS = {
        "connection_id", "agora_pos_id", "name", "workplace_id", "workplace_name",
        "pos_group_id", "pos_group_name", "has_master_association", "cash_closing_enabled",
        "present_in_last_import", "source_payload", "last_imported_at",
    }

    connection_id = fields.Many2one(
        "pos.agora.connection", required=True, index=True, ondelete="cascade", readonly=True,
    )
    server_url_key = fields.Char(
        related="connection_id.normalized_url", store=True, readonly=True, index=True,
        groups="base.group_system",
    )
    company_id = fields.Many2one(related="connection_id.company_id", store=True, readonly=True, index=True)
    pos_config_id = fields.Many2one(
        "pos.config", string="Odoo POS", index=True, ondelete="restrict",
        domain="[('is_agora', '=', True), ('agora_connection_id', '=', connection_id), ('company_id', '=', company_id)]",
    )
    agora_pos_id = fields.Integer(string="Agora POS ID", required=True, readonly=True, index=True)
    name = fields.Char(string="Agora POS", required=True, readonly=True)
    workplace_id = fields.Integer(string="Agora Workplace ID", readonly=True)
    workplace_name = fields.Char(string="Agora Workplace", readonly=True)
    pos_group_id = fields.Integer(string="Agora POS Group ID", readonly=True)
    pos_group_name = fields.Char(string="Agora POS Group", readonly=True)
    has_master_association = fields.Boolean(string="Has Master POS", readonly=True)
    cash_closing_enabled = fields.Boolean(string="Cash Closing Enabled", readonly=True)
    eligible = fields.Boolean(compute="_compute_eligible", store=True)
    assignment_available = fields.Boolean(
        compute="_compute_assignment_available",
        search="_search_assignment_available",
    )
    present_in_last_import = fields.Boolean(string="Present in Last Connection Check", readonly=True)
    source_payload = fields.Text(string="Agora Data", readonly=True)
    last_imported_at = fields.Datetime(string="Last Connection Check", readonly=True, copy=False)
    closeout_ids = fields.One2many("pos.agora.closeout", "terminal_id", string="Closeouts", readonly=True)

    _sql_constraints = [
        ("agora_terminal_id_unique", "unique(connection_id, agora_pos_id)", _("This Agora terminal already exists for this connection.")),
        ("agora_terminal_id_positive", "check(agora_pos_id > 0)", _("An Agora POS ID must be greater than zero.")),
    ]

    @api.depends("has_master_association", "cash_closing_enabled", "present_in_last_import")
    def _compute_eligible(self):
        for terminal in self:
            terminal.eligible = terminal.present_in_last_import and not terminal.has_master_association and terminal.cash_closing_enabled

    @api.depends("server_url_key", "agora_pos_id", "pos_config_id")
    def _compute_assignment_available(self):
        Terminal = self.sudo()
        assigned = Terminal.search([("pos_config_id", "!=", False)])
        assigned_keys = {
            (terminal.server_url_key, terminal.agora_pos_id)
            for terminal in assigned
        }
        for terminal in self:
            key = (terminal.server_url_key, terminal.agora_pos_id)
            terminal.assignment_available = not terminal.pos_config_id and key not in assigned_keys

    @api.model
    def _search_assignment_available(self, operator, value):
        if operator not in ("=", "!="):
            raise UserError(_("Unsupported search operator for terminal availability."))
        expected = bool(value)
        if operator == "!=":
            expected = not expected

        Terminal = self.sudo()
        assigned = Terminal.search([("pos_config_id", "!=", False)])
        assigned_keys = {
            (terminal.server_url_key, terminal.agora_pos_id)
            for terminal in assigned
        }
        available_ids = [
            terminal.id
            for terminal in Terminal.search([("pos_config_id", "=", False)])
            if (terminal.server_url_key, terminal.agora_pos_id) not in assigned_keys
        ]
        return [("id", "in" if expected else "not in", available_ids)]

    @api.constrains("pos_config_id", "connection_id")
    def _check_pos_config(self):
        for terminal in self:
            if terminal.pos_config_id and (
                terminal.pos_config_id.agora_connection_id != terminal.connection_id
                or terminal.pos_config_id.company_id != terminal.company_id
                or not terminal.pos_config_id.is_agora
            ):
                raise ValidationError(_("The selected Odoo POS must use the same Agora connection and company."))
            if terminal.pos_config_id and not self.env.context.get("_agora_legacy_migration"):
                duplicate = self.sudo().search([
                    ("id", "!=", terminal.id),
                    ("server_url_key", "=", terminal.server_url_key),
                    ("agora_pos_id", "=", terminal.agora_pos_id),
                    ("pos_config_id", "!=", False),
                ], limit=1)
                if duplicate:
                    raise ValidationError(_(
                        "The same Agora POS cannot be assigned to two Odoo POS configurations "
                        "for one URL."
                    ))

    def write(self, values):
        if self._SOURCE_FIELDS.intersection(values) and not self.env.context.get("_agora_terminal_import"):
            raise AccessError(_("Agora terminal data can only be changed by testing the connection."))
        return super().write(values)

    def action_unassign(self):
        self.ensure_one()
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_("Only administrators can change Agora terminal assignments."))
        if self.closeout_ids:
            raise UserError(_("A terminal with imported closeouts cannot be unassigned."))
        self.write({"pos_config_id": False})


