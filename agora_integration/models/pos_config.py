from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosConfig(models.Model):
    _inherit = "pos.config"

    is_agora = fields.Boolean(string="Agora Point of Sale")
    agora_connection_id = fields.Many2one(
        "pos.agora.connection",
        string="Agora Connection",
        ondelete="restrict",
        check_company=True,
        groups="base.group_system",
        domain="[('company_id', '=', company_id)]",
    )
    agora_api_url = fields.Char(
        related="agora_connection_id.api_url",
        string="Agora API URL",
        readonly=False,
        groups="base.group_system",
    )
    agora_api_token = fields.Char(
        related="agora_connection_id.api_token",
        string="Agora API Token",
        readonly=False,
        groups="base.group_system",
    )
    agora_terminal_ids = fields.One2many(
        "pos.agora.terminal", "pos_config_id", string="Agora POS Terminals",
        groups="base.group_system",
    )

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

    @api.constrains("agora_connection_id", "company_id")
    def _check_agora_connection_company(self):
        for config in self:
            if config.agora_connection_id and config.agora_connection_id.company_id != config.company_id:
                raise ValidationError(_(
                    "An Agora connection can only be used by Odoo POS configurations "
                    "from the same company."
                ))
            if any(
                terminal.connection_id != config.agora_connection_id
                for terminal in config.agora_terminal_ids
            ):
                raise ValidationError(_(
                    "Change or unassign the Agora terminals before selecting a different connection."
                ))

    def action_test_agora_connection(self):
        self.ensure_one()
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_(
                "Only administrators can test the Agora connection."
            ))
        if not self.is_agora:
            raise UserError(_("Enable the Agora integration before testing the connection."))
        if not self.agora_connection_id:
            raise UserError(_("Select or create an Agora connection first."))
        return self.agora_connection_id.action_test_agora_connection(self)
