from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pos_config_is_agora = fields.Boolean(related="pos_config_id.is_agora")
    pos_agora_size_attribute_id = fields.Many2one(
        related="pos_config_id.agora_size_attribute_id",
        readonly=False,
    )
    pos_agora_color_attribute_id = fields.Many2one(
        related="pos_config_id.agora_color_attribute_id",
        readonly=False,
    )
