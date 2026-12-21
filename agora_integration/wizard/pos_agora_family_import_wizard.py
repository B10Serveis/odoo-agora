from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PosAgoraFamilyImportWizard(models.TransientModel):
    _name = "pos.agora.family.import.wizard"
    _description = "Import Agora Families"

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
                    "Families can only be viewed for points of sale configured for Agora."
                ))

    def action_view_families(self):
        self.ensure_one()
        return self._get_families_action()

    def action_import_families(self):
        self.ensure_one()
        self.env["pos.agora.family"].import_from_pos_config(
            self.pos_config_id,
            replace_existing=True,
        )
        return self._get_families_action()

    def action_update_families(self):
        self.ensure_one()
        self.env["pos.agora.family"].import_from_pos_config(
            self.pos_config_id,
            replace_existing=False,
        )
        return self._get_families_action()

    def _get_families_action(self):
        action = self.env.ref("agora_integration.action_pos_agora_family").read()[0]
        action["domain"] = [("connection_id", "=", self.pos_config_id.sudo().agora_connection_id.id)]
        action["context"] = {
            **self.env.context,
            "default_connection_id": self.pos_config_id.sudo().agora_connection_id.id,
            "search_default_group_by_connection": 1,
        }
        return action
