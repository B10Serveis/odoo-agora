from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    agora_customer_ids = fields.One2many(
        "pos.agora.customer",
        "partner_id",
        string="Agora Customers",
        readonly=True,
        groups="point_of_sale.group_pos_manager,base.group_system",
    )
