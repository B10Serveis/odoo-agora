import json
import logging
import math
from collections import Counter
from urllib.parse import urljoin, urlsplit

import requests

from ..utils import parse_agora_datetime
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.float_utils import float_compare, float_is_zero


_logger = logging.getLogger(__name__)


class PosAgoraCloseout(models.Model):
    _name = "pos.agora.closeout"
    _description = "Imported Agora POS Closeout"
    _order = "business_day desc, pos_id, close_datetime desc, agora_id desc"
    _check_company_auto = True
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "pos_config_id", "agora_id", "pos_id", "terminal_lookup_id",
        "workplace_id", "business_day",
        "initial_amount", "expected_end_amount", "actual_end_amount", "incident",
        "open_datetime", "close_datetime", "opener_user_id", "closer_user_id",
        "verification_code", "source_payload", "last_imported_at", "balance_ids",
    }

    pos_config_id = fields.Many2one(
        "pos.config", string="Agora Point of Sale", required=True, index=True,
        ondelete="cascade", readonly=True, check_company=True,
        domain=[("is_agora", "=", True)],
    )
    company_id = fields.Many2one(
        related="pos_config_id.company_id", string="Company", store=True,
        readonly=True, index=True,
    )
    agora_id = fields.Integer(string="Agora Closeout ID", required=True, readonly=True)
    name = fields.Char(string="Name", compute="_compute_name", store=True)
    pos_id = fields.Integer(string="Agora Terminal ID", required=True, readonly=True)
    terminal_lookup_id = fields.Many2one(
        "pos.agora.terminal.lookup", string="Agora Terminal", readonly=True,
        ondelete="set null", check_company=True, index=True,
    )
    workplace_id = fields.Integer(string="Agora Workplace ID", required=True, readonly=True)
    business_day = fields.Date(string="Business Day", required=True, readonly=True, index=True)
    initial_amount = fields.Monetary(
        string="Initial Amount", currency_field="currency_id", readonly=True,
    )
    expected_end_amount = fields.Monetary(
        string="Expected End Amount", currency_field="currency_id", readonly=True,
    )
    actual_end_amount = fields.Monetary(
        string="Actual End Amount", currency_field="currency_id", readonly=True,
    )
    currency_id = fields.Many2one(
        related="pos_config_id.currency_id", string="Currency", readonly=True,
    )
    incident = fields.Char(string="Incident", readonly=True)
    open_datetime = fields.Datetime(string="Opened At", readonly=True)
    close_datetime = fields.Datetime(string="Closed At", readonly=True, index=True)
    opener_user_id = fields.Integer(string="Agora Opening User ID", readonly=True)
    closer_user_id = fields.Integer(string="Agora Closing User ID", readonly=True)
    verification_code = fields.Char(string="Verification Code", readonly=True)
    source_payload = fields.Text(string="Agora Data", readonly=True)
    last_imported_at = fields.Datetime(string="Last Import", readonly=True)
    balance_ids = fields.One2many(
        "pos.agora.closeout.balance", "closeout_id", string="Payment Balances",
        readonly=True,
    )
    ticket_ids = fields.One2many(
        "pos.agora.ticket", "closeout_id", string="Simplified Invoices", readonly=True,
    )
    ticket_count = fields.Integer(
        compute="_compute_ticket_summary", compute_sudo=True,
    )
    ticket_error_count = fields.Integer(
        compute="_compute_ticket_summary", compute_sudo=True,
    )
    ticket_import_status = fields.Selection(
        [
            ("pending", "Not Imported"),
            ("partial", "Imported with Errors"),
            ("imported", "Imported"),
            ("closing", "Odoo Session Needs Closing"),
        ], string="Invoice Import Status", compute="_compute_ticket_summary", store=True,
    )
    pos_session_id = fields.Many2one(
        "pos.session", string="Odoo Import Session", readonly=True,
        ondelete="restrict", copy=False, check_company=True,
    )
    pos_session_state = fields.Selection(related="pos_session_id.state", readonly=True)
    processing_warning = fields.Text(string="Processing Warning", readonly=True, copy=False)

    _sql_constraints = [
        (
            "pos_agora_closeout_id_unique",
            "unique(pos_config_id, agora_id)",
            _("This Agora closeout already exists for this point of sale."),
        ),
        (
            "pos_agora_closeout_session_unique",
            "unique(pos_session_id)",
            _("An Odoo POS session can only be linked to one Agora closeout."),
        ),
        (
            "pos_agora_closeout_id_positive",
            "check(agora_id > 0)",
            _("An Agora closeout ID must be greater than zero."),
        ),
    ]

    @api.depends(
        "pos_config_id", "pos_id", "terminal_lookup_id.name", "business_day",
    )
    def _compute_name(self):
        for closeout in self:
            closeout.name = _("%(pos)s / terminal %(terminal)s / %(day)s") % {
                "pos": closeout.pos_config_id.display_name or "",
                "terminal": closeout.terminal_lookup_id.name or closeout.pos_id or "",
                "day": fields.Date.to_string(closeout.business_day) if closeout.business_day else "",
            }

    @api.depends("ticket_ids", "ticket_ids.state", "pos_session_id.state")
    def _compute_ticket_summary(self):
        for closeout in self:
            tickets = closeout.ticket_ids
            closeout.ticket_count = len(tickets)
            closeout.ticket_error_count = len(tickets.filtered(lambda ticket: ticket.state == "error"))
            if not tickets:
                closeout.ticket_import_status = "pending"
            elif closeout.ticket_error_count:
                closeout.ticket_import_status = "partial"
            elif closeout.pos_session_id and closeout.pos_session_id.state != "closed":
                closeout.ticket_import_status = "closing"
            else:
                closeout.ticket_import_status = "imported"

    @api.constrains("pos_config_id")
    def _check_agora_pos(self):
        for closeout in self:
            if closeout.pos_config_id and not closeout.pos_config_id.is_agora:
                raise ValidationError(_("Closeouts must belong to a POS configured for Agora."))

    @api.constrains("pos_config_id", "pos_id", "terminal_lookup_id")
    def _check_terminal_lookup(self):
        for closeout in self:
            terminal = closeout.terminal_lookup_id
            if terminal and (
                terminal.pos_config_id != closeout.pos_config_id
                or terminal.agora_pos_id != closeout.pos_id
            ):
                raise ValidationError(_(
                    "The linked Agora terminal must match the closeout connection and terminal ID."
                ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_closeout_import")
        ):
            raise AccessError(_("Imported Agora data can only be changed by updating the import."))
        return super().write(values)

    @api.model
    def _check_manager_access(self):
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("Only point of sale managers can manage Agora imports."))

    @api.model
    def _agora_endpoint(self, pos_config, path):
        config = pos_config.sudo()
        base_url = (config.agora_api_url or "").strip()
        token = (config.agora_api_token or "").strip()
        parsed_url = urlsplit(base_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise UserError(_("Enter a valid HTTP or HTTPS URL in the POS settings."))
        if not token:
            raise UserError(_("Enter the Agora API token in the POS settings."))
        return urljoin(base_url.rstrip("/") + "/", path.lstrip("/")), token

    @api.model
    def _agora_get_json(self, pos_config, path, params):
        endpoint, token = self._agora_endpoint(pos_config, path)
        try:
            response = requests.get(
                endpoint,
                params=params,
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=60,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_("The Agora server did not respond within the time limit.")) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_("Could not query the Agora API.")) from error
        if response.status_code != 200:
            if response.status_code in (401, 403):
                message = _("Agora rejected the API token (HTTP %(status)s).", status=response.status_code)
            else:
                message = _("The Agora server returned HTTP status %(status)s.", status=response.status_code)
            raise UserError(message)
        try:
            return response.json()
        except ValueError as error:
            raise UserError(_("The Agora response does not contain valid JSON.")) from error

    @api.model
    def _number(self, value, label, default=None):
        if value in (None, ""):
            if default is not None:
                return default
            raise UserError(_("Agora did not return the %(field)s field.", field=label))
        if isinstance(value, bool):
            raise UserError(_("The Agora %(field)s value is invalid.", field=label))
        try:
            result = float(value)
        except (TypeError, ValueError) as error:
            raise UserError(_("The Agora %(field)s value is invalid.", field=label)) from error
        if not math.isfinite(result):
            raise UserError(_("The Agora %(field)s value is invalid.", field=label))
        return result

    @api.model
    def _positive_integer(self, value, label):
        number = self._number(value, label)
        if not number.is_integer() or number <= 0:
            raise UserError(_("The Agora %(field)s value is invalid.", field=label))
        return int(number)

    @api.model
    def _refresh_terminal_catalog(self, pos_config):
        """Refresh human-readable terminal data without blocking financial imports."""
        terminal_model = self.env["pos.agora.terminal.lookup"].sudo()
        imported = 0
        try:
            payload = self._agora_get_json(
                pos_config, "/api/export-master/", {"filter": "WorkplacesSummary"},
            )
            imported = terminal_model._sync_workplaces_summary(
                pos_config, payload,
            )
        except (UserError, ValidationError, TypeError, ValueError) as error:
            _logger.warning(
                "Could not refresh Agora terminal names for POS %s; continuing the import: %s",
                pos_config.display_name,
                error,
            )

        # Existing closeouts may predate the terminal catalog. Link them to the
        # cached name when available, or create an ID-based fallback otherwise.
        closeouts = self.sudo().search([
            ("pos_config_id", "=", pos_config.id),
            ("terminal_lookup_id", "=", False),
        ])
        for closeout in closeouts:
            terminal = terminal_model._get_or_create(pos_config, closeout.pos_id)
            closeout.with_context(_agora_closeout_import=True).write({
                "terminal_lookup_id": terminal.id,
            })
        return imported

    @api.model
    def _boolean(self, value, label):
        if isinstance(value, bool):
            return value
        if value in (1, "1", "true", "True", "TRUE"):
            return True
        if value in (0, "0", "false", "False", "FALSE", None, ""):
            return False
        raise UserError(_("The Agora %(field)s value is invalid.", field=label))

    @api.model
    def _normalize_closeout(self, row, pos_config):
        if not isinstance(row, dict):
            raise UserError(_("Agora returned a closeout with an invalid format."))
        close_datetime = parse_agora_datetime(row.get("CloseDate"))
        # Agora exports completed closeouts in PosCloseOuts. Keep this explicit
        # check so an incomplete payload can never open a POS import session.
        if not close_datetime:
            return False
        business_day = fields.Date.to_date(row.get("BusinessDay"))
        if not business_day:
            raise UserError(_("Agora did not return a valid business day for a closeout."))
        raw_balances = row.get("Balances") or []
        if not isinstance(raw_balances, list):
            raise UserError(_("Agora returned invalid balances for closeout %(id)s.", id=row.get("Id")))
        balance_commands = [(5, 0, 0)]
        seen_methods = set()
        for balance in raw_balances:
            if not isinstance(balance, dict):
                raise UserError(_("Agora returned an invalid payment balance."))
            method_id = self._positive_integer(balance.get("PaymentMethodId"), "PaymentMethodId")
            if method_id in seen_methods:
                raise UserError(_(
                    "Agora returned duplicate payment method %(id)s in closeout %(closeout)s.",
                    id=method_id, closeout=row.get("Id"),
                ))
            seen_methods.add(method_id)
            balance_commands.append((0, 0, {
                "agora_payment_method_id": method_id,
                "initial_amount": self._number(balance.get("InitialAmount"), "InitialAmount", 0.0),
                "expected_end_amount": self._number(balance.get("ExpectedEndAmount"), "ExpectedEndAmount", 0.0),
                "actual_end_amount": self._number(balance.get("ActualEndAmount"), "ActualEndAmount", 0.0),
            }))

        open_datetime = parse_agora_datetime(row.get("OpenDate"))
        closeout_id = self._positive_integer(row.get("Id"), "Id")
        pos_id = self._positive_integer(row.get("PosId"), "PosId")
        workplace_id = self._positive_integer(row.get("WorkplaceId"), "WorkplaceId")
        terminal = self.env["pos.agora.terminal.lookup"].sudo()._get_or_create(
            pos_config, pos_id,
        )
        return {
            "pos_config_id": pos_config.id,
            "agora_id": closeout_id,
            "pos_id": pos_id,
            "terminal_lookup_id": terminal.id,
            "workplace_id": workplace_id,
            "business_day": business_day,
            "initial_amount": self._number(row.get("InitialAmount"), "InitialAmount", 0.0),
            "expected_end_amount": self._number(row.get("ExpectedEndAmount"), "ExpectedEndAmount", 0.0),
            "actual_end_amount": self._number(row.get("ActualEndAmount"), "ActualEndAmount", 0.0),
            "incident": row.get("Incident") or False,
            "open_datetime": fields.Datetime.to_string(open_datetime) if open_datetime else False,
            "close_datetime": fields.Datetime.to_string(close_datetime),
            "opener_user_id": self._positive_integer(row["OpenerUserId"], "OpenerUserId") if row.get("OpenerUserId") not in (None, "") else False,
            "closer_user_id": self._positive_integer(row["CloserUserId"], "CloserUserId") if row.get("CloserUserId") not in (None, "") else False,
            "verification_code": row.get("VerificationCode") or False,
            "source_payload": json.dumps(row, ensure_ascii=False, sort_keys=True),
            "last_imported_at": fields.Datetime.now(),
            "balance_ids": balance_commands,
        }

    @api.model
    def import_from_pos_config(self, pos_config, business_day):
        self._check_manager_access()
        pos_config.ensure_one()
        pos_config.check_access_rights("read")
        pos_config.check_access_rule("read")
        pos_config = pos_config.sudo()
        if not pos_config.is_agora:
            raise UserError(_("The selected point of sale is not configured for Agora."))
        business_day = fields.Date.to_date(business_day)
        if not business_day:
            raise UserError(_("Select a valid business day."))

        self._refresh_terminal_catalog(pos_config)
        payload = self._agora_get_json(pos_config, "/api/export/", {
            "business-day": fields.Date.to_string(business_day),
            "filter": "PosCloseOuts",
        })
        rows = payload.get("PosCloseOuts") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise UserError(_("The Agora response does not contain the 'PosCloseOuts' list."))

        imported = 0
        ignored_open = 0
        seen_ids = set()
        for row in rows:
            values = self._normalize_closeout(row, pos_config)
            if not values:
                ignored_open += 1
                continue
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Agora returned duplicate closeout ID %(id)s.", id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            closeout = self.search([
                ("pos_config_id", "=", pos_config.id),
                ("agora_id", "=", values["agora_id"]),
            ], limit=1)
            if closeout:
                closeout.with_context(_agora_closeout_import=True).write(values)
            else:
                self.with_context(_agora_closeout_import=True).create(values)
            imported += 1
        return {"imported": imported, "ignored_open": ignored_open}

    def action_open_simplified_invoices(self):
        self.ensure_one()
        self._check_manager_access()
        return self._import_simplified_invoices()

    def action_view_tickets(self):
        self.ensure_one()
        action = self.env.ref("agora_integration.action_pos_agora_ticket").read()[0]
        action["domain"] = [("closeout_id", "=", self.id)]
        return action

    def _invoice_closeout_candidates(self, invoice_date):
        self.ensure_one()
        closeouts = self.search([
            ("pos_config_id", "=", self.pos_config_id.id),
            ("pos_id", "=", self.pos_id),
            ("workplace_id", "=", self.workplace_id),
            ("business_day", "=", self.business_day),
        ])
        if len(closeouts) <= 1:
            return closeouts
        if not invoice_date:
            return self.browse()
        return closeouts.filtered(lambda closeout: (
            (not closeout.open_datetime or closeout.open_datetime <= invoice_date)
            and closeout.close_datetime >= invoice_date
        ))

    def _import_simplified_invoices(self):
        self.ensure_one()
        if not self.close_datetime:
            raise UserError(_("Only a closed Agora POS session can be imported."))
        self._refresh_terminal_catalog(self.pos_config_id)
        payload = self._agora_get_json(self.pos_config_id, "/api/export/", {
            "business-day": fields.Date.to_string(self.business_day),
            "filter": "Invoices",
            "workplaces": str(self.workplace_id),
            # Always include processed documents. This makes retries safe if the
            # remote acknowledgement succeeded but this Odoo transaction failed.
            "include-processed": "true",
        })
        invoices = payload.get("Invoices") if isinstance(payload, dict) else None
        if not isinstance(invoices, list):
            raise UserError(_("The Agora response does not contain the 'Invoices' list."))

        Ticket = self.env["pos.agora.ticket"]
        candidates = []
        for row in invoices:
            if not isinstance(row, dict) or row.get("DocumentType") not in ("BasicInvoice", "BasicRefund"):
                continue
            source_pos = row.get("Pos") or {}
            source_workplace = row.get("Workplace") or {}
            if not isinstance(source_pos, dict) or not isinstance(source_workplace, dict):
                continue
            try:
                pos_id = self._positive_integer(source_pos.get("Id"), "Pos.Id")
                workplace_id = self._positive_integer(source_workplace.get("Id"), "Workplace.Id")
                row_day = fields.Date.to_date(row.get("BusinessDay"))
            except (UserError, TypeError, ValueError):
                # Without source location/date fields an invoice cannot safely
                # be assigned to a specific terminal closeout.
                continue
            self.env["pos.agora.terminal.lookup"].sudo()._get_or_create(
                self.pos_config_id,
                pos_id,
                name=source_pos.get("Name"),
                workplace_id=workplace_id,
                workplace_name=source_workplace.get("Name"),
            )
            if pos_id != self.pos_id or workplace_id != self.workplace_id or row_day != self.business_day:
                continue
            try:
                invoice_date = parse_agora_datetime(row.get("Date"))
            except (TypeError, ValueError):
                candidates.append((row, _("Agora returned an invalid invoice date.")))
                continue
            matched_closeouts = self._invoice_closeout_candidates(invoice_date)
            if len(matched_closeouts) == 1 and matched_closeouts == self:
                candidates.append((row, False))
            elif len(matched_closeouts) > 1 and self in matched_closeouts:
                candidates.append((row, _(
                    "The invoice date matches more than one Agora closeout for this terminal and business day."
                )))
            elif not matched_closeouts and self.search_count([
                    ("pos_config_id", "=", self.pos_config_id.id),
                    ("pos_id", "=", self.pos_id),
                    ("workplace_id", "=", self.workplace_id),
                    ("business_day", "=", self.business_day),
                ]) > 1:
                candidates.append((row, _(
                    "The invoice date does not identify a unique Agora closeout for this terminal and business day."
                )))

        processed_documents = []
        imported_count = 0
        errors = []
        prepared = []
        candidate_refs = [
            (str(row.get("Serie")), str(row.get("Number")))
            for row, _matching_error in candidates
            if row.get("Serie") not in (None, "") and row.get("Number") not in (None, "")
        ]
        duplicate_refs = {
            reference for reference, count in Counter(candidate_refs).items() if count > 1
        }
        for row, matching_error in candidates:
            reference = (str(row.get("Serie")), str(row.get("Number")))
            if reference in duplicate_refs:
                matching_error = _("Agora returned this invoice more than once in the export.")
            try:
                ticket = Ticket._stage_invoice(self, row)
            except (UserError, ValidationError, ValueError, TypeError) as error:
                errors.append(str(error))
                continue
            if ticket.state == "imported" and ticket.pos_order_id:
                if ticket.error_message:
                    errors.append("%s: %s" % (ticket.display_name, ticket.error_message))
                else:
                    processed_documents.append(ticket._processed_document())
                continue
            if ticket.closeout_id != self:
                errors.append("%s: %s" % (
                    ticket.display_name,
                    _("This invoice is already staged against another Agora closeout."),
                ))
                continue
            if matching_error:
                ticket.with_context(_agora_ticket_import=True).write({
                    "state": "error", "error_message": matching_error,
                })
                errors.append("%s: %s" % (ticket.display_name, matching_error))
                continue
            if ticket.pos_order_id:
                errors.append("%s: %s" % (ticket.display_name, ticket.error_message or _(
                    "This invoice already has an Odoo order and needs manual review."
                )))
                continue
            try:
                order_values = ticket._prepare_order_values()
            except (UserError, ValidationError, ValueError, TypeError) as error:
                ticket.with_context(_agora_ticket_import=True).write({
                    "state": "error",
                    "error_message": str(error),
                })
                errors.append("%s: %s" % (ticket.display_name, error))
                continue
            prepared.append((ticket, order_values))

        if self.pos_session_id and self.pos_session_id.state == "closed" and prepared:
            message = _(
                "New simplified invoices cannot be added because the Odoo import session is already closed."
            )
            for ticket, _values in prepared:
                ticket.with_context(_agora_ticket_import=True).write({
                    "state": "error", "error_message": message,
                })
            errors.append(message)
            prepared = []

        session = self.pos_session_id
        if prepared and not session:
            session = self._create_odoo_session()
            self.with_context(_agora_closeout_import=True).write({"pos_session_id": session.id})
        if prepared:
            session.config_id._ensure_agora_order_sequences()

        for ticket, order_values in prepared:
            try:
                with self.env.cr.savepoint():
                    order_values.update({
                        "session_id": session.id,
                        "state": "draft",
                        "date_order": ticket.invoice_datetime or fields.Datetime.now(),
                        "pos_reference": ticket.document_reference,
                        "to_invoice": False,
                        "to_ship": False,
                    })
                    order = self.env["pos.order"].create(order_values)
                    order.action_pos_order_paid()
                    ticket.with_context(_agora_ticket_import=True).write({
                        "pos_order_id": order.id,
                        "state": "imported",
                        "error_message": False,
                    })
                    processed_documents.append(ticket._processed_document())
                    imported_count += 1
            except Exception as error:
                _logger.exception("Failed to create Odoo POS order for Agora invoice %s", ticket.document_reference)
                ticket.with_context(_agora_ticket_import=True).write({
                    "state": "error",
                    "error_message": _("Could not create the Odoo POS order: %(error)s", error=str(error)),
                })
                errors.append("%s: %s" % (ticket.display_name, error))

        if session and session.state != "closed" and session.order_ids:
            try:
                with self.env.cr.savepoint():
                    self._close_odoo_session(session)
            except Exception as error:
                _logger.exception("Failed to close Odoo session for Agora closeout %s", self.agora_id)
                warning = _("Odoo session closing failed: %(error)s", error=str(error))
                self.with_context(_agora_closeout_import=True).write({"processing_warning": warning})
                errors.append(warning)

        if processed_documents and (not session or session.state == "closed"):
            warning = self._notify_agora_processed(processed_documents)
            self.with_context(_agora_closeout_import=True).write({"processing_warning": warning or False})
        elif processed_documents:
            self.with_context(_agora_closeout_import=True).write({
                "processing_warning": _(
                    "Agora was not notified because the Odoo import session is still open. Retry after closing it."
                ),
            })

        message = _("Imported %(count)s simplified invoices.", count=imported_count)
        if errors:
            message += " " + _("%(count)s invoices could not be imported; review their error messages.", count=len(errors))
        notification_type = "warning" if errors else "success"
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Agora Invoice Import"),
                "message": message,
                "type": notification_type,
                "sticky": bool(errors),
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }

    def _create_odoo_session(self):
        self.ensure_one()
        start_at = self.open_datetime or self.close_datetime or fields.Datetime.now()
        session = self.env["pos.session"].sudo().create({
            "config_id": self.pos_config_id.id,
            "user_id": self.env.uid,
            "start_at": start_at,
            "name": _("Agora closeout %(id)s", id=self.agora_id),
        })
        # A v1 imported session records sales and payments only. The Agora
        # closeout is retained separately and must not trigger stock moves or
        # cash profit/loss lines for differences that include later imports.
        session.write({
            "update_stock_at_closing": False,
        })
        return session

    def _close_odoo_session(self, session):
        self.ensure_one()
        cash_method = self.pos_config_id.payment_method_ids.filtered("is_cash_count")[:1]
        cash_total = sum(
            session.order_ids.mapped("payment_ids").filtered(
                lambda payment: payment.payment_method_id == cash_method
            ).mapped("amount")
        )
        previous_session = self.env["pos.session"].search([
            ("config_id", "=", session.config_id.id),
            ("id", "<", session.id),
        ], limit=1)
        previous_cash = previous_session.cash_register_balance_end_real
        cash_movements = sum(session.statement_line_ids.mapped("amount"))
        session.write({
            # Match Odoo's theoretical register balance so closing the native
            # session does not book an artificial gain/loss. Agora's actual
            # count remains visible on the linked closeout record.
            "cash_register_balance_end_real": previous_cash + cash_movements + cash_total,
        })
        session.sudo().action_pos_session_closing_control()
        if self.close_datetime:
            session.write({"stop_at": self.close_datetime})

    def _notify_agora_processed(self, documents):
        self.ensure_one()
        try:
            endpoint, token = self._agora_endpoint(self.pos_config_id, "/api/doc/processed")
            response = requests.post(
                endpoint,
                data=json.dumps(documents, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Api-Token": token,
                    "Accept": "application/json",
                    "Content-Type": "application/json; charset=utf-8",
                },
                timeout=30,
                allow_redirects=False,
            )
        except (requests.exceptions.RequestException, UserError) as error:
            _logger.warning("Could not mark imported Agora invoices as processed: %s", error)
            return _("Odoo imported the invoices, but could not notify Agora that they were processed.")
        if response.status_code not in (200, 201, 204):
            _logger.warning("Agora processed-document endpoint returned HTTP %s", response.status_code)
            return _(
                "Odoo imported the invoices, but Agora returned HTTP %(status)s when marking them processed.",
                status=response.status_code,
            )
        return False

    def action_retry_session_close(self):
        self.ensure_one()
        self._check_manager_access()
        if not self.pos_session_id or self.pos_session_id.state == "closed":
            raise UserError(_("There is no open Odoo import session to close."))
        self._close_odoo_session(self.pos_session_id)
        documents = self.ticket_ids.filtered(
            lambda ticket: ticket.state == "imported" and ticket.pos_order_id
        ).mapped(lambda ticket: ticket._processed_document())
        warning = self._notify_agora_processed(documents) if documents else False
        self.with_context(_agora_closeout_import=True).write({"processing_warning": warning or False})
        return True


