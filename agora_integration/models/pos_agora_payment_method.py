import math
from urllib.parse import urljoin, urlsplit

import requests

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class PosAgoraPaymentMethod(models.Model):
    _name = "pos.agora.payment.method"
    _description = "Imported Agora Payment Method"
    _order = "pos_config_id, agora_id"
    _check_company_auto = True
    _rec_name = "name"

    _AGORA_DATA_FIELDS = {
        "pos_config_id",
        "agora_id",
        "name",
        "give_change",
        "include_in_balance",
        "include_tip_in_balance",
        "open_cash_drawer",
        "register_tip",
        "allow_overpaid",
        "allow_extra_information",
        "is_valid_for_sale",
        "is_valid_for_purchase",
        "is_valid_for_phone_order",
        "extract_tip_from_cashdrawer",
        "priority",
        "require_customer",
        "required_customer_type_id",
        "is_valid_for_refund",
        "is_refund_voucher",
        "button_text",
        "color",
        "max_allowed_payment",
        "is_synthetic",
        "present_in_last_import",
        "last_imported_at",
    }

    pos_config_id = fields.Many2one(
        "pos.config",
        string="Agora Point of Sale",
        required=True,
        index=True,
        ondelete="cascade",
        readonly=True,
        domain=[("is_agora", "=", True)],
    )
    company_id = fields.Many2one(
        related="pos_config_id.company_id",
        string="Company",
        store=True,
        readonly=True,
        index=True,
    )
    agora_id = fields.Integer(
        string="Agora ID",
        required=True,
        readonly=True,
        group_operator=False,
    )
    is_default_cash = fields.Boolean(
        string="Agora Fixed Cash Method",
        compute="_compute_is_default_cash",
    )
    name = fields.Char(string="Name in Agora", required=True, readonly=True)
    give_change = fields.Boolean(string="Returns Change", readonly=True)
    include_in_balance = fields.Boolean(string="Included in Cash Count", readonly=True)
    include_tip_in_balance = fields.Boolean(
        string="Tip Included in Cash Count", readonly=True
    )
    open_cash_drawer = fields.Boolean(string="Open Cash Drawer", readonly=True)
    register_tip = fields.Boolean(string="Register Tip", readonly=True)
    allow_overpaid = fields.Boolean(string="Allows Overpayment", readonly=True)
    allow_extra_information = fields.Boolean(
        string="Allows Additional Information", readonly=True
    )
    is_valid_for_sale = fields.Boolean(string="Valid for Sales", readonly=True)
    is_valid_for_purchase = fields.Boolean(
        string="Valid for Purchases", readonly=True
    )
    is_valid_for_phone_order = fields.Boolean(
        string="Valid for Phone Orders", readonly=True
    )
    extract_tip_from_cashdrawer = fields.Boolean(
        string="Deduct Tip from Cash Drawer", readonly=True
    )
    priority = fields.Integer(string="Priority", readonly=True, group_operator=False)
    require_customer = fields.Boolean(string="Requires Customer", readonly=True)
    required_customer_type_id = fields.Integer(
        string="Required Customer Type ID", readonly=True, group_operator=False
    )
    is_valid_for_refund = fields.Boolean(
        string="Valid for Refunds", readonly=True
    )
    is_refund_voucher = fields.Boolean(string="Refund Voucher", readonly=True)
    button_text = fields.Char(string="Button Text in Agora", readonly=True)
    color = fields.Char(string="Color in Agora", readonly=True)
    max_allowed_payment = fields.Float(
        string="Maximum Amount", digits=(16, 6), readonly=True, group_operator=False
    )
    is_synthetic = fields.Boolean(
        string="Added by the module because Agora did not return it",
        readonly=True,
        default=False,
    )
    present_in_last_import = fields.Boolean(
        string="Available in the Last Import",
        default=True,
        readonly=True,
        help=(
            "Agora's fixed cash method remains available even if the API does not "
            "return it, so it can be mapped to Odoo."
        ),
    )
    last_imported_at = fields.Datetime(
        string="Last Import", readonly=True, copy=False
    )
    odoo_payment_method_id = fields.Many2one(
        "pos.payment.method",
        string="Odoo Payment Method",
        check_company=True,
        ondelete="set null",
        domain=(
            "[('config_ids', 'in', [pos_config_id]), ('company_id', '=', company_id), "
            "('active', '=', True)]"
        ),
    )
    mapping_status = fields.Selection(
        [
            ("unmapped", _("Pending Mapping")),
            ("mapped", _("Mapped")),
            ("invalid", _("Unavailable in POS")),
            ("missing", _("Not Returned in the Last Import")),
        ],
        string="Mapping Status",
        compute="_compute_mapping_status",
        store=True,
    )

    _sql_constraints = [
        (
            "pos_agora_payment_method_id_unique",
            "unique(pos_config_id, agora_id)",
            _("This Agora payment method already exists for this point of sale."),
        ),
        (
            "pos_agora_payment_method_id_positive",
            "check(agora_id > 0)",
            _("An Agora payment method ID must be greater than zero."),
        ),
        (
            "pos_agora_payment_method_odoo_unique",
            "unique(pos_config_id, odoo_payment_method_id)",
            _("An Odoo payment method can only be assigned to one Agora method on the same POS."),
        ),
    ]

    @api.depends("agora_id")
    def _compute_is_default_cash(self):
        for payment_method in self:
            payment_method.is_default_cash = payment_method.agora_id == 1

    @api.depends(
        "present_in_last_import",
        "odoo_payment_method_id",
        "odoo_payment_method_id.active",
        "odoo_payment_method_id.config_ids",
        "pos_config_id.payment_method_ids",
    )
    def _compute_mapping_status(self):
        for payment_method in self:
            target = payment_method.odoo_payment_method_id
            if not payment_method.present_in_last_import:
                payment_method.mapping_status = "missing"
            elif not target:
                payment_method.mapping_status = "unmapped"
            elif (
                not target.active
                or target not in payment_method.pos_config_id.payment_method_ids
            ):
                payment_method.mapping_status = "invalid"
            else:
                payment_method.mapping_status = "mapped"

    @api.constrains("pos_config_id", "odoo_payment_method_id", "company_id")
    def _check_odoo_payment_method(self):
        for record in self:
            if record.pos_config_id and not record.pos_config_id.is_agora:
                raise ValidationError(_(
                    "Agora payment methods must belong to a POS configured for Agora."
                ))
            target = record.odoo_payment_method_id
            if not target:
                continue
            if target.company_id != record.company_id:
                raise ValidationError(_(
                    "The Odoo payment method must belong to the POS company."
                ))
            if target not in record.pos_config_id.payment_method_ids:
                raise ValidationError(_(
                    "The Odoo payment method must be selected on the same POS."
                ))
            if not target.active:
                raise ValidationError(_(
                    "Archived Odoo payment methods cannot be mapped."
                ))

    def write(self, values):
        if (
            self._AGORA_DATA_FIELDS.intersection(values)
            and not self.env.context.get("_agora_payment_method_import")
        ):
            raise AccessError(_("Imported Agora data can only be changed by updating the import."))
        return super().write(values)

    def unlink(self):
        if not self.env.context.get("_agora_payment_method_import"):
            if any(record.odoo_payment_method_id for record in self):
                raise UserError(_(
                    "An Agora payment method that is mapped cannot be deleted."
                ))
            if any(record.present_in_last_import for record in self):
                raise UserError(_(
                    "Only Agora methods absent from the last import and not mapped "
                    "can be deleted."
                ))
        return super().unlink()

    @api.model
    def import_from_pos_config(self, pos_config, replace_existing=False):
        """Import payment methods, preserving mappings for methods no longer returned."""
        pos_config.ensure_one()
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("Only point of sale managers can import Agora payment methods."))
        pos_config.check_access_rights("read")
        pos_config.check_access_rule("read")
        if not pos_config.sudo().is_agora:
            raise UserError(_(
                "The selected point of sale is not configured for Agora."
            ))

        pos_config = pos_config.sudo()
        base_url = (pos_config.agora_api_url or "").strip()
        token = (pos_config.agora_api_token or "").strip()
        parsed_url = urlsplit(base_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise UserError(_(
                "Enter a valid HTTP or HTTPS URL in the POS settings."
            ))
        if not token:
            raise UserError(_(
                "Enter the Agora API token in the POS settings."
            ))

        endpoint = urljoin(base_url.rstrip("/") + "/", "/api/export-master/")
        try:
            response = requests.get(
                endpoint,
                params={"filter": "PaymentMethods"},
                headers={"Api-Token": token, "Accept": "application/json"},
                timeout=20,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout as error:
            raise UserError(_(
                "Timed out while querying Agora payment methods."
            )) from error
        except requests.exceptions.RequestException as error:
            raise UserError(_(
                "Could not query the Agora API to import payment methods."
            )) from error

        if response.status_code != 200:
            if response.status_code in (401, 403):
                message = _(
                    "Agora rejected the API token (HTTP %(status)s).",
                    status=response.status_code,
                )
            else:
                message = _(
                    "The Agora server returned HTTP status %(status)s.",
                    status=response.status_code,
                )
            raise UserError(message)

        try:
            payload = response.json()
        except ValueError as error:
            raise UserError(_(
                "The Agora response does not contain a valid JSON document."
            )) from error

        rows = payload.get("PaymentMethods") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise UserError(_("The Agora response does not contain the 'PaymentMethods' list."))

        normalized_rows = []
        seen_ids = set()
        for row in rows:
            values = self._normalize_agora_payment_method(row)
            if values["agora_id"] in seen_ids:
                raise UserError(_(
                    "Agora returned payment method ID %(id)s more than once.",
                    id=values["agora_id"],
                ))
            seen_ids.add(values["agora_id"])
            normalized_rows.append(values)

        # Agora's built-in cash payment method (Id=1) is fixed and may be
        # omitted from export-master. Keep it in the mapping catalog regardless.
        if 1 not in seen_ids:
            default_cash = self._normalize_agora_payment_method({
                "Id": 1,
                "Name": _("Cash"),
            })
            default_cash["is_synthetic"] = True
            normalized_rows.append(default_cash)
            seen_ids.add(1)

        PaymentMethod = self.sudo().with_context(
            _agora_payment_method_import=True
        )
        existing = PaymentMethod.search([("pos_config_id", "=", pos_config.id)])
        existing_by_id = {method.agora_id: method for method in existing}
        if replace_existing:
            existing.unlink()
            existing_by_id = {}
        else:
            existing.with_context(_agora_payment_method_import=True).write({
                "present_in_last_import": False,
            })

        imported_at = fields.Datetime.now()
        created_count = 0
        updated_count = 0
        for values in normalized_rows:
            values.update({
                "pos_config_id": pos_config.id,
                "present_in_last_import": True,
                "last_imported_at": imported_at,
            })
            existing_method = existing_by_id.get(values["agora_id"])
            if existing_method:
                existing_method.with_context(
                    _agora_payment_method_import=True
                ).write(values)
                updated_count += 1
            else:
                PaymentMethod.create(values)
                created_count += 1

        missing_count = 0 if replace_existing else len(existing.filtered(
            lambda method: method.agora_id not in seen_ids
        ))
        return {
            "created": created_count,
            "updated": updated_count,
            "not_returned": missing_count,
        }

    @api.model
    def _normalize_agora_payment_method(self, row):
        if not isinstance(row, dict):
            raise UserError(_(
                "Agora returned a payment method with an invalid format."
            ))
        agora_id = row.get("Id")
        if isinstance(agora_id, bool) or not isinstance(agora_id, int) or agora_id <= 0:
            raise UserError(_(
                "The ID of a payment method returned by Agora is invalid."
            ))
        name = row.get("Name")
        if not isinstance(name, str) or not name.strip():
            raise UserError(_(
                "The name of payment method ID %(id)s is invalid.",
                id=agora_id,
            ))

        values = {"agora_id": agora_id, "name": name.strip(), "is_synthetic": False}
        boolean_fields = {
            "GiveChange": "give_change",
            "IncludeInBalance": "include_in_balance",
            "IncludeTipInBalance": "include_tip_in_balance",
            "OpenCashDrawer": "open_cash_drawer",
            "RegisterTip": "register_tip",
            "AllowOverPaid": "allow_overpaid",
            "AllowExtraInformation": "allow_extra_information",
            "IsValidForSale": "is_valid_for_sale",
            "IsValidForPurchase": "is_valid_for_purchase",
            "IsValidForPhoneOrder": "is_valid_for_phone_order",
            "ExtractTipFromCashdrawer": "extract_tip_from_cashdrawer",
            "RequireCustomer": "require_customer",
            "IsValidForRefund": "is_valid_for_refund",
            "IsRefundVoucher": "is_refund_voucher",
        }
        for source_field, target_field in boolean_fields.items():
            values[target_field] = self._normalize_optional_boolean(
                row.get(source_field), source_field, agora_id
            )

        values.update({
            "priority": self._normalize_optional_integer(
                row.get("Priority"), "Priority", agora_id
            ) or 0,
            "required_customer_type_id": self._normalize_optional_integer(
                row.get("RequiredCustomerTypeId"), "RequiredCustomerTypeId", agora_id
            ) or 0,
            "button_text": self._normalize_optional_text(
                row.get("ButtonText"), "ButtonText", agora_id
            ),
            "color": self._normalize_optional_text(
                row.get("Color"), "Color", agora_id
            ),
            "max_allowed_payment": self._normalize_optional_amount(
                row.get("MaxAllowedPayment"), agora_id
            ),
        })
        return values

    @api.model
    def _normalize_optional_boolean(self, value, field_name, agora_id):
        if value in (None, ""):
            return False
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise UserError(_(
            "Field %(field)s of payment method %(id)s is invalid.",
            field=field_name,
            id=agora_id,
        ))

    @api.model
    def _normalize_optional_integer(self, value, field_name, agora_id):
        if value in (None, ""):
            return False
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise UserError(_(
                "Field %(field)s of payment method %(id)s is invalid.",
                field=field_name,
                id=agora_id,
            ))
        return value

    @api.model
    def _normalize_optional_text(self, value, field_name, agora_id):
        if value in (None, ""):
            return False
        if not isinstance(value, str):
            raise UserError(_(
                "Field %(field)s of payment method %(id)s is invalid.",
                field=field_name,
                id=agora_id,
            ))
        return value.strip() or False

    @api.model
    def _normalize_optional_amount(self, value, agora_id):
        if value in (None, ""):
            return 0.0
        if isinstance(value, bool):
            raise UserError(_(
                "Maximum amount of payment method %(id)s is invalid.",
                id=agora_id,
            ))
        try:
            amount = float(value)
        except (TypeError, ValueError) as error:
            raise UserError(_(
                "Maximum amount of payment method %(id)s is invalid.",
                id=agora_id,
            )) from error
        if not math.isfinite(amount) or amount < 0:
            raise UserError(_(
                "Maximum amount of payment method %(id)s is invalid.",
                id=agora_id,
            ))
        return amount

    def action_open_create_odoo_payment_method(self):
        self.ensure_one()
        self._check_manager_access()
        if not self.present_in_last_import:
            raise UserError(_(
                "An Odoo payment method cannot be created for an Agora method "
                "not returned in the last import."
            ))
        if self.odoo_payment_method_id:
            raise UserError(_("This payment method is already mapped."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Create Odoo Payment Method"),
            "res_model": "pos.agora.payment.method.create.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                **self.env.context,
                "default_agora_payment_method_id": self.id,
                "default_pos_config_id": self.pos_config_id.id,
                "default_name": self.name,
            },
        }

    def _check_manager_access(self):
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("Only point of sale managers can manage Agora payment methods."))
