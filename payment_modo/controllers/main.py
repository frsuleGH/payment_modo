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
        tx_model = request.env["payment.transaction"].sudo()
        tx_sudo = tx_model._search_by_reference("modo", body)
        if not tx_sudo and body.get("id"):  # Fallback: id de la payment request.
            tx_sudo = tx_model.search(
                [
                    ("provider_code", "=", "modo"),
                    ("provider_reference", "=", body["id"]),
                ],
                limit=1,
            )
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
