from odoo import fields, models, _
from odoo.tools import float_compare, float_repr


class PosOrderLine(models.Model):
    _inherit = "pos.order.line"

    display_type = fields.Selection(
        [
            ("product", "Product"),
            ("line_note", "Comment"),
        ],
        string="Display Type",
        default="product",
        required=True,
        readonly=True,
        copy=True,
    )

    def _compute_amount_line_all(self):
        self.ensure_one()
        if self.display_type == "line_note":
            return {"price_subtotal": 0.0, "price_subtotal_incl": 0.0}
        return super()._compute_amount_line_all()

    def _export_for_ui(self, orderline):
        values = super()._export_for_ui(orderline)
        values["display_type"] = orderline.display_type
        return values


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _prepare_invoice_lines(self):
        self.ensure_one()
        invoice_lines = []
        for line in self.lines:
            if line.display_type == "line_note":
                invoice_lines.append((0, None, {
                    "name": line.full_product_name,
                    "display_type": "line_note",
                }))
                continue

            invoice_lines.append((0, None, self._prepare_invoice_line(line)))
            if (
                line.order_id.pricelist_id.discount_policy == "without_discount"
                and float_compare(
                    line.price_unit,
                    line.product_id.lst_price,
                    precision_rounding=self.currency_id.rounding,
                ) < 0
            ):
                invoice_lines.append((0, None, {
                    "name": _(
                        "Price discount from %s -> %s",
                        float_repr(
                            line.product_id.lst_price,
                            self.currency_id.decimal_places,
                        ),
                        float_repr(
                            line.price_unit,
                            self.currency_id.decimal_places,
                        ),
                    ),
                    "display_type": "line_note",
                }))
            if line.customer_note:
                invoice_lines.append((0, None, {
                    "name": line.customer_note,
                    "display_type": "line_note",
                }))

        return invoice_lines
* Definir la gestió dels afegits per al control d'estoc i l'exportació d'articles.