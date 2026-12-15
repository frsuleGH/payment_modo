from urllib.parse import quote as url_quote

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_round
from odoo.tools.urls import urljoin

from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_modo import const, utils

_logger = get_payment_logger(__name__)


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    modo_cc_code = fields.Char(
        string="MODO cc_code", readonly=True, copy=False,
        help="cc_code enviado a MODO al crear la payment request (se usa para validar el monto).",
    )

    # === RENDERING === #

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to return MODO-specific rendering values.

        Crea la payment request desde el backend y devuelve los datos para redirigir al comprador
        al Site de pagos de MODO (`id`, `callbackSuccess`, `callback`).
        """
        if self.provider_code != 'modo':
            return super()._get_specific_rendering_values(processing_values)

        min_amount = const.MIN_AMOUNT_BY_GATEWAY.get(self.provider_id.modo_gateway, 0.0)
        if self.amount < min_amount:
            self._set_error(_(
                "El monto mínimo para pagar con MODO es $ %(min)s.", min=f"{min_amount:.2f}"
            ))
            return {}

        try:
            payload = self._modo_prepare_payment_request_payload()
            response = self._send_api_request('POST', '/v2/payment-requests/', json=payload)
        except ValidationError as error:
            self._set_error(str(error))
            return {}

        # El id es de un solo uso: cada transacción (intento) genera uno nuevo. Queda fijado acá:
        # los avisos posteriores solo se aceptan si traen exactamente este id.
        self.write({'provider_reference': response['id'], 'modo_cc_code': payload['cc_code']})
        base_url = self.provider_id.get_base_url()
        ref = url_quote(self.reference)
        return {
            'api_url': self.provider_id._modo_get_site_url(),
            'url_params': {
                'id': response['id'],
                'callbackSuccess': urljoin(base_url, f'{const.RETURN_SUCCESS_ROUTE}?ref={ref}'),
                'callback': urljoin(base_url, f'{const.RETURN_ERROR_ROUTE}?ref={ref}'),
            },
        }

    @api.model
    def _modo_get_external_prefix(self):
        uuid = self.env['ir.config_parameter'].sudo().get_param('database.uuid') or ''
        return uuid.replace('-', '')[:8]

    @api.model
    def _modo_get_external_id(self, reference):
        return f'{self._modo_get_external_prefix()}-{reference}'

    def _modo_get_cc_code(self):
        """Return the `cc_code` of the payment request.

        Hook para ofrecer cuotas distintas según el carrito/categorías: sobrescribir y devolver el
        cc_code que corresponda (ej. '3CSI' para importados).
        """
        self.ensure_one()
        return self.provider_id.modo_cc_code

    def _modo_prepare_payment_request_payload(self):
        """Create the payload of the payment request.

        :rtype: dict
        """
        self.ensure_one()
        base_url = self.provider_id.get_base_url()
        description = (_("Pedido %s", self.reference))[:const.DESCRIPTION_MAX_LENGTH]
        payload = {
            'description': description,
            'amount': float_round(self.amount, 2),
            'currency': 'ARS',
            'cc_code': self._modo_get_cc_code(),
            'processor_code': self.provider_id.modo_processor_code,
            # Único por payment request. MODO exige unicidad por (processor_code,
            # external_intention_id) y las credenciales de test son compartidas, así que se
            # prefija con un identificador de esta base de datos para evitar colisiones.
            'external_intention_id': self._modo_get_external_id(self.reference),
            # Viaja por todos los estados hasta el webhook.
            'message': self.reference,
        }
        # MODO rechaza webhooks que no apunten a un destino público (ej. localhost).
        if self._modo_is_public_url(base_url):
            payload['webhook_notification'] = urljoin(base_url, const.WEBHOOK_ROUTE)
        elif self.provider_id.state == 'enabled':
            # Sin webhook propio MODO usaría el configurado en la tienda (el de producción), por
            # ejemplo desde una copia de la base: en producción se exige una URL pública.
            raise ValidationError(_(
                "No se puede cobrar con MODO: la URL base del sitio (web.base.url) no es pública. "
                "Configurá una URL pública con HTTPS."
            ))
        else:
            _logger.warning(
                "web.base.url (%s) no es pública: no se envía webhook_notification a MODO.", base_url
            )
        return payload

    @staticmethod
    def _modo_is_public_url(url):
        return utils.is_public_url(url)

    def _modo_fetch_payment_data(self):
        """Consulta `GET /v2/payment-requests/{id}/data` y devuelve los datos verificados.

        :return: Los datos de pago listos para `_process`, o `None` si el id de la respuesta no
                 corresponde a esta transacción.
        :raise ValidationError: Si la consulta falla (por ejemplo, pago aún sin resultado).
        """
        self.ensure_one()
        data = self._send_api_request(
            'GET', f'/v2/payment-requests/{self.provider_reference}/data',
        )
        transaction_data = data.get('transaction_data') or {}
        returned_ids = {data.get('id'), transaction_data.get('payment_request_id')} - {None}
        if returned_ids != {self.provider_reference}:
            _logger.warning(
                "MODO devolvió datos de otra orden de pago para %s (esperada %s, recibida %s).",
                self.reference, self.provider_reference, returned_ids,
            )
            return None
        return dict(data, reference=self.reference, id=self.provider_reference)

    # === REFUNDS === #

    def _send_refund_request(self):
        """Override of `payment` to send a refund request to MODO (siempre por la API de MODO)."""
        if self.provider_code != 'modo':
            return super()._send_refund_request()

        source = self.source_transaction_id
        amount = float_round(-self.amount, 2)  # Refund amounts are negative in Odoo.
        payload = {}
        # Sin `amount` es devolución total (necesario en pagos con cuenta bancaria de Payway).
        if source.currency_id.compare_amounts(amount, source.amount) != 0:
            payload['amount'] = amount
        self._send_api_request(
            'POST', f'/v2/payment-requests/{source.provider_reference}/refund',
            json=payload,
        )
        self._process('modo', {
            'reference': self.reference,
            'id': source.provider_reference,
            'status': 'ACCEPTED',
        })

    # === PROCESSING === #

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        """Override of `payment` to extract the reference from the payment data."""
        if provider_code != 'modo':
            return super()._extract_reference(provider_code, payment_data)
        external_id = payment_data.get('external_intention_id')
        prefix = f'{self._modo_get_external_prefix()}-'
        if external_id and not external_id.startswith(prefix):
            # Aviso de otra base (por ejemplo una copia de esta) con una referencia igual.
            _logger.warning("Se ignora un aviso de MODO con external_intention_id ajeno: %s", external_id)
            return None
        reference = payment_data.get('reference') or payment_data.get('message')
        if not reference and external_id:
            reference = external_id[len(prefix):]
        return reference

    def _extract_amount_data(self, payment_data):
        """Override of `payment` to skip the generic amount check.

        El monto se valida en `_modo_validate_paid_amount`, porque con planes CCI el importe cobrado
        incluye interés y no coincide con el del pedido.
        """
        if self.provider_code != 'modo':
            return super()._extract_amount_data(payment_data)
        return None

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction based on the payment data."""
        if self.provider_code != 'modo':
            return super()._apply_updates(payment_data)

        # El id de la orden de pago queda fijado al crearla: se rechaza un aviso de otra orden.
        if self.operation != 'refund' and payment_data.get('id') != self.provider_reference:
            _logger.warning(
                "Se ignora un aviso de MODO para %s con id %s distinto del esperado (%s).",
                self.reference, payment_data.get('id'), self.provider_reference,
            )
            return

        status = (payment_data.get('status') or '').upper()
        if not status:
            self._set_error(_("Se recibieron datos sin estado."))
            return

        if self.state == 'done' and self.operation != 'refund':
            return  # Idempotencia ante reintentos de webhook / retornos duplicados.

        if status in const.TRANSACTION_STATUS_MAPPING['pending']:
            self._set_pending()
        elif status in const.TRANSACTION_STATUS_MAPPING['done']:
            if status in const.APPROVED_STATUSES and self.operation != 'refund':
                if not self._modo_validate_paid_amount(payment_data):
                    return
            self._set_done()
        elif status in const.TRANSACTION_STATUS_MAPPING['error']:
            error = (payment_data.get('transaction_data') or {}).get('operation_error') or {}
            code = error.get('original_error_code')
            _logger.warning(
                "Transacción %s rechazada por MODO: %s (%s).",
                self.reference, error.get('original_error'), code,
            )
            self._set_error(str(const.DEFAULT_ERROR_MESSAGE))
        else:
            _logger.warning("Estado MODO inválido (%s) para la transacción %s.", status, self.reference)
            self._set_error(_("Se recibió un estado inválido: %s.", status))

    def _modo_validate_paid_amount(self, payment_data):
        """Validate the amount charged by MODO against the transaction amount.

        Sin interés (sin `CCI` en el cc_code) el monto cobrado debe ser igual al del pedido; con
        interés puede ser mayor, nunca menor. Si el dato no viene, el pago no se confirma.

        :return: Whether the transaction can be confirmed.
        :rtype: bool
        """
        self.ensure_one()
        if not self.modo_cc_code:
            return True  # Transacción anterior a este control: sin cc_code registrado.
        paid = (payment_data.get('transaction_data') or {}).get('amount')
        try:
            paid = float(paid)
        except (TypeError, ValueError):
            _logger.warning("Pago de %s aprobado sin monto verificable; no se confirma.", self.reference)
            self._set_pending(state_message=_(
                "El pago fue aprobado pero MODO no informó el monto cobrado; requiere revisión."
            ))
            return False
        comparison = self.currency_id.compare_amounts(paid, self.amount)
        has_interest = 'CCI' in self.modo_cc_code.upper()
        if comparison < 0 or (comparison > 0 and not has_interest):
            _logger.warning(
                "Monto cobrado por MODO (%s) distinto del de %s (%s, cc_code %s).",
                paid, self.reference, self.amount, self.modo_cc_code,
            )
            self._set_error(_("El monto cobrado no coincide con el del pedido."))
            return False
        return True
