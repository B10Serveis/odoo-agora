from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    taxes = env["pos.agora.tax"].search([])
    if not taxes:
        return

    env.add_to_compute(taxes._fields["mapping_status"], taxes)
    taxes._recompute_recordset(["mapping_status"])
