import logging

from odoo import _, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# Estados de MODO que cierran una orden de pago de cobro.
APPROVED_STATUSES = ("ACCEPTED", "APPROVED")
REJECTED_STATUSES = ("REJECTED",)
FINAL_STATUSES = APPROVED_STATUSES + REJECTED_STATUSES + ("REFUNDED", "PARTIAL_REFUND")


class PosModoRequest(models.Model):
    _name = "pos.modo.request"
    _description = "MODO payment request made from the POS"
    _order = "id desc"

    _request_id_uniq = models.Constraint("unique(request_id)", "The MODO payment request id must be unique.")

    request_id = fields.Char(string="MODO payment request", required=True, readonly=True, index=True)
    external_intention_id = fields.Char(readonly=True)
    payment_method_id = fields.Many2one("pos.payment.method", required=True, readonly=True, ondelete="restrict")
    provider_id = fields.Many2one("payment.provider", required=True, readonly=True, ondelete="restrict")
    config_id = fields.Many2one("pos.config", required=True, readonly=True, ondelete="cascade")
    order_uuid = fields.Char(string="POS order UUID", required=True, readonly=True)
    amount = fields.Float(readonly=True)
    cc_code = fields.Char(readonly=True)
    paid_amount = fields.Float(readonly=True)
    state = fields.Selection(
        selection=[
            ("pending", "Pending"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("cancelled", "Cancelled"),
            ("error", "Error"),
        ],
        default="pending",
        required=True,
        readonly=True,
        index=True,
    )
    state_message = fields.Char(readonly=True)

    # === MODO API === #

    def _modo_fetch_data(self):
        """Query `GET /v2/payment-requests/{id}/data` and check it belongs to this request.

        :return: The payment data, or None if the answer is about another payment request.
        :raise ValidationError: If the query fails (e.g. the payment has no result yet).
        """
        self.ensure_one()
        data = self.provider_id.sudo()._send_api_request(
            "GET",
            f"/v2/payment-requests/{self.request_id}/data",
        )
        transaction_data = data.get("transaction_data") or {}
        returned_ids = {data.get("id"), transaction_data.get("payment_request_id")} - {None}
        if returned_ids != {self.request_id}:
            _logger.warning(
                "MODO answered with another payment request for %s (expected %s, got %s).",
                self.external_intention_id,
                self.request_id,
                returned_ids,
            )
            return None
        return data

    def _modo_apply_data(self, data):
        """Update the state from verified payment data. Final states are never overwritten."""
        self.ensure_one()
        if self.state != "pending" or not data or data.get("id") != self.request_id:
            return
        status = (data.get("status") or "").upper()
        if status in APPROVED_STATUSES:
            self._modo_validate_and_approve(data)
        elif status in REJECTED_STATUSES:
            error = (data.get("transaction_data") or {}).get("operation_error") or {}
            self.write(
                {
                    "state": "rejected",
                    "state_message": error.get("message") or _("El pago fue rechazado."),
                }
            )
        elif status in FINAL_STATUSES:
            _logger.warning("Estado %s inesperado para la orden de pago %s.", status, self.request_id)
        # CREATED / SCANNED / PROCESSING: sigue pendiente.

    def _modo_validate_and_approve(self, data):
        """Approve only if the amount charged matches the amount requested.

        Sin interés (sin `CCI` en el cc_code) el monto cobrado debe ser igual; con interés puede ser
        mayor, nunca menor. Si MODO no informa el monto el pago sigue pendiente.
        """
        self.ensure_one()
        paid = (data.get("transaction_data") or {}).get("amount")
        try:
            paid = float(paid)
        except (TypeError, ValueError):
            _logger.warning("Pago %s aprobado sin monto verificable; no se confirma.", self.request_id)
            self.state_message = _("Pago aprobado sin monto informado: requiere revisión.")
            return
        currency = self.config_id.currency_id
        comparison = currency.compare_amounts(paid, self.amount)
        has_interest = "CCI" in (self.cc_code or "").upper()
        if comparison < 0 or (comparison > 0 and not has_interest):
            _logger.warning(
                "Monto cobrado por MODO (%s) distinto del solicitado (%s) en %s.",
                paid,
                self.amount,
                self.request_id,
            )
            self.write(
                {
                    "state": "error",
                    "paid_amount": paid,
                    "state_message": _("El monto cobrado no coincide con el de la venta."),
                }
            )
            return
        self.write({"state": "approved", "paid_amount": paid, "state_message": False})

    def _modo_sync(self):
        """Refresh a pending request from MODO. Errors keep it pending (it will be retried)."""
        self.ensure_one()
        if self.state != "pending":
            return
        try:
            data = self._modo_fetch_data()
        except ValidationError:
            return
        self._modo_apply_data(data)

    def _modo_cancel(self):
        for request in self.filtered(lambda r: r.state == "pending"):
            request.write({"state": "cancelled", "state_message": _("Cobro cancelado en el POS.")})

    def _modo_notify_pos(self):
        """Tell the POS devices of the config that this request may have changed."""
        for request in self:
            request.config_id._notify(
                "MODO_LATEST_MESSAGE",
                {
                    "config_id": request.config_id.id,
                    "payment_method_id": request.payment_method_id.id,
                    "pos_order_uuid": request.order_uuid,
                },
            )
