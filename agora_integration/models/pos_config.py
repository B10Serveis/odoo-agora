import hashlib
import json
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosConfig(models.Model):
    _inherit = "pos.config"

    is_agora = fields.Boolean(string="Agora Point of Sale")
    agora_size_attribute_id = fields.Many2one(
        "product.attribute",
        string="Agora Size Attribute",
        domain=[("create_variant", "=", "always")],
        help="Odoo attribute used for sizes imported from Agora.",
    )
    agora_color_attribute_id = fields.Many2one(
        "product.attribute",
        string="Agora Color Attribute",
        domain=[("create_variant", "=", "always")],
        help="Odoo attribute used for colors imported from Agora.",
    )
    agora_api_url = fields.Char(
        string="Agora API URL",
        groups="base.group_system",
    )
    agora_api_token = fields.Char(
        string="Agora API Token",
        groups="base.group_system",
    )
    agora_connection_key = fields.Char(
        compute="_compute_agora_connection_key",
        store=True,
        index=True,
        copy=False,
        groups="base.group_system",
    )

    _sql_constraints = [
        (
            "agora_connection_key_unique",
            "unique(agora_connection_key)",
            _("This Agora connection is already assigned to another point of sale."),
        ),
    ]

    @api.constrains("agora_size_attribute_id", "agora_color_attribute_id")
    def _check_agora_product_attributes(self):
        for config in self:
            if (
                config.agora_size_attribute_id
                and config.agora_size_attribute_id == config.agora_color_attribute_id
            ):
                raise ValidationError(_(
                    "Select different Odoo attributes for Agora sizes and colors."
                ))
            for attribute in (
                config.agora_size_attribute_id,
                config.agora_color_attribute_id,
            ):
                if attribute and attribute.create_variant != "always":
                    raise ValidationError(_(
                        "Odoo product attribute %(attribute)s must create variants instantly.",
                        attribute=attribute.display_name,
                    ))

    def open_ui(self):
        self.ensure_one()
        if self.is_agora:
            raise UserError(_(
                "This point of sale is managed by Agora and cannot be opened from Odoo."
            ))
        return super().open_ui()

    def open_existing_session_cb(self):
        self.ensure_one()
        if self.is_agora:
            raise UserError(_(
                "Sessions for Agora-managed points of sale can only be opened or closed in Agora."
            ))
        return super().open_existing_session_cb()

    def _ensure_agora_order_sequences(self):
        Sequence = self.env["ir.sequence"].sudo()
        for config in self:
            sequence_values = {}
            if not config.sequence_id:
                sequence_values["sequence_id"] = Sequence.create({
                    "name": _("POS Order %s", config.name),
                    "padding": 4,
                    "prefix": "%s/" % config.name,
                    "code": "pos.order",
                    "company_id": config.company_id.id or False,
                    "implementation": config._config_sequence_implementation(),
                }).id
            if not config.sequence_line_id:
                sequence_values["sequence_line_id"] = Sequence.create({
                    "name": _("POS order line %s", config.name),
                    "padding": 4,
                    "prefix": "%s/" % config.name,
                    "code": "pos.order.line",
                    "company_id": config.company_id.id or False,
                    "implementation": config._config_sequence_implementation(),
                }).id
            if sequence_values:
                config.sudo().write(sequence_values)

    @api.depends("agora_api_url", "agora_api_token")
    def _compute_agora_connection_key(self):
        for config in self:
            base_url = (config.agora_api_url or "").strip()
            token = (config.agora_api_token or "").strip()
            if not base_url or not token:
                config.agora_connection_key = False
                continue

            parsed_url = urlsplit(base_url)
            if parsed_url.scheme and parsed_url.netloc:
                normalized_url = urlunsplit((
                    parsed_url.scheme.lower(),
                    parsed_url.netloc.lower(),
                    parsed_url.path.rstrip("/"),
                    parsed_url.query,
                    "",
                ))
            else:
                normalized_url = base_url.rstrip("/")
            connection_data = json.dumps(
                [normalized_url, token], ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
            config.agora_connection_key = hashlib.sha256(connection_data).hexdigest()

    @api.constrains("agora_api_url", "agora_api_token")
    def _check_unique_agora_connection(self):
        for config in self:
            if not config.agora_connection_key:
                continue
            # A normal ORM search flushes the pending computed key first, so
            # the SQL unique constraint would fire before this friendly error.
            self.env.cr.execute(
                "SELECT 1 FROM pos_config "
                "WHERE agora_connection_key = %s AND id != %s LIMIT 1",
                (config.agora_connection_key, config.id),
            )
            if self.env.cr.fetchone():
                raise ValidationError(_(
                    "The same Agora URL and token cannot be assigned to more than one "
                    "point of sale."
                ))

    def action_test_agora_connection(self):
        self.ensure_one()
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_(
                "Only administrators can test the Agora connection."
            ))
        if not self.is_agora:
            raise UserError(_("Enable the Agora integration before testing the connection."))

        base_url = (self.agora_api_url or "").strip()
        token = (self.agora_api_token or "").strip()
        parsed_url = urlsplit(base_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise UserError(_("Enter a valid URL using the HTTP or HTTPS protocol."))
        if not token:
            raise UserError(_(
                "Enter the Agora API token before testing the connection."
            ))

        # The guide has no health endpoint; this light master-data request checks
        # both connectivity and the API token without exporting sales data.
        endpoint = urljoin(base_url.rstrip("/") + "/", "/api/export-master/")
        try:
            response = requests.get(
                endpoint,
                params={"filter": "WorkplacesSummary"},
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=10,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout:
            return self._agora_connection_notification(
                _("Connection Timed Out"),
                _("The Agora server did not respond within the time limit."),
                "warning",
            )
        except requests.exceptions.ConnectionError:
            return self._agora_connection_notification(
                _("Unable to Connect"),
                _("Could not establish a connection to the Agora server."),
                "danger",
            )
        except requests.exceptions.RequestException:
            return self._agora_connection_notification(
                _("Connection Error"),
                _("An error occurred while querying the Agora API."),
                "danger",
            )

        if response.status_code == 200:
            return self._agora_connection_notification(
                _("Connection Successful"),
                _("The Agora server responded successfully and accepted the token."),
                "success",
            )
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
        return self._agora_connection_notification(
            _("Unable to Validate Connection"), message, "danger"
        )

    @api.model
    def _agora_connection_notification(self, title, message, notification_type):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": title,
                "message": message,
                "type": notification_type,
                "sticky": False,
            },
        }
