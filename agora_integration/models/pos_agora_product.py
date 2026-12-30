import json
import math
from urllib.parse import urljoin, urlsplit

import requests

from ..utils import parse_agora_datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.float_utils import float_is_zero


class PosAgoraProduct(models.Model):
    _name = "pos.agora.product"
    _description = "Imported Agora Product"
    _order = "pos_config_id, agora_id"
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "pos_config_id",
        "agora_id",
        "name",
        "plu",
        "barcode",
        "barcode_resolution",
        "barcode_values_json",
        "agora_family_id",
        "family_id",
        "agora_tax_id",
        "tax_id",
        "base_sale_format_id",
        "uses_sale_formats",
        "is_menu",
        "saleable_as_main",
        "is_sold_by_weight",
        "stock_control_mode",
        "stock_control_mode_known",
        "stock_controlled",
        "has_sizes_or_colors",
        "size_ids",
        "color_ids",
        "has_additional_formats",
        "deletion_date",
        "last_imported_at",
        "price_ids",
    }

    pos_config_id = fields.Many2one(
        "pos.config",
        string="Agora Point of Sale",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        domain=[("is_agora", "=", True)],
    )
    company_id = fields.Many2one(
        related="pos_config_id.company_id",
        string="Company",
        store=True,
        readonly=True,
        index=True,
    )
    agora_id = fields.Integer(
        string="Agora ID",
        required=True,
        readonly=True,
        group_operator=False,
    )
    name = fields.Char(string="Name in Agora", required=True, readonly=True)
    plu = fields.Char(string="Agora PLU", readonly=True)
    barcode = fields.Char(string="Agora Barcode", readonly=True)
    barcode_resolution = fields.Selection(
        [
            ("none", _("No Base Barcode")),
            ("unique", _("Unique Base Barcode")),
            ("ambiguous", _("More than One Base Barcode")),
            ("variant", _("Barcodes Associated with Sizes or Colors")),
        ],
        string="Barcode Status",
        readonly=True,
    )
    barcode_values_json = fields.Text(string="Received Barcodes", readonly=True)
    agora_family_id = fields.Integer(
        string="Agora Family ID",
        readonly=True,
        group_operator=False,
    )
    family_id = fields.Many2one(
        "pos.agora.family",
        string="Imported Agora Family",
        readonly=True,
        ondelete="set null",
        domain="[('pos_config_id', '=', pos_config_id)]",
    )
    agora_tax_id = fields.Integer(
        string="Agora Tax ID",
        required=True,
        readonly=True,
        group_operator=False,
    )
    tax_id = fields.Many2one(
        "pos.agora.tax",
        string="Imported Agora Tax",
        readonly=True,
        ondelete="set null",
        domain="[('pos_config_id', '=', pos_config_id)]",
    )
    base_sale_format_id = fields.Integer(
        string="Agora Base Format ID",
        readonly=True,
        group_operator=False,
    )
    uses_sale_formats = fields.Boolean(
        string="Uses Sale Formats",
        readonly=True,
    )
    is_menu = fields.Boolean(string="Is a Menu in Agora", readonly=True)
    saleable_as_main = fields.Boolean(
        string="Sold as a Main Product in Agora",
        readonly=True,
        default=True,
    )
    is_sold_by_weight = fields.Boolean(
        string="Sold by Weight in Agora",
        readonly=True,
    )
    stock_control_mode = fields.Integer(
        string="StockControlMode in Agora",
        readonly=True,
    )
    stock_control_mode_known = fields.Boolean(
        string="Imported Stock Control Mode",
        readonly=True,
        default=False,
    )
    stock_controlled = fields.Boolean(
        string="Stock Controlled in Agora",
        compute="_compute_stock_controlled",
        store=True,
    )
    has_sizes_or_colors = fields.Boolean(
        string="Has Sizes or Colors in Agora",
        readonly=True,
    )
    size_ids = fields.Many2many(
        "pos.agora.product.attribute",
        "pos_agora_product_size_rel",
        "product_id",
        "attribute_value_id",
        string="Agora Sizes",
        readonly=True,
        domain="[('pos_config_id', '=', pos_config_id), ('attribute_type', '=', 'size')]",
    )
    color_ids = fields.Many2many(
        "pos.agora.product.attribute",
        "pos_agora_product_color_rel",
        "product_id",
        "attribute_value_id",
        string="Agora Colors",
        readonly=True,
        domain="[('pos_config_id', '=', pos_config_id), ('attribute_type', '=', 'color')]",
    )
    has_additional_formats = fields.Boolean(
        string="Has Additional Formats in Agora",
        readonly=True,
    )
    deletion_date = fields.Datetime(string="Archive Date in Agora", readonly=True)
    is_deleted = fields.Boolean(
        string="Archived in Agora",
        compute="_compute_is_deleted",
        store=True,
    )
    last_imported_at = fields.Datetime(
        string="Last Import",
        readonly=True,
        copy=False,
    )
    price_ids = fields.One2many(
        "pos.agora.product.price",
        "agora_product_id",
        string="Agora Prices",
        readonly=True,
    )
    format_ids = fields.One2many(
        "pos.agora.product.format",
        "agora_product_id",
        string="Sale Formats",
    )
    product_id = fields.Many2one(
        "product.product",
        string="Odoo Product",
        ondelete="set null",
        domain="[('product_tmpl_id.company_id', 'in', [False, company_id]) ]",
        help="For an article with sale formats, this is the non-saleable stock product used as the Kit BoM component. For a simple article, it is the sellable Odoo product.",
    )
    product_template_id = fields.Many2one(
        "product.template",
        string="Odoo Variant Template",
        ondelete="set null",
        domain="[('company_id', 'in', [False, company_id])]",
        help="Odoo product template whose size and color combinations represent this Agora product.",
    )
    mapping_status = fields.Selection(
        [
            ("unmapped", _("Pending Mapping")),
            ("pending", _("Synchronization Pending")),
            ("mapped", _("Synchronized")),
            ("deleted", _("Archived in Agora")),
        ],
        string="Mapping Status",
        compute="_compute_mapping_status",
        store=True,
    )
    sync_warnings = fields.Text(
        string="Synchronization Warnings",
        compute="_compute_mapping_status",
        store=True,
    )
    needs_odoo_product_creation = fields.Boolean(
        compute="_compute_needs_odoo_product_creation",
    )

    _sql_constraints = [
        (
            "pos_agora_product_id_unique",
            "unique(pos_config_id, agora_id)",
            _("This Agora product already exists for this point of sale."),
        ),
        (
            "pos_agora_product_id_positive",
            "check(agora_id > 0)",
            _("An Agora product ID must be greater than zero."),
        ),
        (
            "pos_agora_product_odoo_unique",
            "unique(product_id)",
            _("An Odoo product cannot be linked to more than one Agora product."),
        ),
        (
            "pos_agora_product_odoo_template_unique",
            "unique(product_template_id)",
            _("An Odoo product template cannot be linked to more than one Agora product."),
        ),
    ]

    @api.depends("deletion_date")
    def _compute_is_deleted(self):
        for product in self:
            product.is_deleted = bool(product.deletion_date)

    @api.depends("stock_control_mode", "stock_control_mode_known")
    def _compute_stock_controlled(self):
        for product in self:
            product.stock_controlled = (
                product.stock_control_mode_known
                and product.stock_control_mode != 0
            )

    @api.depends(
        "product_id",
        "product_template_id",
        "size_ids",
        "color_ids",
        "product_id.product_tmpl_id.product_variant_count",
        "family_id",
        "family_id.pos_category_id",
        "tax_id",
        "tax_id.odoo_tax_id",
        "tax_id.odoo_surcharge_tax_id",
        "tax_id.mapping_status",
        "price_ids",
        "price_ids.pricelist_id",
        "price_ids.pricelist_id.odoo_pricelist_id",
        "price_ids.price_is_manual",
        "price_ids.odoo_pricelist_item_id",
        "price_ids.odoo_pricelist_item_id.pricelist_id",
        "price_ids.odoo_pricelist_item_id.product_id",
        "price_ids.odoo_pricelist_item_id.product_tmpl_id",
        "price_ids.odoo_pricelist_item_id.applied_on",
        "pos_config_id.agora_size_attribute_id",
        "pos_config_id.agora_color_attribute_id",
        "product_template_id.attribute_line_ids.attribute_id",
        "product_template_id.attribute_line_ids.value_ids",
        "uses_sale_formats",
        "format_ids",
        "format_ids.product_id",
        "format_ids.saleable_as_main",
        "format_ids.is_deleted",
        "format_ids.mapping_status",
        "format_ids.sync_warnings",
        "barcode_resolution",
        "barcode_values_json",
        "has_sizes_or_colors",
        "size_ids.attribute_value_id",
        "color_ids.attribute_value_id",
        "has_additional_formats",
        "is_menu",
        "saleable_as_main",
        "is_deleted",
    )
    def _compute_mapping_status(self):
        for product in self:
            warnings = product._get_sync_warnings()
            product.sync_warnings = "\n".join(warnings)
            if product.is_deleted:
                product.mapping_status = "deleted"
            elif not product._has_odoo_mapping():
                product.mapping_status = "unmapped"
            elif warnings:
                product.mapping_status = "pending"
            else:
                product.mapping_status = "mapped"

    @api.depends(
        "product_id",
        "product_template_id",
        "is_deleted",
        "is_menu",
        "saleable_as_main",
        "uses_sale_formats",
        "has_sizes_or_colors",
        "format_ids.product_id",
        "format_ids.saleable_as_main",
        "format_ids.is_deleted",
    )
    def _compute_needs_odoo_product_creation(self):
        for product in self:
            if product.is_deleted:
                product.needs_odoo_product_creation = False
            elif product.has_sizes_or_colors:
                product.needs_odoo_product_creation = not product.product_template_id
            elif product.uses_sale_formats and not product.is_menu:
                product.needs_odoo_product_creation = (
                    not product.product_id
                    or any(
                        sale_format.saleable_as_main
                        and not sale_format.is_deleted
                        and not sale_format.product_id
                        for sale_format in product.format_ids
                    )
                )
            else:
                product.needs_odoo_product_creation = (
                    not product.product_id
                    and (product.saleable_as_main or product.is_menu)
                )

    def _has_odoo_mapping(self):
        self.ensure_one()
        return bool(
            self.product_template_id if self.has_sizes_or_colors else self.product_id
        )

    def _get_variant_sync_warnings(self):
        self.ensure_one()
        warnings = []
        if self.uses_sale_formats:
            warnings.append(_(
                "Agora does not allow sale formats together with sizes or colors."
            ))
        if self.is_menu:
            warnings.append(_("Agora menus cannot use product sizes or colors."))
        if not self.product_template_id:
            warnings.append(_("Map or create an Odoo product template with variants."))
        if not self.size_ids and not self.color_ids:
            warnings.append(_("The Agora product has no imported size or color values."))
        unmapped_size = any(
            not value.attribute_value_id
            or value.attribute_value_id.attribute_id
            != self.pos_config_id.agora_size_attribute_id
            for value in self.size_ids
        )
        unmapped_color = any(
            not value.attribute_value_id
            or value.attribute_value_id.attribute_id
            != self.pos_config_id.agora_color_attribute_id
            for value in self.color_ids
        )
        if unmapped_size or unmapped_color:
            warnings.append(_("Map all Agora size and color values to Odoo attributes."))
        if self.product_template_id:
            template = self.product_template_id
            extra_variant_lines = template.attribute_line_ids.filtered(
                lambda line: (
                    line.attribute_id.create_variant != "no_variant"
                    and line.attribute_id not in (
                        self.pos_config_id.agora_size_attribute_id,
                        self.pos_config_id.agora_color_attribute_id,
                    )
                    and len(line.value_ids) > 1
                )
            )
            if extra_variant_lines:
                warnings.append(_(
                    "The Odoo product template has other variant attributes that Agora cannot identify."
                ))
            expected_values = self.size_ids.mapped("attribute_value_id") | self.color_ids.mapped(
                "attribute_value_id"
            )
            template_values = template.attribute_line_ids.mapped("value_ids")
            if any(value not in template_values for value in expected_values):
                warnings.append(_(
                    "The Odoo product template is missing one or more imported size or color values."
                ))
            size_count = len(self.size_ids.mapped("attribute_value_id")) or 1
            color_count = len(self.color_ids.mapped("attribute_value_id")) or 1
            if size_count * color_count > 1000:
                warnings.append(_(
                    "The size and color combination would create more than 1000 Odoo variants."
                ))
        if not self.tax_id or self.tax_id.mapping_status != "mapped":
            warnings.append(_("Map the Agora tax to an Odoo tax."))
        if self.agora_family_id and (
            not self.family_id or not self.family_id.pos_category_id
        ):
            warnings.append(_("Map the Agora family to a POS category."))
        if not self.saleable_as_main:
            warnings.append(_("This product cannot be sold as a main product in Agora."))
        if self.barcode_values_json and self.barcode_values_json != "[]":
            _assignments, unresolved = self._variant_barcode_assignments()
            if unresolved:
                warnings.append(_(
                    "Some Agora barcodes could not be assigned to an Odoo variant."
                ))
        has_any_fixed_price = any(not price.price_is_manual for price in self.price_ids)
        for price in self.price_ids:
            if price.price_is_manual:
                if has_any_fixed_price:
                    warnings.append(_(
                        "Agora pricelist %(id)s requires entering the price at the point of sale.",
                        id=price.agora_pricelist_id,
                    ))
            elif not price.pricelist_id or not price.pricelist_id.odoo_pricelist_id:
                warnings.append(_(
                    "Map Agora pricelist %(id)s to an Odoo pricelist.",
                    id=price.agora_pricelist_id,
                ))
            elif (
                not price.odoo_pricelist_item_id
                or price.odoo_pricelist_item_id.pricelist_id
                != price.pricelist_id.odoo_pricelist_id
                or price.odoo_pricelist_item_id.product_tmpl_id
                != self.product_template_id
            ):
                warnings.append(_(
                    "The product price has not yet been synchronized to pricelist %(name)s.",
                    name=price.pricelist_id.name,
                ))
        return warnings

    def _variant_value_for_source_id(self, attribute_type, source_id):
        self.ensure_one()
        source_values = self.size_ids if attribute_type == "size" else self.color_ids
        if source_id is False:
            source_id = None
        if source_id in (None, ""):
            if source_values:
                raise UserError(_(
                    "Agora invoice line is missing the product %(type) ID.",
                    type=_(attribute_type),
                ))
            return self.env["product.attribute.value"]
        if isinstance(source_id, bool):
            raise UserError(_(
                "Agora invoice line has an invalid product %(type) ID.",
                type=_(attribute_type),
            ))
        try:
            source_id = int(source_id)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "Agora invoice line has an invalid product %(type) ID.",
                type=_(attribute_type),
            )) from error
        if source_id <= 0:
            raise UserError(_(
                "Agora invoice line has an invalid product %(type) ID.",
                type=_(attribute_type),
            ))
        source_value = source_values.filtered(lambda value: value.agora_id == source_id)[:1]
        if not source_value:
            raise UserError(_(
                "Agora product %(product)s does not have mapped %(type)s ID %(id)s.",
                product=self.name,
                type=_(attribute_type),
                id=source_id,
            ))
        if not source_value.attribute_value_id:
            raise UserError(_(
                "Agora %(type)s %(name)s has no mapped Odoo attribute value.",
                type=_(attribute_type),
                name=source_value.name,
            ))
        return source_value.attribute_value_id

    def _get_variant_product(self, size_id=None, color_id=None):
        self.ensure_one()
        if size_id is False:
            size_id = None
        if color_id is False:
            color_id = None
        if not self.product_template_id:
            raise UserError(_(
                "Agora product %(product)s has no mapped Odoo variant template.",
                product=self.name,
            ))
        required_values = self.env["product.attribute.value"]
        if self.size_ids:
            required_values |= self._variant_value_for_source_id("size", size_id)
        elif size_id not in (None, ""):
            raise UserError(_(
                "Agora invoice line contains a size for product %(product)s that has no sizes.",
                product=self.name,
            ))
        if self.color_ids:
            required_values |= self._variant_value_for_source_id("color", color_id)
        elif color_id not in (None, ""):
            raise UserError(_(
                "Agora invoice line contains a color for product %(product)s that has no colors.",
                product=self.name,
            ))

        required_ids = set(required_values.ids)
        variants = self.product_template_id.with_context(active_test=False).product_variant_ids.filtered(
            lambda variant: required_ids.issubset(set(
                variant.product_template_attribute_value_ids.mapped(
                    "product_attribute_value_id"
                ).ids
            ))
        ).filtered("active")
        if len(variants) != 1:
            raise UserError(_(
                "Could not identify one Odoo variant for Agora product %(product)s.",
                product=self.name,
            ))
        return variants

    def _variant_barcode_assignments(self):
        self.ensure_one()
        try:
            barcode_rows = json.loads(self.barcode_values_json or "[]")
        except (TypeError, ValueError):
            return {}, 1
        if not isinstance(barcode_rows, list):
            return {}, 1
        template = self.product_template_id
        if not template:
            return {}, len(barcode_rows)

        assignments = {}
        unresolved = 0
        duplicate_variants = set()
        barcode_owners = {}
        variants = template.with_context(active_test=False).product_variant_ids.filtered("active")
        for row in barcode_rows:
            if not isinstance(row, dict) or not row.get("value"):
                unresolved += 1
                continue
            candidates = variants
            for source_id, source_values in (
                (row.get("size_id"), self.size_ids),
                (row.get("color_id"), self.color_ids),
            ):
                if source_id in (None, False, ""):
                    continue
                if isinstance(source_id, bool):
                    candidates = self.env["product.product"]
                    break
                try:
                    source_id = int(source_id)
                except (TypeError, ValueError):
                    candidates = self.env["product.product"]
                    break
                source_value = source_values.filtered(
                    lambda value: value.agora_id == source_id
                )[:1]
                if not source_value or not source_value.attribute_value_id:
                    candidates = self.env["product.product"]
                    break
                value_id = source_value.attribute_value_id.id
                candidates = candidates.filtered(
                    lambda variant: value_id in variant.product_template_attribute_value_ids.mapped(
                        "product_attribute_value_id"
                    ).ids
                )
            if len(candidates) != 1:
                unresolved += 1
                continue
            variant_id = candidates.id
            if variant_id in assignments:
                if assignments[variant_id] != row["value"]:
                    duplicate_variants.add(variant_id)
            else:
                assignments[variant_id] = row["value"]
            previous_variant_id = barcode_owners.get(row["value"])
            if previous_variant_id and previous_variant_id != variant_id:
                duplicate_variants.update((previous_variant_id, variant_id))
            else:
                barcode_owners[row["value"]] = variant_id
        for variant_id in duplicate_variants:
            assignments.pop(variant_id, None)
            unresolved += 1

        if assignments:
            company_domain = (
                ["|", ("company_id", "=", False), ("company_id", "=", self.company_id.id)]
                if self.company_id
                else []
            )
            existing_products = self.env["product.product"].sudo().search(
                [("barcode", "in", list(assignments.values()))] + company_domain
            )
            current_variant_ids = set(
                template.with_context(active_test=False).product_variant_ids.ids
            )
            for existing_product in existing_products:
                if existing_product.id in current_variant_ids:
                    continue
                for variant_id, barcode in list(assignments.items()):
                    if barcode == existing_product.barcode:
                        assignments.pop(variant_id)
                        unresolved += 1
        return assignments, unresolved

    def _sync_variant_barcodes(self):
        self.ensure_one()
        if not self.product_template_id:
            return
        assignments, _unresolved = self._variant_barcode_assignments()
        variants = self.product_template_id.with_context(
            active_test=False
        ).product_variant_ids
        target_by_barcode = {
            barcode: variant_id for variant_id, barcode in assignments.items()
        }
        for variant in variants:
            target_variant_id = target_by_barcode.get(variant.barcode)
            if target_variant_id and target_variant_id != variant.id:
                variant.sudo().write({"barcode": False})
        for variant_id, barcode in assignments.items():
            variant = variants.filtered(lambda item: item.id == variant_id)
            if variant and variant.barcode != barcode:
                variant.sudo().write({"barcode": barcode})

    def _sync_variant_template_attributes(self, template):
        self.ensure_one()
        if self.uses_sale_formats or self.is_menu:
            raise UserError(_(
                "Agora product %(product)s cannot combine menus or sale formats with sizes or colors.",
                product=self.name,
            ))
        size_count = len(self.size_ids.mapped("attribute_value_id")) or 1
        color_count = len(self.color_ids.mapped("attribute_value_id")) or 1
        if size_count * color_count > 1000:
            raise UserError(_(
                "The size and color combination of product %(product)s would create more than 1000 variants.",
                product=self.name,
            ))

        expected = {}
        if self.size_ids:
            attribute = self.pos_config_id.agora_size_attribute_id
            if not attribute or attribute.create_variant != "always":
                raise UserError(_(
                    "Select an Odoo size attribute that creates variants instantly in POS settings."
                ))
            size_values = self.size_ids.mapped("attribute_value_id")
            if any(
                value.attribute_id != attribute for value in size_values
            ):
                raise UserError(_(
                    "Map all Agora sizes to values of the configured Odoo size attribute."
                ))
            expected[attribute.id] = size_values
        if self.color_ids:
            attribute = self.pos_config_id.agora_color_attribute_id
            if not attribute or attribute.create_variant != "always":
                raise UserError(_(
                    "Select an Odoo color attribute that creates variants instantly in POS settings."
                ))
            color_values = self.color_ids.mapped("attribute_value_id")
            if any(
                value.attribute_id != attribute for value in color_values
            ):
                raise UserError(_(
                    "Map all Agora colors to values of the configured Odoo color attribute."
                ))
            expected[attribute.id] = color_values

        managed_attribute_ids = {
            attribute.id
            for attribute in (
                self.pos_config_id.agora_size_attribute_id,
                self.pos_config_id.agora_color_attribute_id,
            ) if attribute
        }
        extra_variant_lines = template.attribute_line_ids.filtered(
            lambda line: (
                line.attribute_id.id not in managed_attribute_ids
                and line.attribute_id.create_variant != "no_variant"
                and len(line.value_ids) > 1
            )
        )
        if extra_variant_lines:
            raise UserError(_(
                "The Odoo product template has other variant attributes that Agora cannot identify."
            ))

        lines_by_attribute = {
            line.attribute_id.id: line for line in template.attribute_line_ids
        }
        AttributeLine = self.env["product.template.attribute.line"].sudo()
        for attribute_id in managed_attribute_ids - set(expected):
            line = lines_by_attribute.get(attribute_id)
            if line:
                line.unlink()
        for attribute_id, values in expected.items():
            line = lines_by_attribute.get(attribute_id)
            line_values = [(6, 0, values.ids)]
            if line:
                if set(line.value_ids.ids) != set(values.ids):
                    line.write({"value_ids": line_values})
            else:
                AttributeLine.create({
                    "product_tmpl_id": template.id,
                    "attribute_id": attribute_id,
                    "value_ids": line_values,
                })

    def _get_sync_warnings(self):
        self.ensure_one()
        warnings = []
        if self.has_sizes_or_colors:
            return self._get_variant_sync_warnings()
        if self.product_id and self.product_id.product_tmpl_id.product_variant_count != 1:
            warnings.append(_("The Odoo product has more than one variant."))
        if self.uses_sale_formats and not self.is_menu:
            if not self.product_id:
                warnings.append(_("Map or create the Odoo stock product."))
            if self.barcode_resolution in ("ambiguous", "variant"):
                warnings.append(_(
                    "Barcodes were not synchronized because there is no unique base barcode."
                ))
            if not self.tax_id or self.tax_id.mapping_status != "mapped":
                warnings.append(_("Map the Agora tax to an Odoo tax."))
            if self.agora_family_id and (
                not self.family_id or not self.family_id.pos_category_id
            ):
                warnings.append(_("Map the Agora family to a POS category."))
            for sale_format in self.format_ids.filtered(
                lambda item: item.saleable_as_main and not item.is_deleted
            ):
                warnings.extend(
                    _("%(format)s: %(warning)s", format=sale_format.name, warning=warning)
                    for warning in sale_format._get_sync_warnings()
                )
            return warnings

        if not self.product_id:
            return warnings
        if not self.tax_id or self.tax_id.mapping_status != "mapped":
            warnings.append(_("Map the Agora tax to an Odoo tax."))
        if self.agora_family_id and (
            not self.family_id or not self.family_id.pos_category_id
        ):
            warnings.append(_("Map the Agora family to a POS category."))
        if self.barcode_resolution in ("ambiguous", "variant"):
            warnings.append(_(
                "The barcode was not synchronized because it is not unique for the base product."
            ))
        if not self.saleable_as_main and not self.is_menu:
            warnings.append(_("This product cannot be sold as a main product in Agora."))
        has_any_fixed_price = any(not price.price_is_manual for price in self.price_ids)
        for price in self.price_ids:
            if price.price_is_manual:
                if has_any_fixed_price:
                    warnings.append(_(
                        "Agora pricelist %(id)s requires entering the price at the point of sale.",
                        id=price.agora_pricelist_id,
                    ))
            elif not price.pricelist_id or not price.pricelist_id.odoo_pricelist_id:
                warnings.append(_(
                    "Map Agora pricelist %(id)s to an Odoo pricelist.",
                    id=price.agora_pricelist_id,
                ))
            elif (
                not price.odoo_pricelist_item_id
                or price.odoo_pricelist_item_id.pricelist_id
                != price.pricelist_id.odoo_pricelist_id
                or price.odoo_pricelist_item_id.product_id != self.product_id
            ):
                warnings.append(_(
                    "The product price has not yet been synchronized to pricelist %(name)s.",
                    name=price.pricelist_id.name,
                ))
        return warnings

    @api.constrains(
        "family_id", "tax_id", "pos_config_id", "product_id", "product_template_id",
        "has_sizes_or_colors",
    )
    def _check_mapping_relations(self):
        for record in self:
            if record.family_id and record.family_id.pos_config_id != record.pos_config_id:
                raise ValidationError(_(
                    "The imported family must belong to the same Agora point of sale."
                ))
            if record.tax_id and record.tax_id.pos_config_id != record.pos_config_id:
                raise ValidationError(_(
                    "The imported tax must belong to the same Agora point of sale."
                ))
            if record.product_id:
                if record.product_template_id:
                    raise ValidationError(_(
                        "Map an Agora product either to one Odoo product or to an Odoo variant template, not both."
                    ))
                if record.has_sizes_or_colors:
                    raise ValidationError(_(
                        "Agora products with sizes or colors must map to an Odoo product template."
                    ))
                template = record.product_id.product_tmpl_id
                if template.product_variant_count != 1:
                    raise ValidationError(_(
                        "Only Odoo products with a single variant can be mapped."
                    ))
                if template.company_id and template.company_id != record.company_id:
                    raise ValidationError(_(
                        "The Odoo product must be shared or belong to the POS company."
                    ))
                if self.env["pos.agora.product.format"].sudo().search_count([
                    ("product_id", "=", record.product_id.id),
                ]):
                    raise ValidationError(_(
                        "An Odoo product cannot be linked to both an Agora product and a sale format."
                    ))
            if record.product_template_id:
                if not record.has_sizes_or_colors:
                    raise ValidationError(_(
                        "Only Agora products with sizes or colors can map to an Odoo variant template."
                    ))
                template = record.product_template_id
                if template.company_id and template.company_id != record.company_id:
                    raise ValidationError(_(
                        "The Odoo product template must be shared or belong to the POS company."
                    ))
                if self.env["pos.agora.product"].sudo().search_count([
                    ("product_id", "in", template.product_variant_ids.ids),
                ]):
                    raise ValidationError(_(
                        "An Odoo product template cannot be linked to an Agora product that already maps one of its variants."
                    ))
                if self.env["pos.agora.product.format"].sudo().search_count([
                    ("product_id", "in", template.product_variant_ids.ids),
                ]):
                    raise ValidationError(_(
                        "An Odoo product template cannot be linked to an Agora product when one of its variants is mapped to a sale format."
                    ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_product_import")
        ):
            raise AccessError(_(
                "Imported Agora data can only be changed by updating the import."
            ))
        result = super().write(values)
        if (
            {"product_id", "product_template_id"}.intersection(values)
            and not self.env.context.get("_agora_product_sync")
        ):
            self._sync_to_odoo()
        return result

    def unlink(self):
        """Allow deleting only imported products without an Odoo mapping."""
        if any(
            product.product_id or product.product_template_id or any(
                sale_format.product_id or sale_format.sudo().bom_ids
                for sale_format in product.format_ids
            )
            for product in self
        ):
            raise UserError(_(
                "Only Agora products and formats without an Odoo mapping can be deleted manually."
            ))

        # Price rules are generated by this integration. Remove any leftovers
        # before their imported source rows are cascade-deleted.
        price_lines = self.env["pos.agora.product.price"].sudo().search([
            ("agora_product_id", "in", self.ids),
        ])
        price_lines.mapped("odoo_pricelist_item_id").sudo().unlink()
        return super().unlink()

    @api.model
    def import_from_pos_config(self, pos_config):
        """Fetch, upsert and synchronize the product catalog for one Agora POS."""
        pos_config.ensure_one()
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Only point of sale managers can import Agora products."
            ))
        pos_config.check_access_rights("read")
        pos_config.check_access_rule("read")
        if not pos_config.sudo().is_agora:
            raise UserError(_(
                "The selected point of sale is not configured for Agora."
            ))

        pos_config = pos_config.sudo()
        base_url = (pos_config.agora_api_url or "").strip()
        token = (pos_config.agora_api_token or "").strip()
        parsed_url = urlsplit(base_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise UserError(_(
                "Enter a valid HTTP or HTTPS URL in the POS settings."
            ))
        if not token:
            raise UserError(_(
                "Enter the Agora API token in the POS settings."
            ))

        endpoint = urljoin(base_url.rstrip("/") + "/", "/api/export-master/")
        try:
            response = requests.get(
                endpoint,
                params={"filter": "Products,Menus,SaleCenters,Sizes,Colors"},
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=30,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_(
                "Timed out while querying Agora products."
            )) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_(
                "Could not query the Agora API to import products."
            )) from error

        if response.status_code != 200:
            if response.status_code in (401, 403):
                message = _(
                    "Agora rejected the API token (HTTP %(status)s).",
                    status=response.status_code,
                )
            else:
                message = _(
                    "The Agora server returned HTTP status %(status)s.",
                    status=response.status_code,
                )
            raise UserError(message)

        try:
            payload = response.json()
        except ValueError as error:
            raise UserError(_(
                "The Agora response does not contain a valid JSON document."
            )) from error

        if not isinstance(payload, dict):
            raise UserError(_(
                "The Agora response does not contain a valid master-data document."
            ))
        product_rows = payload.get("Products")
        menu_rows = payload.get("Menus", [])
        sale_center_rows = payload.get("SaleCenters", [])
        size_rows = payload.get("Sizes", [])
        color_rows = payload.get("Colors", [])
        if menu_rows is None:
            menu_rows = []
        if size_rows is None:
            size_rows = []
        if color_rows is None:
            color_rows = []
        if not isinstance(product_rows, list):
            raise UserError(_(
                "The Agora response does not contain the 'Products' list."
            ))
        if not isinstance(menu_rows, list):
            raise UserError(_(
                "The Agora response does not contain the 'Menus' list."
            ))
        if not isinstance(sale_center_rows, list):
            raise UserError(_(
                "The Agora response contains an invalid 'SaleCenters' list."
            ))
        if not isinstance(size_rows, list) or not isinstance(color_rows, list):
            raise UserError(_(
                "The Agora response contains invalid size or color lists."
            ))

        imported_at = fields.Datetime.now()
        self.env["pos.agora.product.attribute"].sudo().import_catalog(
            pos_config, size_rows, color_rows, imported_at,
        )

        sale_center_price_list_ids = {}
        for sale_center in sale_center_rows:
            if not isinstance(sale_center, dict):
                raise UserError(_(
                    "Agora returned a sale center with an invalid format."
                ))
            sale_center_id = sale_center.get("Id")
            if (
                isinstance(sale_center_id, bool)
                or not isinstance(sale_center_id, int)
                or sale_center_id <= 0
            ):
                raise UserError(_(
                    "Agora returned a sale center with an invalid ID."
                ))
            price_list_id = sale_center.get("CurrentPriceListId") or sale_center.get(
                "PriceListId"
            )
            price_list_id = self._normalize_source_id(
                price_list_id, "SaleCenters.PriceListId", sale_center_id,
                required=True,
            )
            if sale_center_id in sale_center_price_list_ids:
                raise UserError(_(
                    "Agora returned sale center ID %(id)s more than once.",
                    id=sale_center_id,
                ))
            sale_center_price_list_ids[sale_center_id] = price_list_id

        normalized_rows = []
        seen_ids = set()
        for row in product_rows:
            values, prices = self._normalize_agora_product(row)
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Agora returned product ID %(id)s more than once.",
                    id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            formats = self._normalize_agora_sale_formats(row, values, prices)
            normalized_rows.append((values, prices, formats))
        for row in menu_rows:
            values, prices = self._normalize_agora_menu(
                row, sale_center_price_list_ids
            )
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Agora returned product or menu ID %(id)s more than once.",
                    id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            normalized_rows.append((values, prices, []))

        Product = self.sudo().with_context(_agora_product_import=True)
        Price = self.env["pos.agora.product.price"].sudo().with_context(
            _agora_product_price_import=True
        )
        existing = Product.search([("pos_config_id", "=", pos_config.id)])
        existing_by_id = {product.agora_id: product for product in existing}
        Family = self.env["pos.agora.family"].sudo()
        Tax = self.env["pos.agora.tax"].sudo()
        created_count = 0
        updated_count = 0
        imported_products = Product.browse()

        for values, price_values, format_values in normalized_rows:
            product_values = dict(values)
            size_source_ids = product_values.pop("agora_size_ids")
            color_source_ids = product_values.pop("agora_color_ids")
            imported_attributes = self.env["pos.agora.product.attribute"].sudo().search([
                ("pos_config_id", "=", pos_config.id),
                ("attribute_type", "in", ["size", "color"]),
                ("agora_id", "in", size_source_ids + color_source_ids),
            ]) if size_source_ids or color_source_ids else self.env[
                "pos.agora.product.attribute"
            ]
            size_values = imported_attributes.filtered(
                lambda value: value.attribute_type == "size"
            )
            color_values = imported_attributes.filtered(
                lambda value: value.attribute_type == "color"
            )
            if len(size_values) != len(size_source_ids):
                raise UserError(_(
                    "Product %(product)s references a size that was not imported from Agora.",
                    product=values["agora_id"],
                ))
            if len(color_values) != len(color_source_ids):
                raise UserError(_(
                    "Product %(product)s references a color that was not imported from Agora.",
                    product=values["agora_id"],
                ))
            product_values.update({
                "size_ids": [(6, 0, size_values.ids)],
                "color_ids": [(6, 0, color_values.ids)],
            })
            product = existing_by_id.get(values["agora_id"])
            if values["has_sizes_or_colors"] and product and product.product_id:
                # Product and template mappings are mutually exclusive. If
                # Agora changes an article's variant mode, leave its previous
                # Odoo product untouched but release the obsolete mapping.
                product_values["product_id"] = False
            elif (
                not values["has_sizes_or_colors"]
                and product
                and product.product_template_id
            ):
                product_values["product_template_id"] = False
            product_values.update({
                "pos_config_id": pos_config.id,
                "family_id": Family.search([
                    ("pos_config_id", "=", pos_config.id),
                    ("agora_id", "=", values["agora_family_id"]),
                ], limit=1).id if values["agora_family_id"] else False,
                "tax_id": Tax.search([
                    ("pos_config_id", "=", pos_config.id),
                    ("agora_id", "=", values["agora_tax_id"]),
                ], limit=1).id,
                "last_imported_at": imported_at,
            })
            if product:
                product.write(product_values)
                updated_count += 1
            else:
                product = Product.create(product_values)
                existing_by_id[product.agora_id] = product
                created_count += 1
            imported_products |= product

            if values["uses_sale_formats"]:
                # Product prices belong to the base sale format once formats are
                # enabled. Keep old standalone rules from targeting the stock item.
                old_product_prices = product.price_ids
                old_product_prices.mapped("odoo_pricelist_item_id").sudo().unlink()
                old_product_prices.with_context(
                    _agora_product_price_import=True
                ).sudo().unlink()

                Format = self.env["pos.agora.product.format"].sudo().with_context(
                    _agora_product_format_import=True
                )
                existing_formats = {
                    sale_format.agora_sale_format_id: sale_format
                    for sale_format in product.format_ids
                }
                for source_format in format_values:
                    source_prices = source_format.pop("prices")
                    format_record = existing_formats.get(
                        source_format["agora_sale_format_id"]
                    )
                    format_values_to_write = {
                        **source_format,
                        "agora_product_id": product.id,
                        "last_imported_at": imported_at,
                    }
                    if format_record:
                        format_record.with_context(
                            _agora_product_format_import=True
                        ).write(format_values_to_write)
                    else:
                        format_record = Format.create(format_values_to_write)
                        existing_formats[format_record.agora_sale_format_id] = format_record
                    self._upsert_product_prices(
                        Price,
                        format_record,
                        source_prices,
                        imported_at,
                        pos_config,
                    )
            else:
                # Formats from earlier imports can remain after an article stops
                # exporting them. Remove only unmapped records without a BoM.
                obsolete_formats = product.format_ids.filtered(
                    lambda sale_format: (
                        not sale_format.product_id and not sale_format.sudo().bom_ids
                    )
                )
                obsolete_formats.mapped("price_ids.odoo_pricelist_item_id").sudo().unlink()
                obsolete_formats.sudo().unlink()
                self._upsert_product_prices(
                    Price, product, price_values, imported_at, pos_config
                )

        # Re-importing after mapping taxes, families or price lists also retries
        # synchronization for every mapped product in this POS.
        imported_products._sync_to_odoo()
        return {"created": created_count, "updated": updated_count}

    @api.model
    def _normalize_agora_menu(self, row, sale_center_price_list_ids):
        if not isinstance(row, dict):
            raise UserError(_("Agora returned a menu with an invalid format."))

        menu_id = row.get("Id")
        if isinstance(menu_id, bool) or not isinstance(menu_id, int) or menu_id <= 0:
            raise UserError(_("The ID of a menu returned by Agora is invalid."))

        normalized_row = dict(row)
        normalized_row["IsMenu"] = True

        raw_prices = row.get("Prices", [])
        if raw_prices is None:
            raw_prices = []
        if not isinstance(raw_prices, list):
            raise UserError(_(
                "Prices of menu %(id)s are invalid.", id=menu_id
            ))

        prices_by_list = {}
        for raw_price in raw_prices:
            if not isinstance(raw_price, dict):
                raise UserError(_(
                    "Agora returned an invalid price for menu %(id)s.", id=menu_id
                ))
            if raw_price.get("SpecialPriceListId") not in (None, ""):
                price_list_id = self._normalize_source_id(
                    raw_price.get("SpecialPriceListId"),
                    "Prices.SpecialPriceListId",
                    menu_id,
                    required=True,
                )
            elif raw_price.get("SaleCenterId") not in (None, ""):
                sale_center_id = self._normalize_source_id(
                    raw_price.get("SaleCenterId"),
                    "Prices.SaleCenterId",
                    menu_id,
                    required=True,
                )
                price_list_id = sale_center_price_list_ids.get(sale_center_id)
                if not price_list_id:
                    raise UserError(_(
                        "Menu %(menu)s has a price for sale center %(center)s, "
                        "but Agora did not return that center's price list.",
                        menu=menu_id,
                        center=sale_center_id,
                    ))
            else:
                # Keep compatibility with payloads that already use the product
                # price-list field for menu prices.
                price_list_id = self._normalize_source_id(
                    raw_price.get("PriceListId"),
                    "Prices.PriceListId",
                    menu_id,
                    required=True,
                )
            main_price = self._normalize_price(raw_price.get("MainPrice"), menu_id)
            previous_price = prices_by_list.get(price_list_id)
            if previous_price is not None:
                previous_main_price = self._normalize_price(
                    previous_price.get("MainPrice"), menu_id
                )
                if (
                    (previous_main_price is False) != (main_price is False)
                    or (
                        previous_main_price is not False
                        and previous_main_price != main_price
                    )
                ):
                    raise UserError(_(
                        "Menu %(menu)s has different prices for Agora pricelist %(pricelist)s.",
                        menu=menu_id,
                        pricelist=price_list_id,
                    ))
                continue
            prices_by_list[price_list_id] = {
                **raw_price,
                "PriceListId": price_list_id,
            }

        normalized_row["Prices"] = list(prices_by_list.values())
        return self._normalize_agora_product(normalized_row)

    @api.model
    def _upsert_product_prices(self, Price, owner, source_prices, imported_at, pos_config):
        if owner._name == "pos.agora.product":
            owner_field = "agora_product_id"
        else:
            owner_field = "agora_product_format_id"
        owner_prices = owner.price_ids
        existing_prices = {line.agora_pricelist_id: line for line in owner_prices}
        seen_price_ids = set()
        Pricelist = self.env["pos.agora.pricelist"].sudo()
        for source_price in source_prices:
            agora_pricelist_id = source_price["agora_pricelist_id"]
            seen_price_ids.add(agora_pricelist_id)
            line_values = dict(source_price)
            line_values.update({
                owner_field: owner.id,
                "last_imported_at": imported_at,
                "pricelist_id": Pricelist.search([
                    ("pos_config_id", "=", pos_config.id),
                    ("agora_id", "=", agora_pricelist_id),
                ], limit=1).id,
            })
            old_line = existing_prices.get(agora_pricelist_id)
            if old_line:
                old_line.with_context(_agora_product_price_import=True).write(line_values)
            else:
                Price.create(line_values)

        if not owner.is_deleted:
            stale_lines = owner_prices.filtered(
                lambda line: line.agora_pricelist_id not in seen_price_ids
            )
            stale_lines.mapped("odoo_pricelist_item_id").sudo().unlink()
            stale_lines.with_context(_agora_product_price_import=True).sudo().unlink()

    @api.model
    def _normalize_agora_product(self, row):
        if not isinstance(row, dict):
            raise UserError(_("Agora returned a product with an invalid format."))

        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_("The ID of a product returned by Agora is invalid."))
        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "The name of product ID %(id)s returned by Agora is invalid.",
                id=agora_id,
            ))
        agora_tax_id = self._normalize_source_id(row.get("VatId"), "VatId", agora_id, required=True)
        agora_family_id = self._normalize_source_id(
            row.get("FamilyId"), "FamilyId", agora_id, required=False
        )
        base_sale_format_id = self._normalize_source_id(
            row.get("BaseSaleFormatId"), "BaseSaleFormatId", agora_id, required=False
        )
        deletion_date = self._normalize_deletion_date(row.get("DeletionDate"), agora_id)
        plu = row.get("PLU")
        if plu in (None, ""):
            plu = False
        elif isinstance(plu, (str, int)) and not isinstance(plu, bool):
            plu = str(plu).strip() or False
        else:
            raise UserError(_("PLU of product %(id)s is invalid.", id=agora_id))

        barcode, barcode_resolution, barcode_values = self._normalize_barcodes(row, agora_id)
        size_ids = self._normalize_variant_attribute_ids(
            row.get("Sizes"), "Sizes", agora_id,
        )
        color_ids = self._normalize_variant_attribute_ids(
            row.get("Colors"), "Colors", agora_id,
        )
        has_sizes_or_colors = bool(size_ids or color_ids)
        raw_additional_formats = row.get("AdditionalSaleFormats")
        if raw_additional_formats is None:
            raw_additional_formats = []
        if not isinstance(raw_additional_formats, list):
            raise UserError(_(
                "Additional sale formats of product %(id)s are invalid.", id=agora_id
            ))
        raw_is_menu = row.get("IsMenu")
        is_menu = self._normalize_boolean(
            False if raw_is_menu is None else raw_is_menu, "IsMenu", agora_id
        )
        has_additional_formats = bool(raw_additional_formats)
        # Menus are imported as one sellable item at their base price. Their
        # composition and any format records do not become Odoo products.
        uses_sale_formats = has_additional_formats and not is_menu
        if uses_sale_formats and has_sizes_or_colors:
            raise UserError(_(
                "Agora product %(id)s cannot use sale formats together with sizes or colors.",
                id=agora_id,
            ))
        raw_saleable_as_main = row.get("SaleableAsMain")
        saleable_as_main = self._normalize_boolean(
            True if raw_saleable_as_main is None else raw_saleable_as_main,
            "SaleableAsMain",
            agora_id,
        )
        raw_is_sold_by_weight = row.get("IsSoldByWeight")
        is_sold_by_weight = self._normalize_boolean(
            False if raw_is_sold_by_weight is None else raw_is_sold_by_weight,
            "IsSoldByWeight",
            agora_id,
        )
        stock_control_mode = self._normalize_stock_control_mode(row, agora_id)

        raw_prices = row.get("Prices", [])
        if raw_prices is None:
            raw_prices = []
        if not isinstance(raw_prices, list):
            raise UserError(_(
                "Pricelist of product %(id)s is invalid.", id=agora_id
            ))
        prices = []
        seen_price_ids = set()
        for raw_price in raw_prices:
            if not isinstance(raw_price, dict):
                raise UserError(_(
                    "Agora returned an invalid price for product %(id)s.",
                    id=agora_id,
                ))
            source_pricelist_id = self._normalize_source_id(
                raw_price.get("PriceListId"), "PriceListId", agora_id, required=True
            )
            if source_pricelist_id in seen_price_ids:
                raise UserError(_(
                    "Agora returned more than one price for pricelist %(price_list)s "
                    "of product %(product)s.",
                    price_list=source_pricelist_id,
                    product=agora_id,
                ))
            seen_price_ids.add(source_pricelist_id)
            main_price = self._normalize_price(raw_price.get("MainPrice"), agora_id)
            prices.append({
                "agora_pricelist_id": source_pricelist_id,
                "main_price": main_price or 0.0,
                "price_is_manual": main_price is False,
            })

        values = {
            "agora_id": agora_id,
            "name": name.strip(),
            "plu": plu,
            "barcode": barcode,
            "barcode_resolution": barcode_resolution,
            "barcode_values_json": json.dumps(barcode_values, ensure_ascii=False),
            "agora_family_id": agora_family_id or False,
            "agora_tax_id": agora_tax_id,
            "base_sale_format_id": base_sale_format_id or False,
            "uses_sale_formats": uses_sale_formats,
            "is_menu": is_menu,
            "saleable_as_main": saleable_as_main,
            "is_sold_by_weight": is_sold_by_weight,
            "has_sizes_or_colors": has_sizes_or_colors,
            "agora_size_ids": size_ids,
            "agora_color_ids": color_ids,
            "has_additional_formats": has_additional_formats,
            "deletion_date": deletion_date,
        }
        if stock_control_mode is not None:
            values.update({
                "stock_control_mode": stock_control_mode,
                "stock_control_mode_known": True,
            })
        return values, prices

    @api.model
    def _normalize_variant_attribute_ids(self, rows, field_name, product_id):
        if rows is None:
            return []
        if not isinstance(rows, list):
            raise UserError(_(
                "%(field)s of product %(product)s is invalid.",
                field=field_name, product=product_id,
            ))
        result = []
        seen_ids = set()
        for row in rows:
            if not isinstance(row, dict):
                raise UserError(_(
                    "%(field)s of product %(product)s contains an invalid value.",
                    field=field_name, product=product_id,
                ))
            attribute_id = self._normalize_source_id(
                row.get("Id"), field_name, product_id, required=True,
            )
            if attribute_id in seen_ids:
                raise UserError(_(
                    "Product %(product)s repeats %(field)s ID %(id)s.",
                    product=product_id, field=field_name, id=attribute_id,
                ))
            seen_ids.add(attribute_id)
            result.append(attribute_id)
        return result

    @api.model
    def _normalize_agora_sale_formats(self, row, product_values, base_prices):
        if not product_values["uses_sale_formats"]:
            return []

        product_id = product_values["agora_id"]
        formats = [{
            "agora_sale_format_id": product_values["base_sale_format_id"] or product_id,
            "name": product_values["name"],
            "ratio": 1.0,
            "is_base_format": True,
            "saleable_as_main": product_values["saleable_as_main"],
            "deletion_date": False,
            "prices": base_prices,
        }]
        raw_formats = row.get("AdditionalSaleFormats")
        if raw_formats is None:
            raw_formats = []
        if not isinstance(raw_formats, list):
            raise UserError(_(
                "Additional sale formats of product %(id)s are invalid.", id=product_id
            ))

        seen_ids = {formats[0]["agora_sale_format_id"]}
        for raw_format in raw_formats:
            if not isinstance(raw_format, dict):
                raise UserError(_(
                    "Agora returned an invalid sale format for product %(id)s.",
                    id=product_id,
                ))
            sale_format_id = self._normalize_source_id(
                raw_format.get("Id"), "AdditionalSaleFormats.Id", product_id,
                required=True,
            )
            if sale_format_id in seen_ids:
                raise UserError(_(
                    "Agora returned sale format ID %(format)s more than once for product %(product)s.",
                    format=sale_format_id,
                    product=product_id,
                ))
            seen_ids.add(sale_format_id)
            name = raw_format.get("Name")
            if not isinstance(name, str) or not name.strip():
                raise UserError(_(
                    "Name of sale format %(format)s of product %(product)s is invalid.",
                    format=sale_format_id,
                    product=product_id,
                ))
            ratio = self._normalize_sale_format_ratio(
                raw_format.get("Ratio"), product_id, sale_format_id
            )
            raw_saleable_as_main = raw_format.get("SaleableAsMain")
            saleable_as_main = self._normalize_boolean(
                True if raw_saleable_as_main is None else raw_saleable_as_main,
                "AdditionalSaleFormats.SaleableAsMain",
                product_id,
            )
            deletion_date = self._normalize_deletion_date(
                raw_format.get("DeletionDate"), product_id
            )
            raw_prices = raw_format.get("Prices", [])
            if raw_prices is None:
                raw_prices = []
            if not isinstance(raw_prices, list):
                raise UserError(_(
                    "Prices of sale format %(format)s of product %(product)s are invalid.",
                    format=sale_format_id,
                    product=product_id,
                ))
            prices = []
            seen_pricelist_ids = set()
            for raw_price in raw_prices:
                if not isinstance(raw_price, dict):
                    raise UserError(_(
                        "Agora returned an invalid price for sale format %(format)s.",
                        format=sale_format_id,
                    ))
                pricelist_id = self._normalize_source_id(
                    raw_price.get("PriceListId"), "Prices.PriceListId", product_id,
                    required=True,
                )
                if pricelist_id in seen_pricelist_ids:
                    raise UserError(_(
                        "Agora returned more than one price for pricelist %(pricelist)s "
                        "of sale format %(format)s.",
                        pricelist=pricelist_id,
                        format=sale_format_id,
                    ))
                seen_pricelist_ids.add(pricelist_id)
                main_price = self._normalize_price(
                    raw_price.get("MainPrice"), product_id
                )
                prices.append({
                    "agora_pricelist_id": pricelist_id,
                    "main_price": main_price or 0.0,
                    "price_is_manual": main_price is False,
                })

            formats.append({
                "agora_sale_format_id": sale_format_id,
                "name": name.strip(),
                "ratio": ratio,
                "is_base_format": False,
                "saleable_as_main": saleable_as_main,
                "deletion_date": deletion_date,
                "prices": prices,
            })
        return formats

    @api.model
    def _normalize_sale_format_ratio(self, value, product_id, sale_format_id):
        if isinstance(value, bool):
            value = None
        try:
            ratio = float(value)
        except (TypeError, ValueError):
            ratio = None
        if ratio is None or not math.isfinite(ratio) or ratio <= 0:
            raise UserError(_(
                "Ratio of sale format %(format)s of product %(product)s is invalid.",
                format=sale_format_id,
                product=product_id,
            ))
        return ratio

    @api.model
    def _normalize_source_id(self, value, field_name, product_id, required=False):
        if value in (None, "") and not required:
            return False
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise UserError(_(
                "Field %(field)s of product %(id)s is invalid.",
                field=field_name,
                id=product_id,
            ))
        return value

    @api.model
    def _normalize_boolean(self, value, field_name, product_id):
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise UserError(_(
            "Field %(field)s of product %(id)s is invalid.",
            field=field_name,
            id=product_id,
        ))

    @api.model
    def _normalize_stock_control_mode(self, row, product_id):
        if "StockControlMode" not in row or row["StockControlMode"] in (None, ""):
            return None

        value = row["StockControlMode"]
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            if math.isfinite(value) and value.is_integer():
                return int(value)
        elif isinstance(value, str):
            try:
                numeric_value = float(value.strip())
            except ValueError:
                numeric_value = None
            if (
                numeric_value is not None
                and math.isfinite(numeric_value)
                and numeric_value.is_integer()
            ):
                return int(numeric_value)

        raise UserError(_(
            "StockControlMode field of product %(id)s is invalid.",
            id=product_id,
        ))

    @api.model
    def _normalize_barcodes(self, row, product_id):
        raw_barcodes = row.get("Barcodes") or []
        if not isinstance(raw_barcodes, list):
            raise UserError(_(
                "Barcode list of product %(id)s is invalid.",
                id=product_id,
            ))
        values = []
        scoped_values = []
        primary = row.get("Barcode")
        if primary not in (None, ""):
            if not isinstance(primary, str):
                raise UserError(_(
                    "Barcode of product %(id)s is invalid.", id=product_id
                ))
            primary = primary.strip()
            if primary:
                values.append({"value": primary, "size_id": False, "color_id": False})

        for raw_barcode in raw_barcodes:
            if not isinstance(raw_barcode, dict):
                raise UserError(_(
                    "Agora returned an invalid barcode for product %(id)s.",
                    id=product_id,
                ))
            value = raw_barcode.get("Value", raw_barcode.get("BarcodeValue"))
            if value in (None, ""):
                continue
            if not isinstance(value, str):
                raise UserError(_(
                    "A barcode of product %(id)s is invalid.", id=product_id
                ))
            value = value.strip()
            if not value:
                continue
            size_id = raw_barcode.get("SizeId")
            color_id = raw_barcode.get("ColorId")
            if size_id is False:
                size_id = None
            if color_id is False:
                color_id = None
            size_id = self._normalize_source_id(
                size_id, "Barcodes.SizeId", product_id, required=False,
            )
            color_id = self._normalize_source_id(
                color_id, "Barcodes.ColorId", product_id, required=False,
            )
            barcode_entry = {
                "value": value,
                "size_id": size_id,
                "color_id": color_id,
            }
            values.append(barcode_entry)
            if size_id or color_id:
                scoped_values.append(barcode_entry)

        base_values = list(dict.fromkeys(
            item["value"] for item in values if not item["size_id"] and not item["color_id"]
        ))
        if len(base_values) == 1:
            return base_values[0], "unique", values
        if len(base_values) > 1:
            return False, "ambiguous", values
        if scoped_values:
            return False, "variant", values
        return False, "none", values

    @api.model
    def _normalize_price(self, value, product_id):
        if value in (None, ""):
            return False
        if isinstance(value, bool):
            raise UserError(_(
                "Price of product %(id)s is invalid.", id=product_id
            ))
        try:
            price = float(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "Price of product %(id)s is invalid.", id=product_id
            )) from error
        if not math.isfinite(price) or price < 0:
            raise UserError(_(
                "Price of product %(id)s is invalid.", id=product_id
            ))
        return price

    @api.model
    def _normalize_deletion_date(self, value, product_id):
        try:
            return parse_agora_datetime(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "The archive date of product %(id)s is invalid.", id=product_id
            )) from error

    def _sync_to_odoo(self):
        ProductTemplate = self.env["product.template"].sudo()
        for record in self:
            if record.is_deleted:
                continue
            if record.has_sizes_or_colors:
                template = record.product_template_id.sudo()
                if not template:
                    continue
                record._sync_variant_template_attributes(template)
                template_values = {
                    "name": record.name,
                    "sale_ok": True,
                    "purchase_ok": True,
                    "available_in_pos": True,
                    "to_weight": False,
                }
                if record.stock_control_mode_known:
                    target_type = "product" if record.stock_controlled else "consu"
                    variant = template.product_variant_id
                    if record._can_change_product_type(variant, target_type):
                        template_values["detailed_type"] = target_type
                if record.family_id and record.family_id.pos_category_id:
                    template_values["pos_categ_id"] = record.family_id.pos_category_id.id
                else:
                    template_values["pos_categ_id"] = False
                if record.tax_id and record.tax_id.mapping_status == "mapped":
                    template_values["taxes_id"] = [(6, 0, record.tax_id.odoo_tax_id.ids)]
                template.with_context(_agora_product_sync=True).write(template_values)
                record._sync_variant_default_codes()
                record._sync_variant_barcodes()
                record._sync_price_lines(template)
                continue
            if record.uses_sale_formats and not record.is_menu:
                if record.product_id:
                    product = record.product_id.sudo()
                    template = product.product_tmpl_id
                    if template.product_variant_count == 1:
                        template_values = {
                            "name": record.name,
                            "default_code": record.plu or False,
                            "sale_ok": False,
                            "purchase_ok": True,
                            "available_in_pos": False,
                            "to_weight": False,
                            "pos_categ_id": False,
                            "taxes_id": [(5, 0, 0)],
                        }
                        if record._can_change_product_type(product, "product"):
                            template_values["detailed_type"] = "product"
                        template.with_context(_agora_product_sync=True).write(
                            template_values
                        )
                        product.with_context(_agora_product_sync=True).write({
                            "barcode": False,
                        })
                for sale_format in record.format_ids:
                    sale_format._sync_to_odoo()
                continue

            if not record.product_id or (
                not record.saleable_as_main and not record.is_menu
            ):
                continue
            product = record.product_id.sudo()
            template = product.product_tmpl_id
            if template.product_variant_count != 1:
                continue

            template_values = {
                "name": record.name,
                "default_code": record.plu or False,
                "sale_ok": True,
                "purchase_ok": True,
                "available_in_pos": True,
                "to_weight": record.is_sold_by_weight,
            }
            if record.stock_control_mode_known:
                target_type = "product" if record.stock_controlled else "consu"
                if record._can_change_product_type(product, target_type):
                    template_values["detailed_type"] = target_type
            if record.agora_family_id:
                if record.family_id and record.family_id.pos_category_id:
                    template_values["pos_categ_id"] = record.family_id.pos_category_id.id
            else:
                template_values["pos_categ_id"] = False
            if record.tax_id and record.tax_id.mapping_status == "mapped":
                template_values["taxes_id"] = [(6, 0, record.tax_id.odoo_tax_id.ids)]

            ProductTemplate.browse(template.id).with_context(
                _agora_product_sync=True
            ).write(template_values)
            if record.barcode_resolution == "unique":
                product.with_context(_agora_product_sync=True).write({
                    "barcode": record.barcode or False,
                })
            elif record.barcode_resolution == "none":
                product.with_context(_agora_product_sync=True).write({"barcode": False})

            record._sync_price_lines(product)

    def _sync_variant_default_codes(self):
        self.ensure_one()
        if not self.product_template_id or not self.plu:
            return
        size_by_value_id = {
            source_value.attribute_value_id.id: source_value.agora_id
            for source_value in self.size_ids if source_value.attribute_value_id
        }
        color_by_value_id = {
            source_value.attribute_value_id.id: source_value.agora_id
            for source_value in self.color_ids if source_value.attribute_value_id
        }
        for variant in self.product_template_id.product_variant_ids:
            value_ids = set(variant.product_template_attribute_value_ids.mapped(
                "product_attribute_value_id"
            ).ids)
            suffixes = []
            size_id = next((value_id for value_id in value_ids if value_id in size_by_value_id), None)
            color_id = next((value_id for value_id in value_ids if value_id in color_by_value_id), None)
            if size_id:
                suffixes.append("S%s" % size_by_value_id[size_id])
            if color_id:
                suffixes.append("C%s" % color_by_value_id[color_id])
            default_code = "%s-%s" % (self.plu, "-".join(suffixes)) if suffixes else self.plu
            if variant.default_code != default_code:
                variant.sudo().write({"default_code": default_code})

    def _can_change_product_type(self, product, target_type):
        self.ensure_one()
        template = product.product_tmpl_id
        if template.detailed_type == target_type:
            return True

        variants = template.with_context(active_test=False).product_variant_ids
        move_lines = self.env["stock.move.line"].sudo().search_count([
            ("product_id", "in", variants.ids),
            ("state", "in", ["done", "partially_available", "assigned"]),
        ])
        if move_lines:
            return False
        if target_type != "product":
            if template.nbr_reordering_rules:
                return False
            if any(
                variant.type == "product"
                and not float_is_zero(
                    variant.qty_available,
                    precision_rounding=variant.uom_id.rounding,
                )
                for variant in variants
            ):
                return False
        return True

    def _sync_price_lines(self, product, price_lines=None):
        PricelistItem = self.env["product.pricelist.item"].sudo()
        is_template = product._name == "product.template"
        price_product = product.product_variant_id if is_template else product
        for line in price_lines if price_lines is not None else self.price_ids:
            mapped_pricelist = line.pricelist_id.odoo_pricelist_id
            if line.price_is_manual or not mapped_pricelist:
                line._remove_odoo_pricelist_item()
                continue
            if not self.tax_id or self.tax_id.mapping_status != "mapped":
                continue

            taxes = self.tax_id.odoo_tax_id | self.tax_id.odoo_surcharge_tax_id
            fixed_price = line._get_odoo_fixed_price(
                price_product, taxes, mapped_pricelist.currency_id,
            )
            item_values = {
                "pricelist_id": mapped_pricelist.id,
                "applied_on": "1_product" if is_template else "0_product_variant",
                "product_id": False if is_template else product.id,
                "product_tmpl_id": product.id if is_template else False,
                "compute_price": "fixed",
                "fixed_price": fixed_price,
                "min_quantity": 0,
            }
            item = line.odoo_pricelist_item_id.sudo()
            if item:
                item.write(item_values)
            else:
                item = PricelistItem.create(item_values)
                line.with_context(_agora_product_price_import=True).sudo().write({
                    "odoo_pricelist_item_id": item.id,
                })

    def action_create_odoo_product(self):
        self.ensure_one()
        self._check_manager_access()
        if self.is_deleted:
            raise UserError(_("Products cannot be created for products archived in Agora."))
        if self.has_sizes_or_colors and self.is_menu:
            raise UserError(_("Agora menus cannot use product sizes or colors."))
        if (
            not self.is_menu
            and not self.uses_sale_formats
            and not self.saleable_as_main
        ):
            raise UserError(_("This product cannot be created as a simple POS product."))
        if not self.tax_id or self.tax_id.mapping_status != "mapped":
            raise UserError(_(
                "Before creating the product, map the Agora tax to an Odoo tax "
                "and check the tax rates."
            ))
        if self.agora_family_id and (
            not self.family_id or not self.family_id.pos_category_id
        ):
            raise UserError(_(
                "Before creating the product, map the Agora family to a POS category."
            ))

        if self.has_sizes_or_colors and not self.product_template_id:
            template_values = {
                "name": self.name,
                "detailed_type": "product" if self.stock_controlled else "consu",
                "sale_ok": True,
                "purchase_ok": True,
                "available_in_pos": True,
                "to_weight": False,
                "list_price": 0.0,
                "company_id": False,
                "taxes_id": [(6, 0, self.tax_id.odoo_tax_id.ids)],
            }
            if self.family_id and self.family_id.pos_category_id:
                template_values["pos_categ_id"] = self.family_id.pos_category_id.id
            template = self.env["product.template"].sudo().with_company(
                self.company_id
            ).create(template_values)
            self.write({"product_template_id": template.id})
            product = template.product_variant_id
            action = {
                "type": "ir.actions.act_window",
                "name": _("Odoo Product Variants"),
                "res_model": "product.template",
                "res_id": template.id,
                "view_mode": "form",
                "target": "current",
            }
            return action

        if not self.product_id:
            if self.uses_sale_formats and not self.is_menu:
                template_values = {
                    "name": self.name,
                    "default_code": self.plu or False,
                    "detailed_type": "product",
                    "sale_ok": False,
                    "purchase_ok": True,
                    "available_in_pos": False,
                    "to_weight": False,
                    "list_price": 0.0,
                    "company_id": False,
                    "taxes_id": [(5, 0, 0)],
                }
            else:
                template_values = {
                    "name": self.name,
                    "default_code": self.plu or False,
                    "detailed_type": "product" if self.stock_controlled else "consu",
                    "sale_ok": True,
                    "purchase_ok": True,
                    "available_in_pos": True,
                    "to_weight": self.is_sold_by_weight,
                    "list_price": 0.0,
                    # Products are shared so generated rules also work with shared
                    # Odoo pricelists (whose company_id is empty).
                    "company_id": False,
                    "taxes_id": [(6, 0, self.tax_id.odoo_tax_id.ids)],
                }
                if self.family_id and self.family_id.pos_category_id:
                    template_values["pos_categ_id"] = self.family_id.pos_category_id.id
                if self.barcode_resolution == "unique":
                    template_values["barcode"] = self.barcode or False
            template = self.env["product.template"].sudo().with_company(
                self.company_id
            ).create(template_values)
            self.with_context(_agora_product_sync=True).write({
                "product_id": template.product_variant_id.id,
            })

        if self.uses_sale_formats and not self.is_menu:
            for sale_format in self.format_ids.filtered(
                lambda item: item.saleable_as_main and not item.is_deleted
            ):
                sale_format.action_create_odoo_product()
        self._sync_to_odoo()
        product = self.product_id

        return {
            "type": "ir.actions.act_window",
            "name": _("Odoo Product"),
            "res_model": "product.product",
            "res_id": product.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_sync_to_odoo(self):
        self._check_manager_access()
        if any(not record._has_odoo_mapping() for record in self):
            raise UserError(_("Map the products to Odoo products first."))
        self._sync_to_odoo()

        pending = []
        for record in self:
            warnings = record._get_sync_warnings()
            if record.is_deleted:
                warnings.append(_(
                    "The product is archived in Agora and was not synchronized."
                ))
            if warnings:
                pending.append(_(
                    "%(name)s: %(warnings)s",
                    name=record.display_name,
                    warnings="; ".join(warnings),
                ))

        if pending:
            title = _("Synchronization Completed with Warnings")
            message = "\n".join(pending)
            notification_type = "warning"
            sticky = True
        else:
            title = _("Synchronization Complete")
            message = _("The selected products were synchronized with Odoo successfully.")
            notification_type = "success"
            sticky = False
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": title,
                "message": message,
                "type": notification_type,
                "sticky": sticky,
            },
        }

    def _get_products_for_bulk_action(self):
        self._check_manager_access()
        configs = self.mapped("pos_config_id")
        if len(configs) > 1:
            raise UserError(_("Bulk product actions can only run for one Agora point of sale."))
        config = configs[:1]
        if not config:
            config_id = self.env.context.get("default_pos_config_id")
            config = self.env["pos.config"].browse(config_id).exists() if config_id else config
        if not config or not config.is_agora:
            raise UserError(_("Open the product mapping for an Agora point of sale first."))
        return self.search([("pos_config_id", "=", config.id)])

    def _bulk_product_action_notification(self, title, summary, issues):
        shown_issues = issues[:10]
        message = summary
        if shown_issues:
            message += "\n" + "\n".join(shown_issues)
        if len(issues) > len(shown_issues):
            message += "\n" + _(
                "And %(count)s more issues; review the mapping list for details.",
                count=len(issues) - len(shown_issues),
            )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": title,
                "message": message,
                "type": "warning" if issues else "success",
                "sticky": bool(issues),
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }

    def action_create_missing_odoo_products(self):
        records = self._get_products_for_bulk_action()
        candidates = records.filtered(
            lambda record: record.needs_odoo_product_creation
        )
        skipped = len(records) - len(candidates)
        created = 0
        failed = 0
        issues = []
        for record in candidates:
            try:
                with self.env.cr.savepoint():
                    record.action_create_odoo_product()
                    warnings = record._get_sync_warnings()
                created += 1
                if warnings:
                    issues.append("%s: %s" % (record.display_name, "; ".join(warnings)))
            except Exception as error:
                failed += 1
                issues.append("%s: %s" % (record.display_name, error))
        if skipped:
            issues.insert(0, _("Skipped %(count)s existing, archived, or unsupported products.", count=skipped))
        return self._bulk_product_action_notification(
            _("Bulk Product Creation Complete"),
            _("Created %(created)s Odoo products; %(failed)s failed.",
              created=created, failed=failed),
            issues,
        )

    def action_sync_all_to_odoo(self):
        records = self._get_products_for_bulk_action()
        candidates = records.filtered(
            lambda record: record._has_odoo_mapping() or record.uses_sale_formats
        )
        skipped = len(records) - len(candidates)
        processed = 0
        issues = []
        for record in candidates:
            try:
                with self.env.cr.savepoint():
                    record._sync_to_odoo()
                    warnings = record._get_sync_warnings()
                processed += 1
                if record.is_deleted:
                    warnings.append(_("The product is archived in Agora and was not synchronized."))
                if warnings:
                    issues.append("%s: %s" % (record.display_name, "; ".join(warnings)))
            except Exception as error:
                issues.append("%s: %s" % (record.display_name, error))
        if skipped:
            issues.insert(0, _("Skipped %(count)s products without an Odoo mapping.", count=skipped))
        return self._bulk_product_action_notification(
            _("Bulk Product Synchronization Complete"),
            _("Processed %(processed)s mapped products.", processed=processed),
            issues,
        )

    def _check_manager_access(self):
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Only point of sale managers can synchronize Agora products."
            ))


