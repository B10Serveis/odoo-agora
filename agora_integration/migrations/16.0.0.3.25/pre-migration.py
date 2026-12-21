def migrate(cr, version):
    # Remove uniqueness rules tied to the former per-POS catalog owner before
    # Odoo initializes the connection-scoped fields and constraints.
    constraints = {
        "pos_config": (
            "pos_config_agora_connection_key_unique",
        ),
        "pos_agora_tax": (
            "pos_agora_tax_pos_agora_tax_id_unique",
        ),
        "pos_agora_family": (
            "pos_agora_family_pos_agora_family_id_unique",
        ),
        "pos_agora_pricelist": (
            "pos_agora_pricelist_pos_agora_pricelist_id_unique",
            "pos_agora_pricelist_pos_agora_pricelist_mapping_unique",
        ),
        "pos_agora_product": (
            "pos_agora_product_pos_agora_product_id_unique",
        ),
        "pos_agora_closeout": (
            "pos_agora_closeout_pos_agora_closeout_id_unique",
        ),
        "pos_agora_ticket": (
            "pos_agora_ticket_pos_agora_ticket_document_unique",
        ),
    }
    for table, names in constraints.items():
        for name in names:
            cr.execute(
                'ALTER TABLE IF EXISTS "%s" DROP CONSTRAINT IF EXISTS "%s"'
                % (table, name)
            )
