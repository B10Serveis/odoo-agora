from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    products = env["pos.agora.product"].search([])
    if not products:
        return

    for field_name in ("mapping_status", "sync_warnings"):
        env.add_to_compute(products._fields[field_name], products)
    products._recompute_recordset(["mapping_status", "sync_warnings"])
