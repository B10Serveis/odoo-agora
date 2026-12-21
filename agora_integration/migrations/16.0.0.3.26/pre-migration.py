def _table_exists(cr, table):
    cr.execute("SELECT to_regclass(%s)", (table,))
    return bool(cr.fetchone()[0])


def _add_column(cr, table, column, sql_type):
    if _table_exists(cr, table):
        cr.execute(
            'ALTER TABLE "%s" ADD COLUMN IF NOT EXISTS "%s" %s'
            % (table, column, sql_type)
        )


def _fail_if_duplicate_source_ids(cr, table, columns, label):
    if not _table_exists(cr, table):
        return
    cr.execute(
        'SELECT COUNT(*) FROM (SELECT 1 FROM "%s" GROUP BY %s HAVING COUNT(*) > 1) duplicates'
        % (table, columns)
    )
    duplicate_groups = cr.fetchone()[0]
    if duplicate_groups:
        raise RuntimeError(
            "Cannot restore the single-POS Agora model: %s has %s duplicate source identity groups. "
            "Resolve these duplicates before upgrading."
            % (label, duplicate_groups)
        )


def migrate(cr, version):
    # Databases still on 16.0.0.3.24 already have the original schema. The
    # rollback below is only needed when the 16.0.0.3.25 connection migration
    # has already been applied.
    if not _table_exists(cr, "pos_agora_connection"):
        return

    _add_column(cr, "pos_config", "agora_api_url", "varchar")
    _add_column(cr, "pos_config", "agora_api_token", "varchar")
    for table in (
        "pos_agora_tax",
        "pos_agora_family",
        "pos_agora_pricelist",
        "pos_agora_product",
        "pos_agora_product_price",
    ):
        _add_column(cr, table, "pos_config_id", "integer")

    # Restore one Odoo POS configuration per Agora credential set. Prefer an
    # already enabled configuration, then the oldest one, so a newly added
    # duplicate POS cannot take over an existing integration.
    cr.execute("""
        CREATE TEMP TABLE _agora_revert_config_map ON COMMIT DROP AS
        WITH candidates AS (
            SELECT connection.id AS connection_id,
                   connection.credential_key,
                   pos_config.id AS pos_config_id,
                   ROW_NUMBER() OVER (
                       PARTITION BY connection.credential_key
                       ORDER BY pos_config.is_agora DESC, pos_config.id ASC
                   ) AS rank
              FROM pos_agora_connection AS connection
              JOIN pos_config ON pos_config.agora_connection_id = connection.id
        ), canonical AS (
            SELECT credential_key, connection_id, pos_config_id
              FROM candidates
             WHERE rank = 1
        )
        SELECT connection.id AS connection_id,
               canonical.connection_id AS canonical_connection_id,
               canonical.pos_config_id
          FROM pos_agora_connection AS connection
          JOIN canonical ON canonical.credential_key = connection.credential_key
    """)

    cr.execute("""
        UPDATE pos_config AS config
           SET agora_api_url = connection.api_url,
               agora_api_token = connection.api_token
          FROM _agora_revert_config_map AS mapping
          JOIN pos_agora_connection AS connection
            ON connection.id = mapping.canonical_connection_id
         WHERE config.id = mapping.pos_config_id
    """)
    cr.execute("""
        UPDATE pos_config
           SET is_agora = FALSE,
               agora_api_url = NULL,
               agora_api_token = NULL
         WHERE agora_connection_id IS NOT NULL
           AND id NOT IN (SELECT DISTINCT pos_config_id FROM _agora_revert_config_map)
    """)

    # If multiple company-scoped connection rows used the same credentials,
    # retain catalog rows from the chosen connection only. They describe the
    # same Agora installation, while their Odoo mappings belong to one company.
    for table in (
        "pos_agora_product",
        "pos_agora_family",
        "pos_agora_tax",
        "pos_agora_pricelist",
    ):
        if not _table_exists(cr, table):
            continue
        cr.execute("""
            DELETE FROM %s AS imported
             USING _agora_revert_config_map AS mapping
             WHERE imported.connection_id = mapping.connection_id
               AND mapping.connection_id <> mapping.canonical_connection_id
        """ % table)
        cr.execute("""
            UPDATE %s AS imported
               SET pos_config_id = mapping.pos_config_id
              FROM _agora_revert_config_map AS mapping
             WHERE imported.connection_id = mapping.connection_id
               AND mapping.connection_id = mapping.canonical_connection_id
        """ % table)

        # A rare legacy row may not have had usable credentials at the time of
        # the first migration. Reassociate it with the active Agora POS in its
        # company when that is unambiguous.
        cr.execute("""
            UPDATE %s AS imported
               SET pos_config_id = (
                   SELECT config.id
                     FROM pos_config AS config
                    WHERE config.is_agora = TRUE
                      AND config.company_id = imported.company_id
                    ORDER BY config.id
                    LIMIT 1
               )
             WHERE imported.pos_config_id IS NULL
        """ % table)
        cr.execute('SELECT COUNT(*) FROM "%s" WHERE pos_config_id IS NULL' % table)
        unassigned = cr.fetchone()[0]
        if unassigned:
            raise RuntimeError(
                "Cannot restore the single-POS Agora model: %s catalog rows have no Odoo POS owner."
                % unassigned
            )
        if _table_exists(cr, table):
            cr.execute("""
                UPDATE %s AS imported
                   SET company_id = config.company_id
                  FROM pos_config AS config
                 WHERE config.id = imported.pos_config_id
            """ % table)

    # Product price ownership follows its parent imported product.
    if _table_exists(cr, "pos_agora_product_price") and _table_exists(cr, "pos_agora_product"):
        cr.execute("""
            UPDATE pos_agora_product_price AS price
               SET pos_config_id = product.pos_config_id
              FROM pos_agora_product AS product
             WHERE price.agora_product_id = product.id
        """)

    # Consolidate staged closeouts from duplicate POS configurations where no
    # Odoo session/order has been created. Keep already processed sessions and
    # their orders attached to their original Odoo POS for historical integrity.
    if _table_exists(cr, "pos_agora_closeout"):
        cr.execute("""
            UPDATE pos_agora_closeout AS closeout
               SET pos_config_id = mapping.pos_config_id
              FROM pos_config AS old_config
              JOIN _agora_revert_config_map AS mapping
                ON mapping.connection_id = old_config.agora_connection_id
             WHERE closeout.pos_config_id = old_config.id
               AND closeout.pos_config_id <> mapping.pos_config_id
               AND closeout.pos_session_id IS NULL
               AND NOT EXISTS (
                   SELECT 1
                     FROM pos_agora_ticket AS ticket
                    WHERE ticket.closeout_id = closeout.id
                      AND ticket.pos_order_id IS NOT NULL
               )
        """)
        if _table_exists(cr, "pos_agora_ticket"):
            cr.execute("""
                UPDATE pos_agora_ticket AS ticket
                   SET pos_config_id = closeout.pos_config_id
                  FROM pos_agora_closeout AS closeout
                 WHERE ticket.closeout_id = closeout.id
            """)

    # The former schema identifies closeouts and invoices within one POS
    # configuration. Abort safely if the multi-terminal period created source
    # IDs that cannot be represented by that schema.
    _fail_if_duplicate_source_ids(
        cr, "pos_agora_closeout", "pos_config_id, agora_id", "Agora closeouts",
    )
    _fail_if_duplicate_source_ids(
        cr, "pos_agora_ticket", "pos_config_id, serie, number", "Agora invoices",
    )
