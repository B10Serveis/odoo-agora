from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    products = env["pos.agora.product"].search([
        ("uses_sale_formats", "=", True),
        ("has_additional_formats", "=", False),
    ])
    if not products:
        return

    for product in products:
        # The previous importer placed the article's normal prices on its
        # synthetic base-format row. Move them back to the article.
        existing_pricelist_ids = set(product.price_ids.mapped("agora_pricelist_id"))
        for sale_format in product.format_ids:
            for price in sale_format.price_ids:
                if price.agora_pricelist_id in existing_pricelist_ids:
                    price.odoo_pricelist_item_id.unlink()
                    price.with_context(_agora_product_price_import=True).unlink()
                else:
                    price.with_context(_agora_product_price_import=True).write({
                        "agora_product_id": product.id,
                        "agora_product_format_id": False,
                    })
                    existing_pricelist_ids.add(price.agora_pricelist_id)

        product.with_context(
            _agora_product_import=True,
            _agora_product_sync=True,
        ).write({"uses_sale_formats": False})

        # Remove stale rows that never had an Odoo product or BoM mapping.
        obsolete_formats = product.format_ids.filtered(
            lambda sale_format: (
                not sale_format.product_id and not sale_format.sudo().bom_ids
            )
        )
        obsolete_formats.mapped("price_ids.odoo_pricelist_item_id").unlink()
        obsolete_formats.unlink()

    products._sync_to_odoo()
