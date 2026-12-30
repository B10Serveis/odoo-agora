from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    agora_product_ids = fields.Many2many(
        "pos.agora.product",
        string="Agora Products",
        compute="_compute_agora_product_ids",
        readonly=True,
        groups="point_of_sale.group_pos_manager,base.group_system",
    )

    def _compute_agora_product_ids(self):
        mappings_by_template = {template.id: self.env["pos.agora.product"] for template in self}
        variant_ids = self.mapped("product_variant_ids").ids
        mappings = self.env["pos.agora.product"].search([
            "|",
            ("product_id", "in", variant_ids),
            ("product_template_id", "in", self.ids),
        ]) if variant_ids else self.env["pos.agora.product"].search([
            ("product_template_id", "in", self.ids),
        ])
        for mapping in mappings:
            template_id = (
                mapping.product_template_id.id
                or mapping.product_id.product_tmpl_id.id
            )
            mappings_by_template[template_id] |= mapping
        format_mappings = self.env["pos.agora.product.format"].search([
            ("product_id", "in", variant_ids),
        ]) if variant_ids else self.env["pos.agora.product.format"]
        for format_mapping in format_mappings:
            template_id = format_mapping.product_id.product_tmpl_id.id
            mappings_by_template[template_id] |= format_mapping.agora_product_id
        for template in self:
            template.agora_product_ids = mappings_by_template[template.id]
