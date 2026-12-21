import hashlib
import json
import logging
from urllib.parse import urlsplit, urlunsplit

from odoo import SUPERUSER_ID, api, _


_logger = logging.getLogger(__name__)


def _normalized_url(value):
    value = (value or "").strip()
    parsed = urlsplit(value)
    if parsed.scheme and parsed.netloc:
        return urlunsplit((
            parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"),
            parsed.query, "",
        ))
    return value.rstrip("/")


def _credential_key(url, token):
    value = json.dumps(
        [_normalized_url(url), (token or "").strip()],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    cr.execute("""
        SELECT id, company_id, agora_api_url, agora_api_token
          FROM pos_config
         WHERE COALESCE(agora_api_url, '') <> ''
           AND COALESCE(agora_api_token, '') <> ''
         ORDER BY id
    """)
    configs = cr.fetchall()
    connections_by_key = {}
    config_connection_ids = {}
    Connection = env["pos.agora.connection"].sudo()
    PosConfig = env["pos.config"].sudo()

    for config_id, company_id, api_url, api_token in configs:
        credential_key = _credential_key(api_url, api_token)
        key = (company_id, credential_key)
        connection = connections_by_key.get(key)
        if not connection:
            connection = Connection.search([
                ("credential_key", "=", credential_key),
                ("company_id", "=", company_id),
            ], limit=1)
            if not connection:
                connection = Connection.create({
                    "name": _("Agora Connection"),
                    "api_url": api_url.strip(),
                    "api_token": api_token.strip(),
                    "company_id": company_id,
                })
            connections_by_key[key] = connection
        config_connection_ids[config_id] = connection.id
        PosConfig.browse(config_id).write({"agora_connection_id": connection.id})

    # Move the shared catalog rows from their former POS owner to its new
    # connection. A single import catalog is then shared by every linked POS.
    for table in (
        "pos_agora_tax",
        "pos_agora_family",
        "pos_agora_pricelist",
        "pos_agora_product",
    ):
        cr.execute("""
            UPDATE %s AS imported
               SET connection_id = config.agora_connection_id
              FROM pos_config AS config
             WHERE imported.pos_config_id = config.id
               AND imported.connection_id IS NULL
               AND config.agora_connection_id IS NOT NULL
        """ % table)

    # The source columns are no longer part of these models after their data
    # has been moved to connection_id. Drop the legacy credentials on pos.config
    # after constructing shared connections as well.
    for table in (
        "pos_agora_tax",
        "pos_agora_family",
        "pos_agora_pricelist",
        "pos_agora_product",
    ):
        cr.execute('ALTER TABLE IF EXISTS "%s" DROP COLUMN IF EXISTS pos_config_id CASCADE' % table)
    for column in ("agora_api_url", "agora_api_token", "agora_connection_key"):
        cr.execute('ALTER TABLE IF EXISTS "pos_config" DROP COLUMN IF EXISTS "%s" CASCADE' % column)

    # Preserve the terminal identity on historical closeouts before introducing
    # terminal-based idempotency for closeouts and invoices.
    cr.execute("""
        SELECT id, pos_config_id, pos_id, workplace_id
          FROM pos_agora_closeout
         WHERE terminal_id IS NULL
         ORDER BY id
    """)
    Terminal = env["pos.agora.terminal"].sudo().with_context(
        _agora_terminal_import=True,
        _agora_legacy_migration=True,
    )
    Closeout = env["pos.agora.closeout"].sudo().with_context(_agora_closeout_import=True)
    for closeout_id, config_id, pos_id, workplace_id in cr.fetchall():
        connection_id = config_connection_ids.get(config_id)
        if not connection_id or not pos_id:
            _logger.warning(
                "Could not assign legacy Agora closeout %s to a terminal; its POS has no complete connection.",
                closeout_id,
            )
            continue
        terminal = Terminal.search([
            ("connection_id", "=", connection_id), ("agora_pos_id", "=", pos_id),
        ], limit=1)
        if not terminal:
            connection = Connection.browse(connection_id)
            conflicting_terminal = Terminal.search([
                ("server_url_key", "=", connection.normalized_url),
                ("agora_pos_id", "=", pos_id),
                ("pos_config_id", "!=", False),
            ], limit=1)
            assigned_config_id = False if conflicting_terminal else config_id
            if conflicting_terminal:
                _logger.warning(
                    "Legacy POS config %s shares Agora terminal %s at URL %s with POS config %s; "
                    "the old assignment is preserved and this terminal remains unassigned.",
                    config_id, pos_id, connection.normalized_url,
                    conflicting_terminal.pos_config_id.id,
                )
            terminal = Terminal.create({
                "connection_id": connection_id,
                "pos_config_id": assigned_config_id,
                "agora_pos_id": pos_id,
                "name": _("Agora POS %(id)s", id=pos_id),
                "workplace_id": workplace_id,
                "present_in_last_import": False,
            })
        elif not terminal.pos_config_id:
            terminal.write({"pos_config_id": config_id})
        Closeout.browse(closeout_id).write({"terminal_id": terminal.id})

    # These old per-POS uniqueness rules would block two Agora terminals being
    # imported into the same Odoo POS configuration.

