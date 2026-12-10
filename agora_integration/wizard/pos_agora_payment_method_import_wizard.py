from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PosAgoraPaymentMethodImportWizard(models.TransientModel):
    _name = "pos.agora.payment.method.import.wizard"
    _description = "Importar formes de pagament d'Àgora"

    pos_config_id = fields.Many2one(
        "pos.config",
        string="Punt de venda Àgora",
        required=True,
        domain=[("is_agora", "=", True)],
    )

    @api.constrains("pos_config_id")
    def _check_agora_pos(self):
        for wizard in self:
            if wizard.pos_config_id and not wizard.pos_config_id.is_agora:
                raise UserError(_(
                    "Només es poden consultar formes de pagament de punts de venda "
                    "configurats com a Àgora."
                ))

    def action_view_payment_methods(self):
        self.ensure_one()
        return self._get_payment_methods_action()

    def action_import_payment_methods(self):
        self.ensure_one()
        self.env["pos.agora.payment.method"].import_from_pos_config(
            self.pos_config_id,
            replace_existing=True,
        )
        return self._get_payment_methods_action()

    def action_update_payment_methods(self):
        self.ensure_one()
        self.env["pos.agora.payment.method"].import_from_pos_config(
            self.pos_config_id,
            replace_existing=False,
        )
        return self._get_payment_methods_action()

    def _get_payment_methods_action(self):
        action = self.env.ref(
            "agora_integration.action_pos_agora_payment_method"
        ).read()[0]
        action["domain"] = [("pos_config_id", "=", self.pos_config_id.id)]
        action["context"] = {
            **self.env.context,
            "default_pos_config_id": self.pos_config_id.id,
            "search_default_group_by_pos_config": 1,
        }
        return action
