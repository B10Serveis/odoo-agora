from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class PosAgoraPaymentMethodCreateWizard(models.TransientModel):
    _name = "pos.agora.payment.method.create.wizard"
    _description = "Create Odoo Payment Method for Agora"

    agora_payment_method_id = fields.Many2one(
        "pos.agora.payment.method",
        string="Agora Payment Method",
        required=True,
        readonly=True,
    )
    pos_config_id = fields.Many2one(
        related="agora_payment_method_id.pos_config_id",
        string="Point of Sale",
        readonly=True,
    )
    company_id = fields.Many2one(
        related="agora_payment_method_id.company_id",
        string="Company",
        readonly=True,
    )
    name = fields.Char(string="Name in Odoo", required=True)
    method_type = fields.Selection(
        [
            ("cash", _("Cash")),
            ("bank", _("Bank or Card")),
            ("pay_later", _("Customer Account")),
        ],
        string="Payment Type",
        required=True,
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        domain="[('company_id', '=', company_id), ('type', '=', method_type)]",
    )

    @api.onchange("method_type")
    def _onchange_method_type(self):
        if self.journal_id and self.journal_id.type != self.method_type:
            self.journal_id = False

    @api.constrains("method_type", "journal_id", "company_id")
    def _check_payment_method_configuration(self):
        for wizard in self:
            if wizard.method_type in ("cash", "bank"):
                if not wizard.journal_id:
                    raise ValidationError(_(
                        "Select a journal of type %(type)s for this payment method.",
                        type=("caixa" if wizard.method_type == "cash" else "banc"),
                    ))
                if wizard.journal_id.type != wizard.method_type:
                    raise ValidationError(_(
                        "The journal must have the same type as the payment method."
                    ))
                if wizard.journal_id.company_id != wizard.company_id:
                    raise ValidationError(_(
                        "The journal must belong to the point of sale company."
                    ))
            elif wizard.journal_id:
                raise ValidationError(_(
                    "Customer account payment methods cannot have a journal."
                ))

    def action_create_payment_method(self):
        self.ensure_one()
        source = self.agora_payment_method_id
        source._check_manager_access()
        if not source.present_in_last_import:
            raise UserError(_(
                "An Odoo payment method cannot be created for an Agora method "
                "not returned in the last import."
            ))
        if source.odoo_payment_method_id:
            raise UserError(_("This payment method is already mapped."))
        if source.pos_config_id.has_active_session:
            raise UserError(_(
                "Close the point of sale session before adding payment methods."
            ))
        if not self.name or not self.name.strip():
            raise UserError(_("Enter a name for the Odoo payment method."))

        method = self.env["pos.payment.method"].create({
            "name": self.name.strip(),
            "company_id": self.company_id.id,
            "journal_id": self.journal_id.id or False,
            "config_ids": [(4, self.pos_config_id.id)],
        })
        source.write({"odoo_payment_method_id": method.id})
        return {
            "type": "ir.actions.act_window",
            "name": _("Odoo Payment Method"),
            "res_model": "pos.payment.method",
            "res_id": method.id,
            "view_mode": "form",
            "target": "current",
        }
