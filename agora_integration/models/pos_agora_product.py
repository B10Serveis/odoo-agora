import json
import math
from urllib.parse import urljoin, urlsplit

import requests

from ..utils import parse_agora_datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosAgoraProduct(models.Model):
    _name = "pos.agora.product"
    _description = "Article importat d'Àgora"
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
        "is_menu",
        "saleable_as_main",
        "is_sold_by_weight",
        "stock_control_mode",
        "stock_control_mode_known",
        "stock_controlled",
        "has_sizes_or_colors",
        "has_additional_formats",
        "deletion_date",
        "last_imported_at",
        "price_ids",
    }

    pos_config_id = fields.Many2one(
        "pos.config",
        string="Punt de venda Àgora",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        domain=[("is_agora", "=", True)],
    )
    company_id = fields.Many2one(
        related="pos_config_id.company_id",
        string="Empresa",
        store=True,
        readonly=True,
        index=True,
    )
    agora_id = fields.Integer(
        string="ID d'Àgora",
        required=True,
        readonly=True,
        group_operator=False,
    )
    name = fields.Char(string="Nom a Àgora", required=True, readonly=True)
    plu = fields.Char(string="PLU d'Àgora", readonly=True)
    barcode = fields.Char(string="Codi de barres d'Àgora", readonly=True)
    barcode_resolution = fields.Selection(
        [
            ("none", "Sense codi de barres base"),
            ("unique", "Codi de barres base únic"),
            ("ambiguous", "Més d'un codi de barres base"),
            ("variant", "Codis associats a talles o colors"),
        ],
        string="Estat dels codis de barres",
        readonly=True,
    )
    barcode_values_json = fields.Text(string="Codis de barres rebuts", readonly=True)
    agora_family_id = fields.Integer(
        string="ID de família a Àgora",
        readonly=True,
        group_operator=False,
    )
    family_id = fields.Many2one(
        "pos.agora.family",
        string="Família importada d'Àgora",
        readonly=True,
        ondelete="set null",
        domain="[('pos_config_id', '=', pos_config_id)]",
    )
    agora_tax_id = fields.Integer(
        string="ID d'impost a Àgora",
        required=True,
        readonly=True,
        group_operator=False,
    )
    tax_id = fields.Many2one(
        "pos.agora.tax",
        string="Impost importat d'Àgora",
        readonly=True,
        ondelete="set null",
        domain="[('pos_config_id', '=', pos_config_id)]",
    )
    base_sale_format_id = fields.Integer(
        string="ID del format base a Àgora",
        readonly=True,
        group_operator=False,
    )
    is_menu = fields.Boolean(string="És un menú a Àgora", readonly=True)
    saleable_as_main = fields.Boolean(
        string="Es ven com a article principal a Àgora",
        readonly=True,
        default=True,
    )
    is_sold_by_weight = fields.Boolean(
        string="Es ven al pes a Àgora",
        readonly=True,
    )
    stock_control_mode = fields.Integer(
        string="StockControlMode a Àgora",
        readonly=True,
    )
    stock_control_mode_known = fields.Boolean(
        string="Mode de control d'estoc importat",
        readonly=True,
        default=False,
    )
    stock_controlled = fields.Boolean(
        string="Controla l'estoc a Àgora",
        compute="_compute_stock_controlled",
        store=True,
    )
    has_sizes_or_colors = fields.Boolean(
        string="Té talles o colors a Àgora",
        readonly=True,
    )
    has_additional_formats = fields.Boolean(
        string="Té formats addicionals a Àgora",
        readonly=True,
    )
    deletion_date = fields.Datetime(string="Data de baixa a Àgora", readonly=True)
    is_deleted = fields.Boolean(
        string="De baixa a Àgora",
        compute="_compute_is_deleted",
        store=True,
    )
    last_imported_at = fields.Datetime(
        string="Última importació",
        readonly=True,
        copy=False,
    )
    price_ids = fields.One2many(
        "pos.agora.product.price",
        "agora_product_id",
        string="Preus d'Àgora",
        readonly=True,
    )
    product_id = fields.Many2one(
        "product.product",
        string="Producte d'Odoo",
        ondelete="set null",
        domain="[('product_tmpl_id.company_id', 'in', [False, company_id]) ]",
        help="Un producte d'Odoo només es pot vincular a un article importat d'Àgora.",
    )
    mapping_status = fields.Selection(
        [
            ("unmapped", "Pendent de mapar"),
            ("pending", "Sincronització pendent"),
            ("mapped", "Sincronitzat"),
            ("deleted", "Donat de baixa a Àgora"),
        ],
        string="Estat del mapping",
        compute="_compute_mapping_status",
        store=True,
    )
    sync_warnings = fields.Text(
        string="Avisos de sincronització",
        compute="_compute_mapping_status",
        store=True,
    )

    _sql_constraints = [
        (
            "pos_agora_product_id_unique",
            "unique(pos_config_id, agora_id)",
            "Aquest article d'Àgora ja existeix per a aquest punt de venda.",
        ),
        (
            "pos_agora_product_id_positive",
            "check(agora_id > 0)",
            "L'ID d'un article d'Àgora ha de ser més gran que zero.",
        ),
        (
            "pos_agora_product_odoo_unique",
            "unique(product_id)",
            "Un producte d'Odoo no es pot vincular a més d'un article d'Àgora.",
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
        "barcode_resolution",
        "has_sizes_or_colors",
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
            elif not product.product_id:
                product.mapping_status = "unmapped"
            elif warnings:
                product.mapping_status = "pending"
            else:
                product.mapping_status = "mapped"

    def _get_sync_warnings(self):
        self.ensure_one()
        warnings = []
        if not self.product_id:
            return warnings
        if self.product_id.product_tmpl_id.product_variant_count != 1:
            warnings.append(_("El producte d'Odoo té més d'una variant."))
        if not self.tax_id or self.tax_id.mapping_status != "mapped":
            warnings.append(_("Cal mapar l'impost d'Àgora amb un impost d'Odoo."))
        if self.agora_family_id and (
            not self.family_id or not self.family_id.pos_category_id
        ):
            warnings.append(_("Cal mapar la família d'Àgora amb una categoria de TPV."))
        if self.barcode_resolution in ("ambiguous", "variant"):
            warnings.append(_(
                "No s'ha sincronitzat el codi de barres perquè no és únic per al producte base."
            ))
        if self.has_sizes_or_colors:
            warnings.append(_("Àgora informa de talles o colors, que no es gestionen en aquesta versió."))
        if self.has_additional_formats:
            warnings.append(_("Els formats addicionals d'Àgora no es gestionen en aquesta versió."))
        if self.is_menu:
            warnings.append(_("Els menús d'Àgora no es gestionen en aquesta versió."))
        if not self.saleable_as_main:
            warnings.append(_("L'article no es pot vendre com a article principal a Àgora."))
        for price in self.price_ids:
            if price.price_is_manual:
                warnings.append(_(
                    "La tarifa d'Àgora %(id)s demana introduir el preu a la venda.",
                    id=price.agora_pricelist_id,
                ))
            elif not price.pricelist_id or not price.pricelist_id.odoo_pricelist_id:
                warnings.append(_(
                    "Cal mapar la tarifa d'Àgora %(id)s amb una tarifa d'Odoo.",
                    id=price.agora_pricelist_id,
                ))
            elif (
                not price.odoo_pricelist_item_id
                or price.odoo_pricelist_item_id.pricelist_id
                != price.pricelist_id.odoo_pricelist_id
                or price.odoo_pricelist_item_id.product_id != self.product_id
            ):
                warnings.append(_(
                    "El preu de l'article encara no s'ha sincronitzat a la tarifa %(name)s.",
                    name=price.pricelist_id.name,
                ))
        return warnings

    @api.constrains("family_id", "tax_id", "pos_config_id", "product_id")
    def _check_mapping_relations(self):
        for record in self:
            if record.family_id and record.family_id.pos_config_id != record.pos_config_id:
                raise ValidationError(_(
                    "La família importada ha de pertànyer al mateix punt de venda d'Àgora."
                ))
            if record.tax_id and record.tax_id.pos_config_id != record.pos_config_id:
                raise ValidationError(_(
                    "L'impost importat ha de pertànyer al mateix punt de venda d'Àgora."
                ))
            if record.product_id:
                template = record.product_id.product_tmpl_id
                if template.product_variant_count != 1:
                    raise ValidationError(_(
                        "Només es poden mapar productes d'Odoo amb una única variant."
                    ))
                if template.company_id and template.company_id != record.company_id:
                    raise ValidationError(_(
                        "El producte d'Odoo ha de ser compartit o pertànyer a l'empresa del POS."
                    ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_product_import")
        ):
            raise AccessError(_(
                "Les dades importades d'Àgora només es poden modificar actualitzant la importació."
            ))
        result = super().write(values)
        if "product_id" in values and not self.env.context.get("_agora_product_sync"):
            self._sync_to_odoo()
        return result

    def unlink(self):
        """Allow removing only imported articles that are not mapped to Odoo."""
        if any(product.product_id for product in self):
            raise UserError(_(
                "Només es poden eliminar manualment articles d'Àgora sense mapping amb Odoo."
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
                "Només els responsables del punt de venda poden importar articles d'Àgora."
            ))
        pos_config.check_access_rights("read")
        pos_config.check_access_rule("read")
        if not pos_config.sudo().is_agora:
            raise UserError(_(
                "El punt de venda seleccionat no està configurat com a Àgora."
            ))

        pos_config = pos_config.sudo()
        base_url = (pos_config.agora_api_url or "").strip()
        token = (pos_config.agora_api_token or "").strip()
        parsed_url = urlsplit(base_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise UserError(_(
                "Indica una URL vàlida amb el protocol HTTP o HTTPS a la configuració del POS."
            ))
        if not token:
            raise UserError(_(
                "Indica el token de l'API d'Àgora a la configuració del POS."
            ))

        endpoint = urljoin(base_url.rstrip("/") + "/", "/api/export-master/")
        try:
            response = requests.get(
                endpoint,
                params={"filter": "Products"},
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=30,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_(
                "Temps d'espera esgotat en consultar els articles d'Àgora."
            )) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_(
                "No s'ha pogut consultar l'API d'Àgora per importar els articles."
            )) from error

        if response.status_code != 200:
            if response.status_code in (401, 403):
                message = _(
                    "Àgora ha rebutjat el token de l'API (HTTP %(status)s).",
                    status=response.status_code,
                )
            else:
                message = _(
                    "El servidor d'Àgora ha respost amb l'estat HTTP %(status)s.",
                    status=response.status_code,
                )
            raise UserError(message)

        try:
            payload = response.json()
        except ValueError as error:
            raise UserError(_(
                "La resposta d'Àgora no conté un document JSON vàlid."
            )) from error

        rows = payload.get("Products") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise UserError(_(
                "La resposta d'Àgora no conté la llista d'articles 'Products'."
            ))

        normalized_rows = []
        seen_ids = set()
        for row in rows:
            values, prices = self._normalize_agora_product(row)
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Àgora ha retornat més d'una vegada l'article amb ID %(id)s.",
                    id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            normalized_rows.append((values, prices))

        Product = self.sudo().with_context(_agora_product_import=True)
        Price = self.env["pos.agora.product.price"].sudo().with_context(
            _agora_product_price_import=True
        )
        existing = Product.search([("pos_config_id", "=", pos_config.id)])
        existing_by_id = {product.agora_id: product for product in existing}
        Family = self.env["pos.agora.family"].sudo()
        Tax = self.env["pos.agora.tax"].sudo()
        imported_at = fields.Datetime.now()
        created_count = 0
        updated_count = 0
        imported_products = Product.browse()
        stock_control_mode_product_ids = set()

        for values, price_values in normalized_rows:
            product_values = dict(values)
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
            product = existing_by_id.get(values["agora_id"])
            if product:
                product.write(product_values)
                updated_count += 1
            else:
                product = Product.create(product_values)
                existing_by_id[product.agora_id] = product
                created_count += 1
            imported_products |= product
            if values.get("stock_control_mode_known"):
                stock_control_mode_product_ids.add(product.id)

            seen_price_ids = set()
            existing_prices = {line.agora_pricelist_id: line for line in product.price_ids}
            for source_price in price_values:
                agora_pricelist_id = source_price["agora_pricelist_id"]
                seen_price_ids.add(agora_pricelist_id)
                line_values = dict(source_price)
                line_values.update({
                    "agora_product_id": product.id,
                    "last_imported_at": imported_at,
                    "pricelist_id": self.env["pos.agora.pricelist"].sudo().search([
                        ("pos_config_id", "=", pos_config.id),
                        ("agora_id", "=", agora_pricelist_id),
                    ], limit=1).id,
                })
                old_line = existing_prices.get(agora_pricelist_id)
                if old_line:
                    old_line.with_context(_agora_product_price_import=True).write(line_values)
                else:
                    Price.create(line_values)

            # The export is a complete snapshot. Remove stale imported price rules
            # for active products; a deleted Agora article never changes Odoo.
            if not product.is_deleted:
                stale_lines = product.price_ids.filtered(
                    lambda line: line.agora_pricelist_id not in seen_price_ids
                )
                stale_lines.mapped("odoo_pricelist_item_id").sudo().unlink()
                stale_lines.with_context(_agora_product_price_import=True).sudo().unlink()

        # Re-importing after mapping taxes, families or price lists also retries
        # synchronization for every mapped product in this POS.
        imported_products.filtered(
            lambda product: (
                product.product_id
                and product.id in stock_control_mode_product_ids
            )
        )._sync_to_odoo()
        return {"created": created_count, "updated": updated_count}

    @api.model
    def _normalize_agora_product(self, row):
        if not isinstance(row, dict):
            raise UserError(_("Àgora ha retornat un article amb un format incorrecte."))

        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_("L'ID d'un article retornat per Àgora no és vàlid."))
        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "El nom de l'article amb ID %(id)s retornat per Àgora no és vàlid.",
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
            raise UserError(_("El PLU de l'article %(id)s no és vàlid.", id=agora_id))

        barcode, barcode_resolution, barcode_values = self._normalize_barcodes(row, agora_id)
        has_sizes_or_colors = bool(row.get("Sizes") or row.get("Colors"))
        has_additional_formats = bool(row.get("AdditionalSaleFormats"))
        raw_is_menu = row.get("IsMenu")
        is_menu = self._normalize_boolean(
            False if raw_is_menu is None else raw_is_menu, "IsMenu", agora_id
        )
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
                "La llista de preus de l'article %(id)s no és vàlida.", id=agora_id
            ))
        prices = []
        seen_price_ids = set()
        for raw_price in raw_prices:
            if not isinstance(raw_price, dict):
                raise UserError(_(
                    "Àgora ha retornat un preu incorrecte per a l'article %(id)s.",
                    id=agora_id,
                ))
            source_pricelist_id = self._normalize_source_id(
                raw_price.get("PriceListId"), "PriceListId", agora_id, required=True
            )
            if source_pricelist_id in seen_price_ids:
                raise UserError(_(
                    "Àgora ha retornat més d'un preu per a la tarifa %(price_list)s "
                    "de l'article %(product)s.",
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
            "is_menu": is_menu,
            "saleable_as_main": saleable_as_main,
            "is_sold_by_weight": is_sold_by_weight,
            "has_sizes_or_colors": has_sizes_or_colors,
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
    def _normalize_source_id(self, value, field_name, product_id, required=False):
        if value in (None, "") and not required:
            return False
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise UserError(_(
                "El camp %(field)s de l'article %(id)s no és vàlid.",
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
            "El camp %(field)s de l'article %(id)s no és vàlid.",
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
            "El camp StockControlMode de l'article %(id)s no és vàlid.",
            id=product_id,
        ))

    @api.model
    def _normalize_barcodes(self, row, product_id):
        raw_barcodes = row.get("Barcodes") or []
        if not isinstance(raw_barcodes, list):
            raise UserError(_(
                "La llista de codis de barres de l'article %(id)s no és vàlida.",
                id=product_id,
            ))
        values = []
        scoped_values = []
        primary = row.get("Barcode")
        if primary not in (None, ""):
            if not isinstance(primary, str):
                raise UserError(_(
                    "El codi de barres de l'article %(id)s no és vàlid.", id=product_id
                ))
            primary = primary.strip()
            if primary:
                values.append({"value": primary, "size_id": False, "color_id": False})
                return primary, "unique", values

        for raw_barcode in raw_barcodes:
            if not isinstance(raw_barcode, dict):
                raise UserError(_(
                    "Àgora ha retornat un codi de barres incorrecte per a l'article %(id)s.",
                    id=product_id,
                ))
            value = raw_barcode.get("Value", raw_barcode.get("BarcodeValue"))
            if value in (None, ""):
                continue
            if not isinstance(value, str):
                raise UserError(_(
                    "Un codi de barres de l'article %(id)s no és vàlid.", id=product_id
                ))
            value = value.strip()
            if not value:
                continue
            size_id = raw_barcode.get("SizeId") or False
            color_id = raw_barcode.get("ColorId") or False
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
                "El preu de l'article %(id)s no és vàlid.", id=product_id
            ))
        try:
            price = float(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "El preu de l'article %(id)s no és vàlid.", id=product_id
            )) from error
        if not math.isfinite(price) or price < 0:
            raise UserError(_(
                "El preu de l'article %(id)s no és vàlid.", id=product_id
            ))
        return price

    @api.model
    def _normalize_deletion_date(self, value, product_id):
        try:
            return parse_agora_datetime(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "La data de baixa de l'article %(id)s no és vàlida.", id=product_id
            )) from error

    def _sync_to_odoo(self):
        ProductTemplate = self.env["product.template"].sudo()
        for record in self:
            if (
                not record.product_id
                or record.is_deleted
                or record.is_menu
                or not record.saleable_as_main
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
                "available_in_pos": True,
                "to_weight": record.is_sold_by_weight,
            }
            if record.stock_control_mode_known:
                template_values["detailed_type"] = (
                    "product" if record.stock_controlled else "consu"
                )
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

    def _sync_price_lines(self, product):
        PricelistItem = self.env["product.pricelist.item"].sudo()
        for line in self.price_ids:
            mapped_pricelist = line.pricelist_id.odoo_pricelist_id
            if line.price_is_manual or not mapped_pricelist:
                line._remove_odoo_pricelist_item()
                continue
            if not self.tax_id or self.tax_id.mapping_status != "mapped":
                continue

            taxes = self.tax_id.odoo_tax_id | self.tax_id.odoo_surcharge_tax_id
            fixed_price = line._get_odoo_fixed_price(product, taxes, mapped_pricelist.currency_id)
            item_values = {
                "pricelist_id": mapped_pricelist.id,
                "applied_on": "0_product_variant",
                "product_id": product.id,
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
        if self.product_id:
            product = self.product_id
        else:
            if self.is_deleted:
                raise UserError(_("No es poden crear productes per a articles donats de baixa a Àgora."))
            if self.is_menu or not self.saleable_as_main:
                raise UserError(_(
                    "Aquest article no es pot crear com a producte simple de venda al TPV."
                ))
            if not self.tax_id or self.tax_id.mapping_status != "mapped":
                raise UserError(_(
                    "Abans de crear el producte, completa el mapping de l'impost d'Àgora "
                    "amb els impostos d'Odoo i comprova'n els tipus impositius."
                ))
            if self.agora_family_id and (
                not self.family_id or not self.family_id.pos_category_id
            ):
                raise UserError(_(
                    "Abans de crear el producte, mapeja la família d'Àgora amb una categoria de TPV."
                ))

            template_values = {
                "name": self.name,
                "default_code": self.plu or False,
                "detailed_type": "product" if self.stock_controlled else "consu",
                "sale_ok": True,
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
            product = template.product_variant_id
            self.with_context(_agora_product_sync=True).write({"product_id": product.id})
            self._sync_to_odoo()

        return {
            "type": "ir.actions.act_window",
            "name": _("Producte d'Odoo"),
            "res_model": "product.product",
            "res_id": product.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_sync_to_odoo(self):
        self._check_manager_access()
        if any(not record.product_id for record in self):
            raise UserError(_("Mapeja primer els articles amb un producte d'Odoo."))
        self._sync_to_odoo()

        pending = []
        for record in self:
            warnings = record._get_sync_warnings()
            if record.is_deleted:
                warnings.append(_(
                    "L'article està donat de baixa a Àgora i no s'ha sincronitzat."
                ))
            if warnings:
                pending.append(_(
                    "%(name)s: %(warnings)s",
                    name=record.display_name,
                    warnings="; ".join(warnings),
                ))

        if pending:
            title = _("Sincronització finalitzada amb avisos")
            message = "\n".join(pending)
            notification_type = "warning"
            sticky = True
        else:
            title = _("Sincronització completada")
            message = _("Els articles seleccionats s'han sincronitzat correctament amb Odoo.")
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

    def _check_manager_access(self):
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_(
                "Només els responsables del punt de venda poden sincronitzar articles d'Àgora."
            ))


class PosAgoraProductPrice(models.Model):
    _name = "pos.agora.product.price"
    _description = "Preu importat d'un article d'Àgora"
    _order = "agora_pricelist_id"

    _AGORA_DATA_FIELDS = {
        "agora_product_id",
        "agora_pricelist_id",
        "pricelist_id",
        "main_price",
        "price_is_manual",
        "last_imported_at",
    }

    agora_product_id = fields.Many2one(
        "pos.agora.product",
        string="Article importat d'Àgora",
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
    agora_pricelist_id = fields.Integer(
        string="ID de tarifa a Àgora",
        required=True,
        readonly=True,
        group_operator=False,
    )
    pricelist_id = fields.Many2one(
        "pos.agora.pricelist",
        string="Tarifa importada d'Àgora",
        readonly=True,
        ondelete="set null",
        domain="[('pos_config_id', '=', pos_config_id)]",
    )
    odoo_pricelist_id = fields.Many2one(
        related="pricelist_id.odoo_pricelist_id",
        string="Tarifa d'Odoo",
        readonly=True,
    )
    main_price = fields.Float(
        string="Preu principal a Àgora",
        digits=(16, 6),
        readonly=True,
        group_operator=False,
    )
    price_is_manual = fields.Boolean(
        string="Preu manual a Àgora",
        readonly=True,
    )
    odoo_pricelist_item_id = fields.Many2one(
        "product.pricelist.item",
        string="Regla de preu d'Odoo",
        readonly=True,
        ondelete="set null",
        copy=False,
    )
    mapping_status = fields.Selection(
        [
            ("manual", "Preu manual a Àgora"),
            ("unmapped", "Tarifa pendent de mapar"),
            ("pending", "Sincronització pendent"),
            ("mapped", "Mapejat"),
        ],
        string="Estat del mapping",
        compute="_compute_mapping_status",
        store=True,
    )
    last_imported_at = fields.Datetime(
        string="Última importació",
        readonly=True,
        copy=False,
    )

    _sql_constraints = [
        (
            "pos_agora_product_price_unique",
            "unique(agora_product_id, agora_pricelist_id)",
            "Aquest article ja té un preu importat per a aquesta tarifa d'Àgora.",
        ),
        (
            "pos_agora_product_price_id_positive",
            "check(agora_pricelist_id > 0)",
            "L'ID de tarifa d'Àgora ha de ser més gran que zero.",
        ),
        (
            "pos_agora_product_price_item_unique",
            "unique(odoo_pricelist_item_id)",
            "Una regla de preu d'Odoo no es pot compartir entre preus importats.",
        ),
    ]

    @api.depends(
        "price_is_manual",
        "pricelist_id",
        "pricelist_id.odoo_pricelist_id",
        "odoo_pricelist_item_id",
        "odoo_pricelist_item_id.pricelist_id",
        "odoo_pricelist_item_id.product_id",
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
                or line.odoo_pricelist_item_id.product_id
                != line.agora_product_id.product_id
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
                "Els preus importats d'Àgora només es poden modificar actualitzant la importació."
            ))
        return super().write(values)

    def _get_odoo_fixed_price(self, product, taxes, currency):
        self.ensure_one()
        source_price = self.main_price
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
                "No s'ha pogut convertir el preu de l'article %(product)s a la tarifa %(pricelist)s.",
                product=self.agora_product_id.name,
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
