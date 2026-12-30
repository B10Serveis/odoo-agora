from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PosAgoraUserImportWizard(models.TransientModel):
    _name = "pos.agora.user.import.wizard"
    _description = "Import Agora Users"

    pos_config_id = fields.Many2one(
        "pos.config",
        string="Agora Point of Sale",
        required=True,
        domain=[("is_agora", "=", True)],
    )

    @api.constrains("pos_config_id")
    def _check_agora_pos(self):
        for wizard in self:
            if wizard.pos_config_id and not wizard.pos_config_id.is_agora:
                raise UserError(_(
                    "Users can only be viewed for points of sale configured for Agora."
                ))

    def action_view_users(self):
        self.ensure_one()
        return self._get_users_action()

    def action_import_users(self):
        self.ensure_one()
        self.env["pos.agora.user"].import_from_pos_config(self.pos_config_id)
        return self._get_users_action()

    def _get_users_action(self):
        action = self.env.ref("agora_integration.action_pos_agora_user").read()[0]
        action["domain"] = [("pos_config_id", "=", self.pos_config_id.id)]
        action["context"] = {
            **self.env.context,
            "default_pos_config_id": self.pos_config_id.id,
            "search_default_group_by_pos_config": 1,
        }
        return action