class PosAgoraCloseoutBalance(models.Model):
    _name = "pos.agora.closeout.balance"
    _description = "Agora POS Closeout Payment Balance"
    _order = "agora_payment_method_id"
    _check_company_auto = True

    closeout_id = fields.Many2one(
        "pos.agora.closeout", required=True, index=True, ondelete="cascade",
        check_company=True,
    )
    company_id = fields.Many2one(related="closeout_id.company_id", store=True, readonly=True)
    agora_payment_method_id = fields.Integer(string="Agora Payment Method ID", required=True, readonly=True)
    payment_method_id = fields.Many2one(
        "pos.agora.payment.method", string="Agora Payment Method", readonly=True,
        ondelete="set null", check_company=True,
    )
    initial_amount = fields.Monetary(
        string="Initial Amount", currency_field="currency_id", readonly=True,
    )
    expected_end_amount = fields.Monetary(
        string="Expected End Amount", currency_field="currency_id", readonly=True,
    )
    actual_end_amount = fields.Monetary(
        string="Actual End Amount", currency_field="currency_id", readonly=True,
    )
    currency_id = fields.Many2one(related="closeout_id.currency_id", readonly=True)

    _sql_constraints = [
        (
            "pos_agora_closeout_balance_method_unique",
            "unique(closeout_id, agora_payment_method_id)",
            _("A closeout can only contain one balance per Agora payment method."),
        ),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            closeout = self.env["pos.agora.closeout"].browse(values.get("closeout_id"))
            method = self.env["pos.agora.payment.method"].search([
                ("pos_config_id", "=", closeout.pos_config_id.id),
                ("agora_id", "=", values.get("agora_payment_method_id")),
            ], limit=1)
            values["payment_method_id"] = method.id
        return super().create(vals_list)

    @api.constrains("closeout_id", "payment_method_id")
    def _check_payment_method_pos(self):
        for balance in self:
            if (
                balance.payment_method_id
                and balance.payment_method_id.pos_config_id != balance.closeout_id.pos_config_id
            ):
                raise ValidationError(_(
                    "The mapped payment method must belong to the same Agora POS as the closeout."
                ))


class PosAgoraTicket(models.Model):
    _name = "pos.agora.ticket"
    _description = "Imported Agora Simplified Invoice"
    _order = "invoice_datetime desc, id desc"
    _check_company_auto = True
    _rec_name = "document_reference"

    _AGORA_DATA_FIELDS = {
        "pos_config_id", "closeout_id", "serie", "number", "global_id",
        "document_type", "business_day", "invoice_datetime", "pos_id",
        "workplace_id", "total_amount", "tax_amount", "source_payload",
    }

    pos_config_id = fields.Many2one(
        related="closeout_id.pos_config_id", store=True, readonly=True, index=True,
    )
    company_id = fields.Many2one(
        related="closeout_id.company_id", store=True, readonly=True, index=True,
    )
    closeout_id = fields.Many2one(
        "pos.agora.closeout", string="Agora Closeout", required=True,
        index=True, ondelete="restrict", readonly=True, check_company=True,
    )
    serie = fields.Char(string="Agora Series", required=True, readonly=True)
    number = fields.Char(string="Agora Number", required=True, readonly=True)
    document_reference = fields.Char(
        string="Agora Invoice", compute="_compute_document_reference", store=True,
    )
    global_id = fields.Char(string="Agora Global ID", readonly=True, index=True)
    document_type = fields.Selection(
        [("BasicInvoice", "Simplified Invoice"), ("BasicRefund", "Simplified Refund")],
        string="Document Type", required=True, readonly=True,
    )
    business_day = fields.Date(string="Business Day", required=True, readonly=True)
    invoice_datetime = fields.Datetime(string="Invoice Date", readonly=True, index=True)
    pos_id = fields.Integer(string="Agora Terminal ID", readonly=True)
    terminal_lookup_id = fields.Many2one(
        related="closeout_id.terminal_lookup_id", string="Agora Terminal",
        store=True, readonly=True,
    )
    workplace_id = fields.Integer(string="Agora Workplace ID", readonly=True)
    total_amount = fields.Monetary(string="Agora Gross Total", currency_field="currency_id", readonly=True)
    tax_amount = fields.Monetary(string="Agora Tax Total", currency_field="currency_id", readonly=True)
    currency_id = fields.Many2one(related="closeout_id.currency_id", readonly=True)
    source_payload = fields.Text(string="Agora Data", readonly=True)
    state = fields.Selection(
        [("pending", "Pending"), ("imported", "Imported"), ("error", "Error")],
        string="Import Status", default="pending", required=True, readonly=True, index=True,
    )
    error_message = fields.Text(string="Import Error", readonly=True)
    pos_order_id = fields.Many2one(
        "pos.order", string="Odoo POS Order", readonly=True, ondelete="restrict",
        copy=False, check_company=True,
    )

    _sql_constraints = [
        (
            "pos_agora_ticket_document_unique",
            "unique(pos_config_id, serie, number)",
            _("This Agora invoice already exists for this point of sale."),
        ),
        (
            "pos_agora_ticket_order_unique",
            "unique(pos_order_id)",
            _("An Odoo POS order can only be linked to one Agora invoice."),
        ),
    ]

    @api.depends("serie", "number")
    def _compute_document_reference(self):
        for ticket in self:
            ticket.document_reference = "%s/%s" % (ticket.serie or "", ticket.number or "")

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_ticket_import")
        ):
            raise AccessError(_("Imported Agora data can only be changed by updating the import."))
        return super().write(values)

    def unlink(self):
        if any(ticket.pos_order_id for ticket in self):
            raise UserError(_("An imported Agora invoice linked to an Odoo order cannot be deleted."))
        return super().unlink()

    @api.model
    def _stage_invoice(self, closeout, row):
        serie = row.get("Serie")
        number = row.get("Number")
        if serie in (None, "") or number in (None, ""):
            raise UserError(_("Agora returned an invoice without its series or number."))
        serie, number = str(serie), str(number)
        domain = [
            ("pos_config_id", "=", closeout.pos_config_id.id),
            ("serie", "=", serie),
            ("number", "=", number),
        ]
        ticket = self.search(domain, limit=1)
        # Agora adds/changes this acknowledgement timestamp after we notify it;
        # it is not a change to the invoice contents and must not break retries.
        canonical_payload = {key: value for key, value in row.items() if key != "ProcessedDate"}
        encoded_payload = json.dumps(canonical_payload, ensure_ascii=False, sort_keys=True)
        if (
            ticket and not ticket.pos_order_id
            and ticket.closeout_id != closeout
            and ticket.source_payload == encoded_payload
        ):
            return ticket
        if ticket and ticket.pos_order_id:
            if ticket.source_payload != encoded_payload:
                ticket.with_context(_agora_ticket_import=True).write({
                    "state": "error",
                    "error_message": _(
                        "Agora changed this invoice after it was imported. Review it manually; the Odoo order was left unchanged."
                    ),
                })
            else:
                ticket.with_context(_agora_ticket_import=True).write({
                    "state": "imported", "error_message": False,
                })
            return ticket
        try:
            business_day = fields.Date.to_date(row.get("BusinessDay"))
            if not business_day:
                raise UserError(_("Agora did not return a valid business day."))
            invoice_datetime = parse_agora_datetime(row.get("Date"))
            totals = row.get("Totals") or {}
            gross_total = closeout._number(totals.get("GrossAmount"), "Totals.GrossAmount")
            tax_total = (
                closeout._number(totals.get("VatAmount"), "Totals.VatAmount", 0.0)
                + closeout._number(totals.get("SurchargeAmount"), "Totals.SurchargeAmount", 0.0)
            )
            if row.get("DocumentType") == "BasicRefund":
                gross_total = -abs(gross_total)
                tax_total = -abs(tax_total)
            source_pos = row.get("Pos") or {}
            source_workplace = row.get("Workplace") or {}
            values = {
                "closeout_id": closeout.id,
                "serie": serie,
                "number": number,
                "global_id": row.get("GlobalId") or False,
                "document_type": row.get("DocumentType"),
                "business_day": business_day,
                "invoice_datetime": fields.Datetime.to_string(invoice_datetime) if invoice_datetime else False,
                "pos_id": closeout._positive_integer(source_pos.get("Id"), "Pos.Id"),
                "workplace_id": closeout._positive_integer(source_workplace.get("Id"), "Workplace.Id"),
                "total_amount": gross_total,
                "tax_amount": tax_total,
                "source_payload": encoded_payload,
                "state": "pending",
                "error_message": False,
            }
        except (UserError, TypeError, ValueError) as error:
            if not ticket:
                ticket = self.with_context(_agora_ticket_import=True).create({
                    "closeout_id": closeout.id,
                    "serie": serie,
                    "number": number,
                    "global_id": row.get("GlobalId") or False,
                    "document_type": row.get("DocumentType"),
                    "business_day": closeout.business_day,
                    "source_payload": encoded_payload,
                    "state": "error",
                    "error_message": str(error),
                })
            else:
                ticket.with_context(_agora_ticket_import=True).write({
                    "state": "error", "error_message": str(error),
                    "source_payload": encoded_payload,
                })
            return ticket
        if ticket:
            ticket.with_context(_agora_ticket_import=True).write(values)
        else:
            ticket = self.with_context(_agora_ticket_import=True).create(values)
        return ticket

    def _payload(self):
        self.ensure_one()
        try:
            payload = json.loads(self.source_payload or "{}")
        except ValueError as error:
            raise UserError(_("The stored Agora invoice data is invalid.")) from error
        if not isinstance(payload, dict):
            raise UserError(_("The stored Agora invoice data is invalid."))
        return payload

    def _mapped_product(
        self, agora_product_id, sale_format_id=None, line_type="Standard",
        size_id=None, color_id=None,
    ):
        self.ensure_one()
        try:
            agora_product_id = int(agora_product_id)
        except (TypeError, ValueError) as error:
            raise UserError(_("An invoice line has an invalid Agora product ID.")) from error
        product_mapping = self.env["pos.agora.product"].search([
            ("pos_config_id", "=", self.pos_config_id.id),
            ("agora_id", "=", agora_product_id),
        ], limit=1)
        if not product_mapping:
            raise UserError(_(
                "Agora product %(id)s has no Odoo product mapping.", id=agora_product_id,
            ))

        if line_type == "MenuHeader":
            if not product_mapping.is_menu:
                raise UserError(_(
                    "Agora menu header product %(id)s is not mapped as a menu.",
                    id=agora_product_id,
                ))
            # Agora gives menu headers their own SaleFormatId. Menus are mapped
            # as single products, so resolve the header by ProductId only.
            product = product_mapping.product_id
        elif product_mapping.has_sizes_or_colors:
            if product_mapping.is_menu or product_mapping.uses_sale_formats:
                raise UserError(_(
                    "Agora product %(id)s cannot combine menus or sale formats with sizes or colors.",
                    id=agora_product_id,
                ))
            if sale_format_id not in (None, "", 0, "0"):
                try:
                    variant_sale_format_id = int(sale_format_id)
                except (TypeError, ValueError) as error:
                    raise UserError(_(
                        "An invoice line has an invalid Agora sale format ID."
                    )) from error
                if variant_sale_format_id not in (
                    product_mapping.base_sale_format_id or product_mapping.agora_id,
                    product_mapping.agora_id,
                ):
                    raise UserError(_(
                        "Agora sale format %(format)s does not belong to variant product %(product)s.",
                        format=variant_sale_format_id,
                        product=agora_product_id,
                    ))
            product = product_mapping._get_variant_product(
                size_id=size_id,
                color_id=color_id,
            )
        else:
            if product_mapping.is_menu:
                raise UserError(_(
                    "Agora menu %(id)s was exported as a non-header invoice line.",
                    id=agora_product_id,
                ))

            format_mapping = self.env["pos.agora.product.format"]
            if product_mapping.uses_sale_formats:
                if sale_format_id in (None, "", 0, "0"):
                    agora_format_id = product_mapping.base_sale_format_id
                else:
                    try:
                        agora_format_id = int(sale_format_id)
                    except (TypeError, ValueError) as error:
                        raise UserError(_(
                            "An invoice line has an invalid Agora sale format ID."
                        )) from error
                format_mapping = product_mapping.format_ids.filtered(
                    lambda item: item.agora_sale_format_id == agora_format_id
                )[:1]
                if not format_mapping:
                    raise UserError(_(
                        "Agora sale format %(format)s of product %(product)s has no imported mapping.",
                        format=agora_format_id,
                        product=agora_product_id,
                    ))
                if not format_mapping.saleable_as_main and line_type != "MenuItem":
                    raise UserError(_(
                        "Agora sale format %(format)s of product %(product)s cannot be sold as a main product.",
                        format=agora_format_id,
                        product=agora_product_id,
                    ))
                product = format_mapping.product_id
            else:
                if size_id not in (None, "") or color_id not in (None, ""):
                    raise UserError(_(
                        "Agora invoice line contains size or color values for a product without variants."
                    ))
                if sale_format_id not in (None, "", 0, "0"):
                    try:
                        agora_format_id = int(sale_format_id)
                    except (TypeError, ValueError) as error:
                        raise UserError(_(
                            "An invoice line has an invalid Agora sale format ID."
                        )) from error
                    if agora_format_id not in (
                        product_mapping.base_sale_format_id or product_mapping.agora_id,
                        product_mapping.agora_id,
                    ):
                        raise UserError(_(
                            "Agora sale format %(format)s of product %(product)s is not supported.",
                            format=agora_format_id,
                            product=agora_product_id,
                        ))
                product = product_mapping.product_id

        if not product:
            raise UserError(_(
                "Agora product %(id)s has no Odoo product mapping for the selected format.",
                id=agora_product_id,
            ))
        if not product.active or (line_type != "MenuItem" and not product.sale_ok):
            raise UserError(_(
                "Odoo product %(name)s is archived or cannot be sold.", name=product.display_name,
            ))
        return product_mapping, product

    def _source_line_index(self, value, label):
        self.ensure_one()
        number = self.closeout_id._number(value, label)
        if not number.is_integer() or number < 0:
            raise UserError(_("An Agora invoice line index is invalid."))
        return int(number)

    def _mapped_taxes(self, line, apply_surcharge=False):
        self.ensure_one()
        try:
            agora_tax_id = int(line.get("VatId"))
        except (TypeError, ValueError) as error:
            raise UserError(_("An invoice line has an invalid Agora VAT ID.")) from error
        mapping = self.env["pos.agora.tax"].search([
            ("pos_config_id", "=", self.pos_config_id.id),
            ("agora_id", "=", agora_tax_id),
        ], limit=1)
        if not mapping or not mapping.odoo_tax_id:
            raise UserError(_("Agora tax %(id)s has no Odoo VAT mapping.", id=agora_tax_id))
        vat_rate = self.closeout_id._number(line.get("VatRate"), "VatRate")
        if float_compare(mapping.vat_rate, vat_rate, precision_digits=6) != 0:
            raise UserError(_(
                "Agora VAT rate %(rate)s on this invoice does not match mapping %(id)s.",
                rate=vat_rate, id=agora_tax_id,
            ))
        if (
            mapping.odoo_tax_id.amount_type != "percent"
            or float_compare(mapping.odoo_tax_id.amount, vat_rate * 100, precision_digits=4) != 0
        ):
            raise UserError(_("Agora tax %(id)s does not have a valid Odoo VAT mapping.", id=agora_tax_id))
        taxes = mapping.odoo_tax_id
        surcharge_rate = self.closeout_id._number(
            line.get("SurchargeRate"), "SurchargeRate", 0.0,
        )
        # SurchargeRate describes the surcharge configured on the Agora tax.
        # Whether it applies to this invoice depends on Customer.ApplySurcharge.
        if apply_surcharge and not float_is_zero(surcharge_rate, precision_digits=6):
            if not mapping.odoo_surcharge_tax_id:
                raise UserError(_("Agora tax %(id)s has no Odoo surcharge mapping.", id=agora_tax_id))
            if float_compare(mapping.surcharge_rate, surcharge_rate, precision_digits=6) != 0:
                raise UserError(_(
                    "Agora surcharge rate %(rate)s on this invoice does not match mapping %(id)s.",
                    rate=surcharge_rate, id=agora_tax_id,
                ))
            if (
                mapping.odoo_surcharge_tax_id.amount_type != "percent"
                or float_compare(mapping.odoo_surcharge_tax_id.amount, surcharge_rate * 100, precision_digits=4) != 0
            ):
                raise UserError(_("Agora tax %(id)s does not have a valid Odoo surcharge mapping.", id=agora_tax_id))
            taxes |= mapping.odoo_surcharge_tax_id
        for tax in taxes:
            if not tax.active or tax.company_id != self.company_id or tax.type_tax_use != "sale" or tax.amount_type != "percent":
                raise UserError(_("Mapped Odoo taxes must be active percentage taxes for this POS company."))
        return taxes

    def _prepare_order_values(self):
        self.ensure_one()
        payload = self._payload()
        document_type = payload.get("DocumentType")
        if document_type not in ("BasicInvoice", "BasicRefund"):
            raise UserError(_("Only simplified invoices and simplified refunds can be imported."))
        invoice_date = parse_agora_datetime(payload.get("Date"))
        if not invoice_date:
            raise UserError(_("Agora did not return a valid invoice date."))
        items = payload.get("InvoiceItems")
        if not isinstance(items, list) or not items:
            raise UserError(_("The invoice does not contain any ticket lines."))
        customer = payload.get("Customer")
        customer_is_assigned = customer is not None
        if customer_is_assigned and not isinstance(customer, dict):
            raise UserError(_("Agora returned invalid customer information for this invoice."))
        if customer is None:
            customer = {}
        customer_partner = self.env["res.partner"]
        if customer_is_assigned:
            agora_customer_id = customer.get("Id")
            if (
                isinstance(agora_customer_id, bool)
                or not isinstance(agora_customer_id, int)
                or agora_customer_id <= 0
            ):
                raise UserError(_(
                    "Agora returned an invalid customer ID for this invoice."
                ))
            customer_mapping = self.env["pos.agora.customer"].search([
                ("pos_config_id", "=", self.pos_config_id.id),
                ("agora_id", "=", agora_customer_id),
            ], limit=1)
            if not customer_mapping:
                raise UserError(_(
                    "Agora customer %(id)s has not been imported for this point of sale.",
                    id=agora_customer_id,
                ))
            if not customer_mapping.partner_id:
                raise UserError(_(
                    "Agora customer %(id)s has no mapped Odoo contact.",
                    id=agora_customer_id,
                ))
            customer_partner = customer_mapping.partner_id
        agora_user = payload.get("User")
        employee_id = False
        if agora_user is not None:
            if not isinstance(agora_user, dict):
                raise UserError(_("Agora returned invalid user information for this invoice."))
            agora_user_id = agora_user.get("Id")
            if (
                isinstance(agora_user_id, bool)
                or not isinstance(agora_user_id, int)
                or agora_user_id <= 0
            ):
                raise UserError(_("Agora returned an invalid user ID for this invoice."))
            user_mapping = self.env["pos.agora.user"].search([
                ("pos_config_id", "=", self.pos_config_id.id),
                ("agora_id", "=", agora_user_id),
            ], limit=1)
            if not user_mapping:
                raise UserError(_(
                    "Agora user %(id)s has not been imported for this point of sale.",
                    id=agora_user_id,
                ))
            if not user_mapping.employee_id:
                raise UserError(_(
                    "Agora user %(id)s has no mapped Odoo employee.",
                    id=agora_user_id,
                ))
            employee_id = user_mapping.employee_id.id
        apply_surcharge = self.closeout_id._boolean(
            customer.get("ApplySurcharge", False), "Customer.ApplySurcharge",
        )

        config = self.pos_config_id
        if not config.pricelist_id:
            raise UserError(_("Set a default pricelist on the Agora POS before importing invoices."))
        currency = config.currency_id
        fiscal_position = config.default_fiscal_position_id
        line_values = []
        calculated_total = 0.0
        calculated_tax = 0.0
        for item in items:
            if not isinstance(item, dict) or item.get("ContentType") != "T":
                raise UserError(_("Only ticket content is supported in simplified invoices."))
            for charge_field in ("SuggestedTip", "ServiceCharge"):
                charge = item.get(charge_field)
                if isinstance(charge, dict) and any(
                    not float_is_zero(
                        self.closeout_id._number(charge.get(key), "%s.%s" % (charge_field, key), 0.0),
                        precision_digits=6,
                    )
                    for key in ("Rate", "Percentage", "Amount")
                    if charge.get(key) not in (None, "")
                ):
                    raise UserError(_("Ticket tips and service charges are not supported in this import."))
            if item.get("Discounts"):
                discounts = item.get("Discounts") or {}
                if not float_is_zero(float(discounts.get("DiscountRate") or 0), precision_digits=6) or not float_is_zero(float(discounts.get("CashDiscount") or 0), precision_rounding=currency.rounding):
                    raise UserError(_("Document-level discounts are not supported in this import."))
            item_includes_tax = self.closeout_id._boolean(
                item.get("VatIncluded", payload.get("VatIncluded", False)), "VatIncluded",
            )
            lines = item.get("Lines")
            if not isinstance(lines, list) or not lines:
                raise UserError(_("A ticket in the invoice does not contain any lines."))
            menu_headers_by_index = {}
            if any(
                isinstance(source_line, dict)
                and source_line.get("Type") in ("MenuHeader", "MenuItem")
                for source_line in lines
            ):
                lines_by_index = {}
                for source_line in lines:
                    if not isinstance(source_line, dict):
                        raise UserError(_("Agora returned an invalid invoice line."))
                    line_type = source_line.get("Type", "Standard")
                    if line_type not in ("Standard", "MenuHeader", "MenuItem"):
                        raise UserError(_(
                            "Agora invoice line type %(type)s is not supported.",
                            type=line_type,
                        ))
                    line_index = self._source_line_index(
                        source_line.get("Index"), "Lines.Index"
                    )
                    if line_index in lines_by_index:
                        raise UserError(_(
                            "Agora returned duplicate invoice line index %(index)s.",
                            index=line_index,
                        ))
                    lines_by_index[line_index] = source_line
                    if line_type == "MenuHeader":
                        menu_headers_by_index[line_index] = source_line

                for source_line in lines:
                    if source_line.get("Type", "Standard") != "MenuItem":
                        continue
                    parent_index = self._source_line_index(
                        source_line.get("ParentIndex"), "Lines.ParentIndex"
                    )
                    parent_line = lines_by_index.get(parent_index)
                    if not parent_line or parent_line.get("Type") != "MenuHeader":
                        raise UserError(_(
                            "Menu item at index %(index)s has no matching menu header.",
                            index=source_line.get("Index"),
                        ))
            for source_line in lines:
                if not isinstance(source_line, dict):
                    raise UserError(_("Agora returned an invalid invoice line."))
                line_type = source_line.get("Type", "Standard")
                if line_type not in ("Standard", "MenuHeader", "MenuItem"):
                    raise UserError(_(
                        "Agora invoice line type %(type)s is not supported.",
                        type=line_type,
                    ))
                customer_note_parts = []
                preparation_notes = source_line.get("Notes")
                if preparation_notes:
                    customer_note_parts.append(_(
                        "Preparation notes: %(notes)s", notes=str(preparation_notes).strip(),
                    ))
                lot_number = source_line.get("LotNumber")
                if lot_number not in (None, ""):
                    if (
                        isinstance(lot_number, bool)
                        or not isinstance(lot_number, (str, int, float))
                        or isinstance(lot_number, float) and not math.isfinite(lot_number)
                    ):
                        raise UserError(_(
                            "Lot number on an Agora invoice line is invalid."
                        ))
                    lot_number = str(lot_number).strip()
                    if lot_number:
                        customer_note_parts.append(_(
                            "Lot: %(number)s", number=lot_number,
                        ))
                raw_addins = source_line.get("Addins") or []
                if isinstance(raw_addins, dict):
                    raw_addins = [raw_addins]
                if not isinstance(raw_addins, list):
                    raise UserError(_("Agora returned invalid add-ons for an invoice line."))
                addin_names = []
                for addin in raw_addins:
                    if not isinstance(addin, dict):
                        continue
                    product_name = addin.get("ProductName") or ""
                    sale_format_name = addin.get("SaleFormatName") or ""
                    if product_name and sale_format_name and sale_format_name != product_name:
                        addin_name = _(
                            "%(product)s (%(format)s)",
                            product=product_name,
                            format=sale_format_name,
                        )
                    else:
                        addin_name = product_name or sale_format_name
                    if addin_name:
                        addin_names.append(str(addin_name).strip())
                sale_format_id = source_line.get("SaleFormatId")
                product_mapping, product = self._mapped_product(
                    source_line.get("ProductId"),
                    sale_format_id,
                    line_type=line_type,
                    size_id=source_line.get("SizeId"),
                    color_id=source_line.get("ColorId"),
                )
                if line_type == "MenuItem":
                    parent_index = self._source_line_index(
                        source_line.get("ParentIndex"), "Lines.ParentIndex"
                    )
                    parent_line = menu_headers_by_index[parent_index]
                    parent_menu_name = parent_line.get("ProductName") or parent_line.get(
                        "ProductId"
                    )
                    menu_group = str(source_line.get("MenuGroup") or "").strip()
                    if menu_group:
                        customer_note_parts.append(_(
                            "Menu: %(menu)s; group: %(group)s",
                            menu=parent_menu_name,
                            group=menu_group,
                        ))
                    else:
                        customer_note_parts.append(_(
                            "Menu: %(menu)s", menu=parent_menu_name,
                        ))
                elif line_type == "Standard" and (
                    not product_mapping.uses_sale_formats
                    and not product_mapping.saleable_as_main
                ):
                    raise UserError(_(
                        "Agora product %(name)s uses menus or cannot be sold directly.",
                        name=product_mapping.name,
                    ))
                taxes = self._mapped_taxes(source_line, apply_surcharge=apply_surcharge)
                applied_taxes = fiscal_position.map_tax(taxes) if fiscal_position else taxes
                quantity = self.closeout_id._number(source_line.get("Quantity"), "Quantity")
                if float_is_zero(quantity, precision_digits=6):
                    raise UserError(_("Invoice lines with a quantity of zero cannot be imported."))
                source_line_total = self.closeout_id._number(source_line.get("TotalAmount"), "TotalAmount")
                if document_type == "BasicRefund":
                    quantity = -abs(quantity)
                    source_line_total = -abs(source_line_total)
                unit_total = abs(source_line_total / quantity)
                reference = applied_taxes.compute_all(
                    1.0, currency, 1.0, product=product, partner=False,
                )
                reference_total = reference["total_included"] if item_includes_tax else reference["total_excluded"]
                if float_is_zero(reference_total, precision_digits=8):
                    raise UserError(_("Mapped tax computation returned a zero unit amount."))
                price_unit = unit_total / reference_total
                computed = applied_taxes.compute_all(
                    price_unit, currency, quantity, product=product, partner=False,
                )
                computed_source_total = computed["total_included"] if item_includes_tax else computed["total_excluded"]
                if float_compare(
                    abs(computed_source_total), abs(source_line_total),
                    precision_rounding=currency.rounding,
                ) != 0:
                    raise UserError(_(
                        "The tax configuration for product %(product)s cannot reproduce the Agora invoice amount.",
                        product=product.display_name,
                    ))
                line_values.append((0, 0, {
                    "product_id": product.id,
                    "full_product_name": product.display_name,
                    "qty": quantity,
                    "price_unit": price_unit,
                    "discount": 0.0,
                    "tax_ids": [(6, 0, taxes.ids)],
                    "price_subtotal": computed["total_excluded"],
                    "price_subtotal_incl": computed["total_included"],
                    "customer_note": "; ".join(customer_note_parts) or False,
                }))
                # Odoo 16 requires product_id on every POS order line and has
                # no native comment line type. Keep a zero-value line anchored
                # to its parent product and mark it as a note for the UI.
                for addin_name in addin_names:
                    line_values.append((0, 0, {
                        "display_type": "line_note",
                        "product_id": product.id,
                        "full_product_name": addin_name,
                        "qty": 0.0,
                        # Matching the parent price keeps POS sales detail
                        # grouping unchanged; the zero quantity keeps amounts
                        # and taxes unchanged.
                        "price_unit": price_unit,
                        "discount": 0.0,
                        "tax_ids": [(6, 0, taxes.ids)],
                        "price_subtotal": 0.0,
                        "price_subtotal_incl": 0.0,
                        "customer_note": False,
                        "is_total_cost_computed": True,
                    }))
                calculated_total += computed["total_included"]
                calculated_tax += computed["total_included"] - computed["total_excluded"]

        invoice_totals = payload.get("Totals") or {}
        source_gross = self.closeout_id._number(invoice_totals.get("GrossAmount"), "Totals.GrossAmount")
        if document_type == "BasicRefund":
            source_gross = -abs(source_gross)
        if float_compare(calculated_total, source_gross, precision_rounding=currency.rounding) != 0:
            raise UserError(_(
                "The imported lines total %(lines)s but Agora reports %(invoice)s. Check discounts, add-ons, and tax mappings.",
                lines=calculated_total, invoice=source_gross,
            ))

        payments = payload.get("Payments") or []
        if not isinstance(payments, list):
            raise UserError(_("Agora returned invalid payment details."))
        payment_values = []
        for payment in payments:
            try:
                agora_method_id = int(payment.get("MethodId"))
            except (AttributeError, TypeError, ValueError) as error:
                raise UserError(_("An invoice payment has an invalid Agora method ID.")) from error
            payment_mapping = self.env["pos.agora.payment.method"].search([
                ("pos_config_id", "=", config.id),
                ("agora_id", "=", agora_method_id),
            ], limit=1)
            odoo_method = payment_mapping.odoo_payment_method_id
            if (
                not odoo_method
                or not odoo_method.active
                or odoo_method not in config.payment_method_ids
            ):
                raise UserError(_("Agora payment method %(id)s has no valid Odoo mapping on this POS.", id=agora_method_id))
            if odoo_method.type == "pay_later" and not customer_partner:
                raise UserError(_(
                    "Odoo payment method %(name)s requires an invoice with a mapped customer.",
                    name=odoo_method.display_name,
                ))
            if odoo_method.split_transactions:
                raise UserError(_(
                    "Odoo payment method %(name)s uses split transactions, which are not supported for this import.",
                    name=odoo_method.display_name,
                ))
            tip = self.closeout_id._number(payment.get("Tip"), "Payments.Tip", 0.0)
            if not float_is_zero(tip, precision_rounding=currency.rounding):
                raise UserError(_("Tips are not supported in this import."))
            amount = self.closeout_id._number(payment.get("Amount"), "Payments.Amount")
            if document_type == "BasicRefund":
                amount = -abs(amount)
            payment_datetime = parse_agora_datetime(payment.get("Date")) or invoice_date or fields.Datetime.now()
            payment_values.append((0, 0, {
                "payment_method_id": odoo_method.id,
                "amount": amount,
                "payment_date": fields.Datetime.to_string(payment_datetime),
            }))
        paid_amount = sum(line[2]["amount"] for line in payment_values)
        if float_compare(paid_amount, calculated_total, precision_rounding=currency.rounding) != 0:
            raise UserError(_(
                "Agora payments total %(payments)s but the invoice total is %(invoice)s.",
                payments=paid_amount, invoice=calculated_total,
            ))

        return {
            "partner_id": customer_partner.id or False,
            "employee_id": employee_id,
            "lines": line_values,
            "payment_ids": payment_values,
            "pricelist_id": config.pricelist_id.id,
            "fiscal_position_id": fiscal_position.id,
            "company_id": config.company_id.id,
            "amount_total": calculated_total,
            "amount_tax": calculated_tax,
            "amount_paid": paid_amount,
            "amount_return": sum(value[2]["amount"] for value in payment_values if value[2]["amount"] < 0),
            "is_tipped": False,
            "tip_amount": 0.0,
        }

    def _processed_document(self):
        self.ensure_one()
        try:
            number = int(self.number)
        except (TypeError, ValueError):
            number = self.number
        return {"Serie": self.serie, "Number": number}
