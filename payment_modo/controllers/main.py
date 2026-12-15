import pprint

from odoo import http
from odoo.addons.payment.logging import get_payment_logger
from odoo.exceptions import ValidationError
from odoo.http import request
from werkzeug.exceptions import Forbidden

from .. import const

_logger = get_payment_logger(__name__)


class ModoController(http.Controller):
    @http.route(const.RETURN_SUCCESS_ROUTE, type="http", methods=["GET"], auth="public")
    def modo_return_success(self, ref=None, **data):
        """El comprador volvió por `callbackSuccess`. No es el cierre confiable del pago (eso es el
        webhook), pero se consulta a MODO para actualizar la transacción sin esperar."""
        _logger.info("Retorno exitoso desde MODO: ref=%s", ref)
        self._sync_from_api(ref)
        return request.redirect("/payment/status")

    @http.route(const.RETURN_ERROR_ROUTE, type="http", methods=["GET"], auth="public")
    def modo_return_error(self, ref=None, **data):
        """El comprador volvió por `callback` (rechazo, error o abandono).

        Si el pago viene del checkout del sitio web, se lo devuelve al paso de pago con un aviso
        para que pueda reintentar (cada intento genera una nueva payment request).
        """
        _logger.info("Retorno de error/abandono desde MODO: ref=%s", ref)
        tx_sudo = self._sync_from_api(ref)
        if tx_sudo and tx_sudo.state != "done" and tx_sudo.landing_route == "/shop/payment/validate":
            reason = "rejected" if tx_sudo.state == "error" else "abandoned"
            return request.redirect(f"/shop/payment?modo_error={reason}")
        return request.redirect("/payment/status")

    @http.route(const.WEBHOOK_ROUTE, type="http", methods=["POST"], auth="public", csrf=False)
    def modo_webhook(self, **_kwargs):
        """Procesa la notificación firmada (JWS) de MODO.

        MODO reintenta solo ante respuestas 5xx; una firma inválida responde 403 (sin reintento).
        :return: String vacío (HTTP 200) para confirmar la recepción.
        """
        body = request.get_json_data()
        _logger.info("Notificación recibida de MODO:\n%s", pprint.pformat(body))
        tx_sudo = self._modo_find_webhook_transaction(body)
        if not tx_sudo:
            return ""
        if not tx_sudo.provider_id._modo_verify_webhook(body):
            _logger.warning("Webhook de MODO con firma inválida para %s", tx_sudo.reference)
            raise Forbidden()
        payment_data = {k: v for k, v in body.items() if k != "signature"}
        payment_data["reference"] = tx_sudo.reference
        tx_sudo._process("modo", payment_data)
        return ""

    @staticmethod
    def _modo_find_webhook_transaction(body):
        """Return the transaction of the payment request the webhook is about, or nothing.

        The webhook is bound to a payment request this database created: its `id` must be the
        `provider_reference` of the transaction, and its `external_intention_id`, when present,
        must carry this database prefix. A payment made from another database (a train or test
        copy, or another integrator with the shared test credentials) never matches.
        """
        payment_request_id = body.get("id")
        # Only a plain string: the ORM turns '=' with a list into 'in'.
        if not payment_request_id or not isinstance(payment_request_id, str):
            return None
        tx_sudo = (
            request.env["payment.transaction"]
            .sudo()
            .search(
                [
                    ("provider_code", "=", "modo"),
                    ("provider_reference", "=", payment_request_id),
                    ("operation", "!=", "refund"),
                ],
                limit=1,
            )
        )
        external_id = body.get("external_intention_id")
        if tx_sudo and external_id and external_id != tx_sudo._modo_get_external_id(tx_sudo.reference):
            _logger.warning("Webhook de MODO de otra base para la payment request %s", payment_request_id)
            return None
        return tx_sudo

    @staticmethod
    def _sync_from_api(reference):
        """Consulta `GET /v2/payment-requests/{id}/data` y procesa el resultado si ya existe."""
        if not reference:
            return None
        tx_sudo = request.env["payment.transaction"].sudo()._search_by_reference("modo", {"reference": reference})
        if not tx_sudo or not tx_sudo.provider_reference:
            return tx_sudo or None
        try:
            data = tx_sudo._send_api_request(
                "GET",
                f"/v2/payment-requests/{tx_sudo.provider_reference}/data",
            )
        except ValidationError:
            # Solo se consultan pagos aprobados/rechazados/devueltos: si no hay datos, el cierre
            # llegará por webhook.
            return tx_sudo
        tx_sudo._process(
            "modo",
            dict(
                data,
                reference=tx_sudo.reference,
                id=tx_sudo.provider_reference,
            ),
        )
        return tx_sudo
