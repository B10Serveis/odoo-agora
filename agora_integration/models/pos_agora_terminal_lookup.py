import math

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class PosAgoraTerminalLookup(models.Model):
    _name = "pos.agora.terminal.lookup"
    _description = "Agora POS Terminal"
    _order = "pos_config_id, workplace_name, name, agora_pos_id"
    _check_company_auto = True
    _rec_name = "name"

    pos_config_id = fields.Many2one(
        "pos.config", string="Agora Point of Sale", required=True, index=True,
        ondelete="cascade", readonly=True, check_company=True,
        domain=[("is_agora", "=", True)],
    )
    company_id = fields.Many2one(
        related="pos_config_id.company_id", string="Company", store=True,
        readonly=True, index=True,
    )
    agora_pos_id = fields.Integer(string="Agora Terminal ID", required=True, readonly=True)
    name = fields.Char(string="Terminal Name", required=True, readonly=True)
    workplace_id = fields.Integer(string="Agora Workplace ID", readonly=True)
    workplace_name = fields.Char(string="Workplace Name", readonly=True)
    last_imported_at = fields.Datetime(string="Last Refreshed", readonly=True)

    _sql_constraints = [
        (
            "pos_agora_terminal_lookup_unique",
            "unique(pos_config_id, agora_pos_id)",
            _("An Agora terminal can only have one name per point of sale connection."),
        ),
        (
            "pos_agora_terminal_lookup_id_positive",
            "check(agora_pos_id > 0)",
            _("An Agora terminal ID must be greater than zero."),
        ),
    ]

    @api.model
    def _positive_id(self, value, label):
        if isinstance(value, bool) or value in (None, ""):
            raise UserError(_("Agora did not return a valid %(field)s.", field=label))
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise UserError(_("Agora did not return a valid %(field)s.", field=label)) from error
        if not math.isfinite(number) or not number.is_integer() or number <= 0:
            raise UserError(_("Agora did not return a valid %(field)s.", field=label))
        return int(number)

    @api.model
    def _parse_workplaces_summary(self, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("WorkplacesSummary"), list):
            raise UserError(_("The Agora response does not contain the 'WorkplacesSummary' list."))

        terminals = {}
        for workplace in payload["WorkplacesSummary"]:
            if not isinstance(workplace, dict):
                raise UserError(_("Agora returned a workplace with an invalid format."))
            workplace_id = self._positive_id(workplace.get("Id"), "WorkplaceSummary.Id")
            workplace_name = str(workplace.get("Name") or "").strip()
            groups = workplace.get("PosGroups") or []
            if not isinstance(groups, list):
                raise UserError(_("Agora returned invalid point of sale groups."))

            for group in groups:
                if not isinstance(group, dict):
                    raise UserError(_("Agora returned a point of sale group with an invalid format."))
                points = group.get("PointsOfSale") or []
                if not isinstance(points, list):
                    raise UserError(_("Agora returned invalid points of sale."))

                for point in points:
                    if not isinstance(point, dict):
                        raise UserError(_("Agora returned a point of sale with an invalid format."))
                    terminal_id = self._positive_id(point.get("Id"), "PointOfSale.Id")
                    values = {
                        "agora_pos_id": terminal_id,
                        "name": str(point.get("Name") or "").strip() or False,
                        "workplace_id": workplace_id,
                        "workplace_name": workplace_name or False,
                    }
                    previous = terminals.get(terminal_id)
                    if previous and (
                        (previous["name"] and values["name"]
                         and previous["name"] != values["name"])
                        or previous["workplace_id"] != values["workplace_id"]
                        or (previous["workplace_name"] and values["workplace_name"]
                            and previous["workplace_name"] != values["workplace_name"])
                    ):
                        raise UserError(_(
                            "Agora returned terminal %(id)s more than once with different details.",
                            id=terminal_id,
                        ))
                    if previous:
                        previous["name"] = previous["name"] or values["name"]
                        previous["workplace_name"] = (
                            previous["workplace_name"] or values["workplace_name"]
                        )
                    else:
                        terminals[terminal_id] = values
        return list(terminals.values())

    @api.model
    def _sync_workplaces_summary(self, pos_config, payload):
        pos_config.ensure_one()
        terminal_values = self._parse_workplaces_summary(payload)
        Terminal = self.sudo()
        for values in terminal_values:
            values.update({
                "pos_config_id": pos_config.id,
                "last_imported_at": fields.Datetime.now(),
            })
            terminal = Terminal.search([
                ("pos_config_id", "=", pos_config.id),
                ("agora_pos_id", "=", values["agora_pos_id"]),
            ], limit=1)
            if terminal:
                if not values["name"]:
                    values.pop("name")
                terminal.write(values)
            else:
                values["name"] = values["name"] or _(
                    "Terminal %(id)s", id=values["agora_pos_id"],
                )
                Terminal.create(values)
        return len(terminal_values)

    @api.model
    def _get_or_create(self, pos_config, agora_pos_id, name=None, workplace_id=None,
                       workplace_name=None):
        pos_config.ensure_one()
        terminal_id = self._positive_id(agora_pos_id, "PosId")
        Terminal = self.sudo()
        terminal = Terminal.search([
            ("pos_config_id", "=", pos_config.id),
            ("agora_pos_id", "=", terminal_id),
        ], limit=1)
        values = {}
        terminal_name = str(name or "").strip()
        if terminal_name:
            values["name"] = terminal_name
        if workplace_id not in (None, ""):
            values["workplace_id"] = self._positive_id(workplace_id, "Workplace.Id")
        if workplace_name not in (None, ""):
            values["workplace_name"] = str(workplace_name).strip()
        if terminal:
            if values:
                values["last_imported_at"] = fields.Datetime.now()
                terminal.write(values)
            return terminal

        values.update({
            "pos_config_id": pos_config.id,
            "agora_pos_id": terminal_id,
            "name": terminal_name or _("Terminal %(id)s", id=terminal_id),
            "last_imported_at": fields.Datetime.now(),
        })
        return Terminal.create(values)
