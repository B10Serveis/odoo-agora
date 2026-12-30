from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    agora_user_ids = fields.One2many(
        "pos.agora.user",
        "employee_id",
        string="Agora Users",
        readonly=True,
        groups="point_of_sale.group_pos_manager,base.group_system",
    )
