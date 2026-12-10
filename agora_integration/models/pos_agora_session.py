from odoo import fields, models


class PosSession(models.Model):
    _inherit = "pos.session"

    is_agora_config = fields.Boolean(
        related="config_id.is_agora",
        string="Punt de venda Àgora",
    )
