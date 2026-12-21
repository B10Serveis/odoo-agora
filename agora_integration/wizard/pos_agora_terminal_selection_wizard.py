from odoo import fields, models, _
from odoo.exceptions import UserError


class PosAgoraTerminalSelectionWizard(models.TransientModel):
    _name = "pos.agora.terminal.selection.wizard"
    _description = "Select Agora POS Terminals"

    connection_id = fields.Many2one("pos.agora.connection", required=True, readonly=True)
    pos_config_id = fields.Many2one("pos.config", required=True, readonly=True)
    terminal_ids = fields.Many2many(
        "pos.agora.terminal", string="Agora POS Terminals",
        domain="[('connection_id', '=', connection_id), '|', ('pos_config_id', '=', pos_config_id), '&', ('eligible', '=', True), ('assignment_available', '=', True)]",
    )

    def action_apply(self):
        self.ensure_one()
        self.connection_id._check_manager_access()
        if self.pos_config_id.agora_connection_id != self.connection_id:
            raise UserError(_("The Odoo POS must use the selected Agora connection."))
        current = self.pos_config_id.agora_terminal_ids
        if any(
            terminal.connection_id != self.connection_id
            or (not terminal.eligible and terminal not in current)
            for terminal in self.terminal_ids
        ):
            raise UserError(_("Select only eligible terminals from this Agora connection."))
        removed = current - self.terminal_ids
        if any(terminal.closeout_ids for terminal in removed):
            raise UserError(_("A terminal with imported closeouts cannot be unassigned."))
        if any(terminal.pos_config_id and terminal.pos_config_id != self.pos_config_id for terminal in self.terminal_ids):
            raise UserError(_("An Agora terminal cannot be assigned to more than one Odoo POS."))
        removed.write({"pos_config_id": False})
        self.terminal_ids.write({"pos_config_id": self.pos_config_id.id})
        return {"type": "ir.actions.client", "tag": "reload"}