class PosAgoraProductFormat(models.Model):
    _name = "pos.agora.product.format"
    _description = "Imported Agora Product Sale Format"
    _order = "agora_product_id, is_base_format desc, agora_sale_format_id"
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "agora_product_id",
        "agora_sale_format_id",
        "name",
        "ratio",
        "is_base_format",
        "saleable_as_main",
        "deletion_date",
        "last_imported_at",
    }

    agora_product_id = fields.Many2one(
        "pos.agora.product",
        string="Agora Product",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
    )
    pos_config_id = fields.Many2one(
        related="agora_product_id.pos_config_id",
        store=True,
        readonly=True,
        index=True,
    )
    company_id = fields.Many2one(
        related="agora_product_id.company_id",
        store=True,
        readonly=True,
        index=True,
    )
    agora_sale_format_id = fields.Integer(
        string="Agora Sale Format ID",
        required=True,
        readonly=True,
        group_operator=False,
    )
    name = fields.Char(string="Format Name in Agora", required=True, readonly=True)
    ratio = fields.Float(
        string="Ratio",
        digits=(16, 6),
        required=True,
        readonly=True,
        group_operator=False,
    )
    is_base_format = fields.Boolean(string="Base Format", readonly=True)
    saleable_as_main = fields.Boolean(
        string="Sold as a Main Product in Agora",
        readonly=True,
        default=True,
    )
    deletion_date = fields.Datetime(string="Archive Date in Agora", readonly=True)
    is_deleted = fields.Boolean(
        string="Archived in Agora",
        compute="_compute_is_deleted",
        store=True,
    )
    last_imported_at = fields.Datetime(string="Last Import", readonly=True, copy=False)
    product_id = fields.Many2one(
        "product.product",
        string="Odoo Format Product",
        ondelete="set null",
        domain="[('product_tmpl_id.company_id', 'in', [False, company_id]) ]",
        help="The consumable Odoo product sold for this Agora format.",
    )
    price_ids = fields.One2many(
        "pos.agora.product.price",
        "agora_product_format_id",
        string="Agora Prices",
        readonly=True,
    )
    bom_ids = fields.One2many(
        "mrp.bom",
        "agora_product_format_id",
        string="Kit BoM",
        readonly=True,
    )
    mapping_status = fields.Selection(
        [
            ("not_saleable", _("Not Sold as a Main Product")),
            ("unmapped", _("Pending Mapping")),
            ("pending", _("Synchronization Pending")),
            ("mapped", _("Synchronized")),
            ("deleted", _("Archived in Agora")),
        ],
        string="Mapping Status",
        compute="_compute_mapping_status",
        store=True,
    )
    sync_warnings = fields.Text(
        string="Synchronization Warnings",
        compute="_compute_mapping_status",
        store=True,
    )

    _sql_constraints = [
        (
            "pos_agora_sale_format_unique",
            "unique(agora_product_id, agora_sale_format_id)",
            _("This Agora sale format already exists for this product."),
        ),
        (
            "pos_agora_sale_format_id_positive",
            "check(agora_sale_format_id > 0)",
            _("An Agora sale format ID must be greater than zero."),
        ),
        (
            "pos_agora_sale_format_ratio_positive",
            "check(ratio > 0)",
            _("The sale format ratio must be greater than zero."),
        ),
        (
            "pos_agora_sale_format_product_unique",
            "unique(product_id)",
            _("An Odoo product cannot be linked to more than one Agora sale format."),
        ),
    ]

    @api.depends("deletion_date", "agora_product_id.deletion_date")
    def _compute_is_deleted(self):
        for sale_format in self:
            sale_format.is_deleted = bool(
                sale_format.deletion_date or sale_format.agora_product_id.is_deleted
            )

    @api.depends(
        "product_id",
        "product_id.product_tmpl_id.product_variant_count",
        "agora_product_id.product_id",
        "agora_product_id.tax_id.mapping_status",
        "agora_product_id.family_id.pos_category_id",
        "saleable_as_main",
        "is_deleted",
        "ratio",
        "price_ids",
        "price_ids.mapping_status",
        "bom_ids",
        "bom_ids.active",
        "bom_ids.product_id",
        "bom_ids.bom_line_ids.product_id",
        "bom_ids.bom_line_ids.product_qty",
    )
    def _compute_mapping_status(self):
        for sale_format in self:
            warnings = sale_format._get_sync_warnings()
            sale_format.sync_warnings = "\n".join(warnings)
            if sale_format.is_deleted:
                sale_format.mapping_status = "deleted"
            elif not sale_format.saleable_as_main:
                sale_format.mapping_status = "not_saleable"
            elif not sale_format.product_id:
                sale_format.mapping_status = "unmapped"
            elif warnings:
                sale_format.mapping_status = "pending"
            else:
                sale_format.mapping_status = "mapped"

    def _get_sync_warnings(self):
        self.ensure_one()
        warnings = []
        if self.is_deleted or not self.saleable_as_main:
            return warnings
        parent = self.agora_product_id
        if not parent.product_id:
            warnings.append(_("Map or create the Odoo stock product first."))
        if not self.product_id:
            warnings.append(_("Map or create the Odoo product for this format."))
            return warnings
        if self.product_id.product_tmpl_id.product_variant_count != 1:
            warnings.append(_("The Odoo format product has more than one variant."))
        if parent.product_id and self.product_id == parent.product_id:
            warnings.append(_(
                "The format product must be different from the Odoo stock product."
            ))
        boms = self.sudo().bom_ids
        if parent.product_id and self.product_id and not boms.filtered(
            lambda bom: (
                bom.active
                and bom.type == "phantom"
                and bom.product_id == self.product_id
                and len(bom.bom_line_ids) == 1
                and bom.bom_line_ids.product_id == parent.product_id
                and abs(bom.bom_line_ids.product_qty - self.ratio) < 0.000001
            )
        ):
            warnings.append(_("The format Kit BoM is missing or out of date."))
        for line in self.price_ids:
            if line.price_is_manual:
                if any(not price.price_is_manual for price in self.price_ids):
                    warnings.append(_(
                        "Agora pricelist %(id)s requires entering the price at the point of sale.",
                        id=line.agora_pricelist_id,
                    ))
            elif not line.pricelist_id or not line.pricelist_id.odoo_pricelist_id:
                warnings.append(_(
                    "Map Agora pricelist %(id)s to an Odoo pricelist.",
                    id=line.agora_pricelist_id,
                ))
            elif (
                not line.odoo_pricelist_item_id
                or line.odoo_pricelist_item_id.pricelist_id
                != line.pricelist_id.odoo_pricelist_id
                or line.odoo_pricelist_item_id.product_id != self.product_id
            ):
                warnings.append(_(
                    "The format price has not yet been synchronized to pricelist %(name)s.",
                    name=line.pricelist_id.name,
                ))
        return warnings

    @api.constrains("product_id", "agora_product_id")
    def _check_mapping_relations(self):
        for sale_format in self:
            if not sale_format.product_id:
                continue
            template = sale_format.product_id.product_tmpl_id
            if template.product_variant_count != 1:
                raise ValidationError(_(
                    "Only Odoo products with a single variant can be mapped to a format."
                ))
            if sale_format.product_id == sale_format.agora_product_id.product_id:
                raise ValidationError(_(
                    "The format product must be different from the Odoo stock product."
                ))
            if self.env["pos.agora.product"].sudo().search_count([
                ("product_id", "=", sale_format.product_id.id),
            ]):
                raise ValidationError(_(
                    "An Odoo product cannot be linked to both an Agora product and a sale format."
                ))
            if template.company_id and template.company_id != sale_format.company_id:
                raise ValidationError(_(
                    "The Odoo format product must be shared or belong to the POS company."
                ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_product_format_import")
        ):
            raise AccessError(_(
                "Imported Agora formats can only be changed by updating the import."
            ))
        result = super().write(values)
        if "product_id" in values and not self.env.context.get(
            "_agora_product_format_sync"
        ):
            self.mapped("agora_product_id")._sync_to_odoo()
        return result

    def _sync_to_odoo(self):
        Template = self.env["product.template"].sudo()
        for sale_format in self:
            parent = sale_format.agora_product_id
            if (
                not sale_format.saleable_as_main
                or sale_format.is_deleted
                or parent.is_menu
                or parent.has_sizes_or_colors
            ):
                continue
            product = sale_format.product_id.sudo()
            if not product or product.product_tmpl_id.product_variant_count != 1:
                continue

            template_values = {
                "name": parent.name if sale_format.is_base_format else sale_format.name,
                "default_code": (
                    parent.plu or False
                    if sale_format.is_base_format
                    else "%s-%s" % (parent.plu, sale_format.agora_sale_format_id)
                    if parent.plu
                    else str(sale_format.agora_sale_format_id)
                ),
                "sale_ok": True,
                "purchase_ok": False,
                "available_in_pos": True,
                "to_weight": False,
                "list_price": 0.0,
            }
            if parent._can_change_product_type(product, "consu"):
                template_values["detailed_type"] = "consu"
            if parent.family_id and parent.family_id.pos_category_id:
                template_values["pos_categ_id"] = parent.family_id.pos_category_id.id
            else:
                template_values["pos_categ_id"] = False
            if parent.tax_id and parent.tax_id.mapping_status == "mapped":
                template_values["taxes_id"] = [(6, 0, parent.tax_id.odoo_tax_id.ids)]

            Template.browse(product.product_tmpl_id.id).with_context(
                _agora_product_sync=True
            ).write(template_values)
            if sale_format.is_base_format and parent.barcode_resolution == "unique":
                product.with_context(_agora_product_sync=True).write({
                    "barcode": parent.barcode or False,
                })
            elif sale_format.is_base_format and parent.barcode_resolution == "none":
                product.with_context(_agora_product_sync=True).write({"barcode": False})

            parent._sync_price_lines(product, price_lines=sale_format.price_ids)
            sale_format._sync_kit_bom()

    def _sync_kit_bom(self):
        self.ensure_one()
        parent = self.agora_product_id
        if (
            not self.saleable_as_main
            or self.is_deleted
            or not self.product_id
            or not parent.product_id
            or self.product_id == parent.product_id
        ):
            return
        if (
            self.product_id.product_tmpl_id.product_variant_count != 1
            or parent.product_id.product_tmpl_id.product_variant_count != 1
        ):
            return

        bom = self.sudo().bom_ids[:1]
        bom_values = {
            "product_tmpl_id": self.product_id.product_tmpl_id.id,
            "product_id": self.product_id.id,
            "product_qty": 1.0,
            "product_uom_id": self.product_id.uom_id.id,
            "type": "phantom",
            "active": True,
            "company_id": self.product_id.company_id.id or False,
            "code": "AGORA-%s-%s" % (
                parent.agora_id,
                self.agora_sale_format_id,
            ),
        }
        if bom:
            bom.write(bom_values)
            bom.bom_line_ids.unlink()
        else:
            bom_values["agora_product_format_id"] = self.id
            bom = self.env["mrp.bom"].sudo().create(bom_values)
        self.env["mrp.bom.line"].sudo().create({
            "bom_id": bom.id,
            "product_id": parent.product_id.id,
            "product_qty": self.ratio,
            "product_uom_id": parent.product_id.uom_id.id,
        })

    def action_create_odoo_product(self):
        self.ensure_one()
        self.agora_product_id._check_manager_access()
        parent = self.agora_product_id
        if self.is_deleted or parent.is_deleted:
            raise UserError(_("Products cannot be created for formats archived in Agora."))
        if not self.saleable_as_main:
            raise UserError(_("This Agora format cannot be sold as a main product."))
        if not parent.product_id:
            raise UserError(_("Create or map the Odoo stock product first."))
        if not parent.tax_id or parent.tax_id.mapping_status != "mapped":
            raise UserError(_(
                "Before creating the product, map the Agora tax to an Odoo tax "
                "and check the tax rates."
            ))
        if parent.agora_family_id and (
            not parent.family_id or not parent.family_id.pos_category_id
        ):
            raise UserError(_(
                "Before creating the product, map the Agora family to a POS category."
            ))
        if not self.product_id:
            name = parent.name if self.is_base_format else self.name
            if self.is_base_format:
                default_code = parent.plu or False
            elif parent.plu:
                default_code = "%s-%s" % (parent.plu, self.agora_sale_format_id)
            else:
                default_code = str(self.agora_sale_format_id)
            template_values = {
                "name": name,
                "default_code": default_code,
                "detailed_type": "consu",
                "sale_ok": True,
                "purchase_ok": False,
                "available_in_pos": True,
                "to_weight": False,
                "list_price": 0.0,
                "company_id": False,
                "taxes_id": [(6, 0, parent.tax_id.odoo_tax_id.ids)],
            }
            if parent.family_id and parent.family_id.pos_category_id:
                template_values["pos_categ_id"] = parent.family_id.pos_category_id.id
            if self.is_base_format and parent.barcode_resolution == "unique":
                template_values["barcode"] = parent.barcode or False
            template = self.env["product.template"].sudo().with_company(
                parent.company_id
            ).create(template_values)
            self.with_context(_agora_product_format_sync=True).write({
                "product_id": template.product_variant_id.id,
            })
        self._sync_to_odoo()
        return {
            "type": "ir.actions.act_window",
            "name": _("Odoo Format Product"),
            "res_model": "product.product",
            "res_id": self.product_id.id,
            "view_mode": "form",
            "target": "current",
        }


class MrpBom(models.Model):
    _inherit = "mrp.bom"

    agora_product_format_id = fields.Many2one(
        "pos.agora.product.format",
        string="Agora Sale Format",
        index=True,
        ondelete="set null",
        copy=False,
    )


class PosAgoraProductPrice(models.Model):
    _name = "pos.agora.product.price"
    _description = "Imported Agora Product Price"
    _order = "agora_pricelist_id"

    _AGORA_DATA_FIELDS = {
        "agora_product_id",
        "agora_product_format_id",
        "agora_pricelist_id",
        "pricelist_id",
        "main_price",
        "price_is_manual",
        "last_imported_at",
    }

    agora_product_id = fields.Many2one(
        "pos.agora.product",
        string="Imported Agora Product",
        index=True,
        ondelete="cascade",
        readonly=True,
    )
    agora_product_format_id = fields.Many2one(
        "pos.agora.product.format",
        string="Imported Agora Sale Format",
        index=True,
        ondelete="cascade",
        readonly=True,
    )
    pos_config_id = fields.Many2one(
        "pos.config",
        string="Agora Point of Sale",
        compute="_compute_pos_config_id",
        store=True,
        readonly=True,
        index=True,
    )
    agora_pricelist_id = fields.Integer(
        string="Agora Pricelist ID",
        required=True,
        readonly=True,
        group_operator=False,
    )
    pricelist_id = fields.Many2one(
        "pos.agora.pricelist",
        string="Imported Agora Pricelist",
        readonly=True,
        ondelete="set null",
        domain="[('pos_config_id', '=', pos_config_id)]",
    )
    odoo_pricelist_id = fields.Many2one(
        related="pricelist_id.odoo_pricelist_id",
        string="Odoo Pricelist",
        readonly=True,
    )
    main_price = fields.Float(
        string="Main Price in Agora",
        digits=(16, 6),
        readonly=True,
        group_operator=False,
    )
    price_is_manual = fields.Boolean(
        string="Manual Price in Agora",
        readonly=True,
    )
    odoo_pricelist_item_id = fields.Many2one(
        "product.pricelist.item",
        string="Odoo Pricelist Rule",
        readonly=True,
        ondelete="set null",
        copy=False,
    )
    mapping_status = fields.Selection(
        [
            ("manual", _("Manual Price in Agora")),
            ("unmapped", _("Pricelist Mapping Pending")),
            ("pending", _("Synchronization Pending")),
            ("mapped", _("Mapped")),
        ],
        string="Mapping Status",
        compute="_compute_mapping_status",
        store=True,
    )
    last_imported_at = fields.Datetime(
        string="Last Import",
        readonly=True,
        copy=False,
    )

    _sql_constraints = [
        (
            "pos_agora_product_price_unique",
            "unique(agora_product_id, agora_pricelist_id)",
            _("This product already has an imported price for this Agora pricelist."),
        ),
        (
            "pos_agora_product_format_price_unique",
            "unique(agora_product_format_id, agora_pricelist_id)",
            _("This format already has an imported price for this Agora pricelist."),
        ),
        (
            "pos_agora_product_price_owner_check",
            "check((agora_product_id IS NOT NULL) <> (agora_product_format_id IS NOT NULL))",
            _("An imported price must belong to one product or one sale format."),
        ),
        (
            "pos_agora_product_price_id_positive",
            "check(agora_pricelist_id > 0)",
            _("An Agora pricelist ID must be greater than zero."),
        ),
        (
            "pos_agora_product_price_item_unique",
            "unique(odoo_pricelist_item_id)",
            _("An Odoo pricelist rule cannot be shared between imported prices."),
        ),
    ]

    @api.depends(
        "agora_product_id.pos_config_id",
        "agora_product_format_id.pos_config_id",
    )
    def _compute_pos_config_id(self):
        for line in self:
            line.pos_config_id = (
                line.agora_product_id.pos_config_id
                or line.agora_product_format_id.pos_config_id
            )

    def _get_target_product(self):
        self.ensure_one()
        if self.agora_product_format_id:
            return self.agora_product_format_id.product_id
        if self.agora_product_id.product_template_id:
            return self.agora_product_id.product_template_id.product_variant_id
        return self.agora_product_id.product_id

    def _odoo_rule_matches_target(self):
        self.ensure_one()
        item = self.odoo_pricelist_item_id
        if not item:
            return False
        if self.agora_product_id and self.agora_product_id.product_template_id:
            return (
                item.applied_on == "1_product"
                and item.product_tmpl_id == self.agora_product_id.product_template_id
            )
        target = self._get_target_product()
        return item.applied_on == "0_product_variant" and item.product_id == target

    def _get_source_product_name(self):
        self.ensure_one()
        if self.agora_product_format_id:
            return self.agora_product_format_id.name
        return self.agora_product_id.name

    @api.depends(
        "price_is_manual",
        "pricelist_id",
        "pricelist_id.odoo_pricelist_id",
        "odoo_pricelist_item_id",
        "odoo_pricelist_item_id.pricelist_id",
        "odoo_pricelist_item_id.product_id",
        "odoo_pricelist_item_id.product_tmpl_id",
        "odoo_pricelist_item_id.applied_on",
        "agora_product_id.product_id",
        "agora_product_id.product_template_id",
        "agora_product_format_id.product_id",
    )
    def _compute_mapping_status(self):
        for line in self:
            if line.price_is_manual:
                line.mapping_status = "manual"
            elif not line.pricelist_id or not line.pricelist_id.odoo_pricelist_id:
                line.mapping_status = "unmapped"
            elif (
                not line.odoo_pricelist_item_id
                or line.odoo_pricelist_item_id.pricelist_id
                != line.pricelist_id.odoo_pricelist_id
                or not line._odoo_rule_matches_target()
            ):
                line.mapping_status = "pending"
            else:
                line.mapping_status = "mapped"

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_product_price_import")
        ):
            raise AccessError(_(
                "Imported Agora prices can only be changed by updating the import."
            ))
        return super().write(values)

    def _get_odoo_fixed_price(self, product, taxes, currency):
        self.ensure_one()
        source_price = self.main_price
        if source_price == 0.0:
            return 0.0
        if not taxes:
            return source_price
        target_total = "total_included" if self.pricelist_id.vat_included else "total_excluded"
        Tax = taxes.sudo().with_context(round_base=False)

        def tax_value(price):
            result = Tax.compute_all(
                price,
                currency=currency,
                quantity=1.0,
                product=product,
            )
            return result[target_total]

        low = 0.0
        high = max(source_price, 1.0)
        for _attempt in range(32):
            if tax_value(high) >= source_price:
                break
            high *= 2
        else:
            raise UserError(_(
                "Could not convert the price of product %(product)s to pricelist %(pricelist)s.",
                product=self._get_source_product_name(),
                pricelist=self.pricelist_id.name,
            ))

        for _iteration in range(64):
            middle = (low + high) / 2
            if tax_value(middle) < source_price:
                low = middle
            else:
                high = middle
        return (low + high) / 2

    def _remove_odoo_pricelist_item(self):
        self.ensure_one()
        item = self.odoo_pricelist_item_id.sudo()
        if item:
            item.unlink()
        if self.odoo_pricelist_item_id:
            self.with_context(_agora_product_price_import=True).sudo().write({
                "odoo_pricelist_item_id": False,
            })
