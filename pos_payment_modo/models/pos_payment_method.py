import base64
import logging
import uuid

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_round, urls

_logger = logging.getLogger(__name__)

WEBHOOK_ROUTE = "/pos_payment_modo/webhook"
DESCRIPTION_MAX_LENGTH = 80
ORDER_UUID_MAX_LENGTH = 64
MAX_AMOUNT = 100_000_000


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    modo_provider_id = fields.Many2one(
        comodel_name="payment.provider",
        string="Proveedor MODO",
        domain="[('code', '=', 'modo')]",
        help="Proveedor de pago MODO con las credenciales, el ambiente y el cc_code (cuotas) a usar.",
        groups="point_of_sale.group_pos_manager",
        copy=False,
    )

    def _get_payment_terminal_selection(self):
        return super()._get_payment_terminal_selection() + [("modo", "MODO")]

    # === CALLED FROM THE POS === #

    def modo_create_payment_request(self, amount, order_uuid, config_id):
        """Create a dynamic QR payment request in MODO for a POS payment line.

        :param float amount: The amount of the payment line.
        :param str order_uuid: The uuid of the POS order being paid.
        :param int config_id: The POS config where the payment is made.
        :return: The id of the request and the QR (as image and as EMV text).
        :rtype: dict
        """
        self.ensure_one()
        config = self._modo_check_access(config_id)
        provider = self.sudo().modo_provider_id
        if not provider or provider.code != "modo":
            raise UserError(_("El método de pago no tiene un proveedor MODO configurado."))
        self._modo_check_currency(config)
        amount = self._modo_check_amount(amount)
        if not isinstance(order_uuid, str) or not 0 < len(order_uuid) <= ORDER_UUID_MAX_LENGTH:
            raise UserError(_("Monto o pedido inválido."))

        webhook_url = self._modo_get_webhook_url(provider)
        # Un reintento sobre la misma venta reemplaza al intento anterior.
        requests = self.env["pos.modo.request"].sudo()
        requests.search(
            [
                ("payment_method_id", "=", self.id),
                ("order_uuid", "=", order_uuid),
                ("state", "=", "pending"),
            ]
        )._modo_cancel()

        external_id = self._modo_new_external_id()
        payload = {
            "description": (_("Venta POS %s", order_uuid[:8]))[:DESCRIPTION_MAX_LENGTH],
            "amount": amount,
            "currency": "ARS",
            "cc_code": provider.modo_cc_code,
            "processor_code": provider.modo_processor_code,
            "external_intention_id": external_id,
            "message": external_id,
        }
        if webhook_url:
            payload["webhook_notification"] = webhook_url
        response = provider._send_api_request("POST", "/v2/payment-requests/", json=payload)
        request = requests.create(
            {
                "request_id": response["id"],
                "external_intention_id": external_id,
                "payment_method_id": self.id,
                "provider_id": provider.id,
                "config_id": config.id,
                "order_uuid": order_uuid,
                "amount": amount,
                "cc_code": payload["cc_code"],
            }
        )
        qr = response.get("qr")
        if not qr:
            request._modo_cancel()
            raise UserError(_("MODO no devolvió el código QR del cobro."))
        return {"request_id": request.request_id, "qr": qr, "qr_image": self._modo_qr_image(qr)}

    def modo_check_payment_request(self, request_id):
        """Refresh a request from MODO and return its state to the POS.

        :rtype: dict
        """
        self.ensure_one()
        request = self._modo_get_request(request_id)
        request._modo_sync()
        return {"state": request.state, "message": request.state_message or ""}

    def modo_cancel_payment_request(self, request_id):
        """Cancel a pending request: a later approval of it will be ignored by the POS."""
        self.ensure_one()
        self._modo_get_request(request_id)._modo_cancel()
        return True

    # === HELPERS === #

    def _modo_check_access(self, config_id):
        """Check the user is a POS user and the method is used in an open session of the config."""
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("No tenés acceso para cobrar con MODO."))
        self.ensure_one()
        if self.use_payment_terminal != "modo":
            raise UserError(_("El método de pago no es MODO."))
        session = (
            self.env["pos.session"]
            .sudo()
            .search(
                [
                    ("state", "=", "opened"),
                    ("config_id", "=", int(config_id)),
                    ("config_id.payment_method_ids", "in", self.ids),
                ],
                limit=1,
            )
        )
        if not session:
            raise AccessError(_("El método de pago no pertenece a una sesión abierta de este punto de venta."))
        return session.config_id

    @api.model
    def _modo_check_amount(self, amount):
        """Validate an amount coming from the client (it is untrusted): a finite number in (0, MAX]."""
        if isinstance(amount, bool) or not isinstance(amount, int | float):
            raise UserError(_("Monto o pedido inválido."))
        if not 0 < amount <= MAX_AMOUNT:  # also rejects NaN and infinity
            raise UserError(_("Monto o pedido inválido."))
        amount = float_round(float(amount), precision_digits=2)
        if amount <= 0:
            raise UserError(_("Monto o pedido inválido."))
        return amount

    @api.model
    def _modo_check_currency(self, config):
        if config.currency_id.name != "ARS":
            raise UserError(_("MODO solo permite cobrar en pesos argentinos (ARS)."))

    def _modo_get_request(self, request_id):
        if not isinstance(request_id, str):
            raise AccessError(_("Cobro de MODO inexistente."))
        request = (
            self.env["pos.modo.request"]
            .sudo()
            .search(
                [
                    ("request_id", "=", request_id),
                    ("payment_method_id", "=", self.id),
                ],
                limit=1,
            )
        )
        if not request or not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("Cobro de MODO inexistente."))
        return request

    @api.model
    def _modo_new_external_id(self):
        """Unique id per request, prefixed with an identifier of this database.

        MODO exige unicidad por (processor_code, external_intention_id) y las credenciales de test
        se comparten: el prefijo de la base evita colisiones entre integradores y copias.
        """
        db_uuid = self.env["ir.config_parameter"].sudo().get_param("database.uuid") or ""
        return f"{db_uuid.replace('-', '')[:8]}-pos-{uuid.uuid4().hex[:16]}"

    def _modo_get_webhook_url(self, provider):
        """Public webhook URL, or None if the base URL is not public (the POS polls instead).

        Con el proveedor habilitado una URL no pública se rechaza: sin webhook propio MODO usaría
        el de la tienda (producción), por ejemplo desde una copia de la base.
        """
        base_url = provider.get_base_url()
        if self.env["payment.transaction"]._modo_is_public_url(base_url):
            return urls.urljoin(base_url, WEBHOOK_ROUTE)
        if provider.state == "enabled":
            raise UserError(_("No se puede cobrar con MODO: la URL base del sitio (web.base.url) no es pública."))
        _logger.warning("web.base.url (%s) no es pública: no se envía webhook a MODO.", base_url)
        return None

    @api.model
    def _modo_qr_image(self, value):
        """Render the EMV text as a PNG data URI."""
        png = self.env["ir.actions.report"].barcode(
            "QR",
            value,
            width=400,
            height=400,
            barBorder=2,
            barLevel="M",
        )
        return "data:image/png;base64," + base64.b64encode(png).decode()
