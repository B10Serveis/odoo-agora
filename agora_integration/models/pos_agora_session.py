from odoo import api, fields, models


class PosSession(models.Model):
    _inherit = "pos.session"

    is_agora_config = fields.Boolean(
        related="config_id.is_agora",
        string="Agora Point of Sale",
    )
    agora_closeout_ids = fields.One2many(
        "pos.agora.closeout", "pos_session_id", string="Agora Closeout", readonly=True,
    )
    is_agora_import = fields.Boolean(
        string="Imported from Agora", compute="_compute_agora_import", store=True,
    )
    agora_business_day = fields.Date(
        string="Agora Business Day", compute="_compute_agora_import", store=True,
    )

    @api.depends("agora_closeout_ids", "agora_closeout_ids.business_day")
    def _compute_agora_import(self):
        for session in self:
            closeout = session.agora_closeout_ids[:1]
            session.is_agora_import = bool(closeout)
            session.agora_business_day = closeout.business_day if closeout else False

    def _create_picking_at_end_of_session(self):
        if self.agora_closeout_ids:
            return
        return super()._create_picking_at_end_of_session()

    def _create_account_move(self, balancing_account=False, amount_to_balance=0,
                             bank_payment_method_diffs=None):
        result = super()._create_account_move(
            balancing_account=balancing_account,
            amount_to_balance=amount_to_balance,
            bank_payment_method_diffs=bank_payment_method_diffs,
        )
        closeout = self.agora_closeout_ids[:1]
        if closeout and self.move_id and closeout.business_day:
            # Keep the accounting entry on the source business day rather than
            # the day an operator happens to import the closeout.
            self.move_id.write({"date": closeout.business_day})
        return result
