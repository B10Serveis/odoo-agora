from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class PosAgoraPaymentMethodCreateWizard(models.TransientModel):
    _name = "pos.agora.payment.method.create.wizard"
    _description = "Crear forma de pagament d'Odoo per a Àgora"

    agora_payment_method_id = fields.Many2one(
        "pos.agora.payment.method",
        string="Forma de pagament d'Àgora",
        required=True,
        readonly=True,
    )
    pos_config_id = fields.Many2one(
        related="agora_payment_method_id.pos_config_id",
        string="Punt de venda",
        readonly=True,
    )
    company_id = fields.Many2one(
        related="agora_payment_method_id.company_id",
        string="Empresa",
        readonly=True,
    )
    name = fields.Char(string="Nom a Odoo", required=True)
    method_type = fields.Selection(
        [
            ("cash", "Efectiu"),
            ("bank", "Banc o targeta"),
            ("pay_later", "Compte de client"),
        ],
        string="Tipus de pagament",
        required=True,
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Diari",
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
                        "Selecciona un diari de tipus %(type)s per a aquesta forma de pagament.",
                        type=("caixa" if wizard.method_type == "cash" else "banc"),
                    ))
                if wizard.journal_id.type != wizard.method_type:
                    raise ValidationError(_(
                        "El diari ha de ser del mateix tipus que la forma de pagament."
                    ))
                if wizard.journal_id.company_id != wizard.company_id:
                    raise ValidationError(_(
                        "El diari ha de pertànyer a l'empresa del punt de venda."
                    ))
            elif wizard.journal_id:
                raise ValidationError(_(
                    "Les formes de pagament de tipus compte de client no poden tenir diari."
                ))

    def action_create_payment_method(self):
        self.ensure_one()
        source = self.agora_payment_method_id
        source._check_manager_access()
        if not source.present_in_last_import:
            raise UserError(_(
                "No es pot crear una forma d'Odoo per a una forma d'Àgora que no s'ha "
                "retornat a l'última importació."
            ))
        if source.odoo_payment_method_id:
            raise UserError(_("Aquesta forma de pagament ja està mapejada."))
        if source.pos_config_id.has_active_session:
            raise UserError(_(
                "Tanca la sessió del punt de venda abans d'afegir-hi formes de pagament."
            ))
        if not self.name or not self.name.strip():
            raise UserError(_("Indica un nom per a la forma de pagament d'Odoo."))

        method = self.env["pos.payment.method"].create({
            "name": self.name.strip(),
            "company_id": self.company_id.id,
            "journal_id": self.journal_id.id or False,
            "config_ids": [(4, self.pos_config_id.id)],
        })
        source.write({"odoo_payment_method_id": method.id})
        return {
            "type": "ir.actions.act_window",
            "name": _("Forma de pagament d'Odoo"),
            "res_model": "pos.payment.method",
            "res_id": method.id,
            "view_mode": "form",
            "target": "current",
        }
