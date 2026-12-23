from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    closeouts = env["pos.agora.closeout"].search([])
    if not closeouts:
        return

    env.add_to_compute(closeouts._fields["name"], closeouts)
    closeouts._recompute_recordset(["name"])
