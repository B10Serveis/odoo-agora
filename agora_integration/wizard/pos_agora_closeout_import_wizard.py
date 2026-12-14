from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PosAgoraCloseoutImportWizard(models.TransientModel):
    _name = "pos.agora.closeout.import.wizard"
    _description = "Import Agora POS Closeouts"

    pos_config_id = fields.Many2one(
        "pos.config", string="Agora Point of Sale", required=True,
        domain=[("is_agora", "=", True)],
    )
    business_day = fields.Date(
        string="Business Day", required=True, default=fields.Date.context_today,
    )

    @api.constrains("pos_config_id")
    def _check_agora_pos(self):
        for wizard in self:
            if wizard.pos_config_id and not wizard.pos_config_id.is_agora:
                raise UserError(_("Closeouts can only be imported for a POS configured for Agora."))

    def action_import_closeouts(self):
        self.ensure_one()
        result = self.env["pos.agora.closeout"].import_from_pos_config(
            self.pos_config_id, self.business_day,
        )
        action = self.env.ref("agora_integration.action_pos_agora_closeout").read()[0]
        action["domain"] = [
            ("pos_config_id", "=", self.pos_config_id.id),
            ("business_day", "=", self.business_day),
        ]
        action["context"] = {
            **self.env.context,
            "default_pos_config_id": self.pos_config_id.id,
            "search_default_group_by_pos_config": 1,
        }
        message = _(
            "Imported or updated %(count)s closed Agora sessions.",
            count=result["imported"],
        )
        if result["ignored_open"]:
            message += " " + _(
                "Ignored %(count)s sessions without a close date.",
                count=result["ignored_open"],
            )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Agora Closeout Import"),
                "message": message,
                "type": "success",
                "sticky": False,
                "next": action,
            },
        }
