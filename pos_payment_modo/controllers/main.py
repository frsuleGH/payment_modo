import logging
import pprint

from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import request
from werkzeug.exceptions import Forbidden, ServiceUnavailable

from ..models.pos_modo_request import FINAL_STATUSES

_logger = logging.getLogger(__name__)


class PosModoController(http.Controller):
    @http.route("/pos_payment_modo/webhook", type="http", methods=["POST"], auth="public", csrf=False)
    def modo_pos_webhook(self, **_kwargs):
        """Signed (JWS) notification from MODO for a payment request created by the POS.

        The notice only triggers the check: it is accepted if it carries the id of a request created
        by this database and its signature is valid; the result of final states is read from
        `GET /data`, never from the body. The POS devices are told to refresh.
        """
        try:
            body = request.get_json_data()
        except ValueError:  # not JSON
            return ""
        if not isinstance(body, dict):
            return ""
        _logger.info("Notificación POS de MODO:\n%s", pprint.pformat(body))
        modo_request = (
            request.env["pos.modo.request"]
            .sudo()
            .search(
                [("request_id", "=", body.get("id"))],
                limit=1,
            )
            if body.get("id") and isinstance(body["id"], str)
            else request.env["pos.modo.request"]
        )
        if not modo_request:
            _logger.warning("Webhook POS de MODO ignorado: id %s desconocido.", body.get("id"))
            return ""
        if not modo_request.provider_id._modo_verify_webhook(body):
            _logger.warning("Webhook POS de MODO con firma inválida (%s).", modo_request.request_id)
            raise Forbidden()
        if (body.get("status") or "").upper() in FINAL_STATUSES:
            try:
                data = modo_request._modo_fetch_data()
            except ValidationError as error:
                raise ServiceUnavailable from error  # MODO reintenta ante 5xx.
            modo_request._modo_apply_data(data)
        modo_request._modo_notify_pos()
        return ""
