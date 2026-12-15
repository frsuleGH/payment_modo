import base64
import json
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.payment_modo import utils


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


def _int_b64(n):
    return _b64(n.to_bytes((n.bit_length() + 7) // 8, 'big'))


@tagged('post_install', '-at_install')
class TestModo(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.currency_ars = cls._enable_currency('ARS')
        cls.modo = cls._prepare_provider('modo', update_values={
            'modo_username': 'user', 'modo_password': 'pass', 'modo_merchant_name': 'Tienda',
            'modo_processor_code': 'P1019', 'modo_cc_code_preset': '3CSI-6CSI',
        })
        cls.provider = cls.modo
        cls.currency = cls.currency_ars
        cls.amount = 1000.0

    def test_payment_request_payload(self):
        tx = self._create_transaction('redirect')
        payload = tx._modo_prepare_payment_request_payload()
        self.assertEqual(payload['cc_code'], '3CSI-6CSI')
        self.assertEqual(payload['processor_code'], 'P1019')
        self.assertEqual(payload['external_intention_id'], tx._modo_get_external_id(tx.reference))
        self.assertNotEqual(payload['external_intention_id'], tx.reference)
        # El webhook que solo trae external_intention_id resuelve la misma transacción.
        found = self.env['payment.transaction']._search_by_reference(
            'modo', {'external_intention_id': payload['external_intention_id']})
        self.assertEqual(found, tx)
        self.assertEqual(payload['currency'], 'ARS')
        self.assertLessEqual(len(payload['description']), 100)

    def test_cc_code_selector(self):
        self.assertEqual(self.modo.modo_cc_code, '3CSI-6CSI')
        self.modo.modo_cc_code_preset = '3CCI-6CCI'
        self.assertEqual(self.modo.modo_cc_code, '3CCI-6CCI')
        self.modo.write({'modo_cc_code_preset': 'custom', 'modo_cc_code_custom': ' 3csi-12csi '})
        self.assertEqual(self.modo.modo_cc_code, '3CSI-12CSI')
        tx = self._create_transaction('redirect')
        self.assertEqual(tx._modo_prepare_payment_request_payload()['cc_code'], '3CSI-12CSI')
        with self.assertRaises(ValidationError):
            self.modo.modo_cc_code_custom = '3CSI 6CSI'
        with self.assertRaises(ValidationError):
            self.modo.modo_cc_code_custom = ''

    def test_webhook_only_sent_with_public_url(self):
        tx = self._create_transaction('redirect')
        self.assertFalse(tx._modo_is_public_url('http://localhost:8069'))
        self.assertFalse(tx._modo_is_public_url('http://192.168.1.5:8069'))
        self.assertFalse(tx._modo_is_public_url('http://127.0.0.1'))
        self.assertTrue(tx._modo_is_public_url('https://tienda.example.com'))
        with patch.object(type(tx.provider_id), 'get_base_url', return_value='http://localhost:8069'):
            self.assertNotIn('webhook_notification', tx._modo_prepare_payment_request_payload())
        with patch.object(type(tx.provider_id), 'get_base_url', return_value='https://tienda.example.com'):
            self.assertIn('webhook_notification', tx._modo_prepare_payment_request_payload())

    def test_rendering_values_redirect_to_site(self):
        tx = self._create_transaction('redirect')
        with patch.object(
            self.env.registry['payment.provider'], '_send_api_request',
            return_value={'id': 'uuid-1'},
        ):
            values = tx._get_specific_rendering_values({})
        self.assertEqual(tx.provider_reference, 'uuid-1')
        self.assertEqual(values['url_params']['id'], 'uuid-1')
        self.assertIn('ref=', values['url_params']['callbackSuccess'])
        self.assertIn('/checkout', values['api_url'])

    def test_minimum_amount(self):
        self.modo.modo_gateway = 'getnet'
        tx = self._create_transaction('redirect', amount=100.0)
        self.assertEqual(tx._get_specific_rendering_values({}), {})
        self.assertEqual(tx.state, 'error')

    def _paid(self, tx, status='ACCEPTED', amount=None, **extra):
        """Payment data como la devuelve `GET /data` de MODO."""
        amount = tx.amount if amount is None else amount
        return dict({
            'reference': tx.reference, 'id': tx.provider_reference, 'status': status,
            'transaction_data': {'amount': f'{amount:.3f}', 'payment_request_id': tx.provider_reference},
        }, **extra)

    def _tx_with_request(self, cc_code='1CSI'):
        self._seq = getattr(self, '_seq', 0) + 1
        tx = self._create_transaction('redirect', reference=f'MODO-TEST-{self._seq}')
        tx.write({'provider_reference': 'uuid-1', 'modo_cc_code': cc_code})
        return tx

    def test_status_flow_and_idempotency(self):
        tx = self._tx_with_request()
        tx._process('modo', {'reference': tx.reference, 'id': 'uuid-1', 'status': 'PROCESSING'})
        self.assertEqual(tx.state, 'pending')
        tx._process('modo', self._paid(tx))
        self.assertEqual(tx.state, 'done')
        tx._process('modo', self._paid(tx))  # Webhook retry.
        self.assertEqual(tx.state, 'done')

    @mute_logger('odoo.addons.payment_modo.models.payment_transaction')
    def test_rejected(self):
        tx = self._tx_with_request()
        tx._process('modo', {'reference': tx.reference, 'id': 'uuid-1', 'status': 'REJECTED'})
        self.assertEqual(tx.state, 'error')

    @mute_logger('odoo.addons.payment_modo.models.payment_transaction')
    def test_notice_for_another_payment_request_is_ignored(self):
        """Mismo número de pedido pero otra orden de pago (por ejemplo, de una copia de la base)."""
        tx = self._tx_with_request()
        data = self._paid(tx, id='uuid-OTRA')
        tx._process('modo', data)
        self.assertNotEqual(tx.state, 'done')
        self.assertEqual(tx.provider_reference, 'uuid-1')  # No se pisa.
        # Transacción sin orden de pago creada: tampoco acepta avisos.
        tx2 = self._create_transaction('redirect', reference='MODO-TEST-SIN-ORDEN')
        tx2._process('modo', dict(self._paid(tx), reference=tx2.reference))
        self.assertNotEqual(tx2.state, 'done')

    @mute_logger('odoo.addons.payment_modo.models.payment_transaction')
    def test_foreign_database_prefix_is_ignored(self):
        tx = self._tx_with_request()
        mine = tx._modo_get_external_id(tx.reference)
        self.assertEqual(
            self.env['payment.transaction']._search_by_reference(
                'modo', {'external_intention_id': mine}), tx)
        foreign = f'deadbeef-{tx.reference}'
        self.assertFalse(self.env['payment.transaction']._extract_reference(
            'modo', {'external_intention_id': foreign, 'message': tx.reference}))

    @mute_logger('odoo.addons.payment_modo.models.payment_transaction')
    def test_amount_validation(self):
        # Sin interés: debe coincidir exactamente.
        for amount, expected in ((1000.0, 'done'), (1100.0, 'error'), (900.0, 'error')):
            tx = self._tx_with_request('3CSI-6CSI')
            tx._process('modo', self._paid(tx, amount=amount))
            self.assertEqual(tx.state, expected, f'CSI {amount}')
        # Con interés: igual o mayor, nunca menor.
        for amount, expected in ((1000.0, 'done'), (1150.0, 'done'), (900.0, 'error')):
            tx = self._tx_with_request('3CCI-6CCI')
            tx._process('modo', self._paid(tx, amount=amount))
            self.assertEqual(tx.state, expected, f'CCI {amount}')
        # Aprobado sin monto verificable: no se confirma.
        tx = self._tx_with_request()
        data = self._paid(tx)
        data['transaction_data'].pop('amount')
        tx._process('modo', data)
        self.assertEqual(tx.state, 'pending')

    @mute_logger('odoo.addons.payment_modo.models.payment_provider')
    def test_enabled_provider_requires_public_url(self):
        tx = self._create_transaction('redirect')
        with patch.object(type(tx.provider_id), 'get_base_url', return_value='http://localhost:8069'):
            self.modo.state = 'test'
            self.assertNotIn('webhook_notification', tx._modo_prepare_payment_request_payload())
            self.modo.state = 'enabled'
            with self.assertRaises(ValidationError):
                tx._modo_prepare_payment_request_payload()

    def test_cache_is_bound_to_environment_and_credentials(self):
        self.modo.write({'modo_access_token': 'tok', 'modo_jwks': '{"keys": []}'})
        self.modo._modo_check_cache()
        self.modo.write({'modo_access_token': 'tok', 'modo_jwks': '{"keys": []}'})
        self.modo._modo_check_cache()
        self.assertEqual(self.modo.modo_access_token, 'tok')  # Mismo ambiente: se conserva.
        for vals in ({'state': 'enabled'}, {'modo_username': 'otro'}, {'modo_processor_code': 'P1097'}):
            self.modo.write({'modo_access_token': 'tok', 'modo_jwks': '{"keys": []}'})
            self.modo.write(vals)
            self.assertFalse(self.modo.modo_access_token, vals)
            self.assertFalse(self.modo.modo_jwks, vals)
        # Una caché generada con otra clave se descarta aunque no pase por write().
        self.modo.write({'modo_access_token': 'tok'})
        self.env.cr.execute(
            "UPDATE payment_provider SET modo_cache_key = 'otro-ambiente' WHERE id = %s", [self.modo.id])
        self.modo.invalidate_recordset()
        self.modo._modo_check_cache()
        self.assertFalse(self.modo.modo_access_token)

    def test_jws_verification(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        nums = key.public_key().public_numbers()
        jwks = {'keys': [{'kty': 'RSA', 'kid': 'k1', 'n': _int_b64(nums.n), 'e': _int_b64(nums.e)}]}
        body = {'id': 'uuid-1', 'status': 'ACCEPTED', 'amount': 50.0}
        protected = _b64(json.dumps({'alg': 'RS256', 'kid': 'k1'}).encode())
        payload = _b64(json.dumps(body).encode())
        sig = key.sign(f'{protected}.{payload}'.encode(), padding.PKCS1v15(), hashes.SHA256())
        jws = {'protected': protected, 'payload': payload, 'signature': _b64(sig)}
        self.assertEqual(utils.verify_jws(jws, jwks), body)

        with patch.object(self.env.registry['payment.provider'], '_modo_get_jwks', return_value=jwks):
            self.assertTrue(self.modo._modo_verify_webhook(dict(body, signature=jws)))
            self.assertFalse(  # Body alterado respecto del payload firmado.
                self.modo._modo_verify_webhook(dict(body, status='REJECTED', signature=jws)))
            bad = dict(jws, signature=_b64(b'x' * 256))
            self.assertFalse(self.modo._modo_verify_webhook(dict(body, signature=bad)))


@tagged('post_install', '-at_install')
class TestModoWebhook(PaymentHttpCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._enable_currency('ARS')
        cls.modo = cls._prepare_provider('modo', update_values={
            'modo_username': 'user', 'modo_password': 'pass', 'modo_merchant_name': 'Tienda',
            'modo_processor_code': 'P1019', 'modo_cc_code_preset': '1CSI',
        })
        cls.provider = cls.modo
        cls.currency = cls.env['res.currency'].search([('name', '=', 'ARS')])
        cls.amount = 1000.0

    def _post_webhook(self, body):
        return self.url_open(
            '/payment/modo/webhook', data=json.dumps(body),
            headers={'Content-Type': 'application/json'},
        )

    def _tx(self):
        tx = self._create_transaction('redirect')
        tx.write({'provider_reference': 'uuid-1', 'modo_cc_code': '1CSI'})
        return tx

    def _data(self, tx, **overrides):
        return dict({
            'id': 'uuid-1', 'status': 'ACCEPTED', 'transaction_data': {
                'amount': '1000.000', 'payment_request_id': 'uuid-1'},
        }, **overrides)

    @mute_logger('odoo.addons.payment_modo.controllers.main')
    def test_webhook_with_other_id_does_not_confirm(self):
        tx = self._tx()
        body = {'message': tx.reference, 'id': 'uuid-OTRA', 'status': 'ACCEPTED', 'signature': {}}
        with patch.object(type(self.modo), '_modo_verify_webhook', return_value=True), \
                patch.object(type(tx), '_modo_fetch_payment_data') as fetch:
            self.assertEqual(self._post_webhook(body).status_code, 200)
        fetch.assert_not_called()
        self.assertNotEqual(tx.state, 'done')

    @mute_logger('odoo.addons.payment_modo.controllers.main', 'odoo.addons.payment_modo.models.payment_provider')
    def test_webhook_with_invalid_signature_is_forbidden(self):
        tx = self._tx()
        body = {'message': tx.reference, 'id': 'uuid-1', 'status': 'ACCEPTED', 'signature': {}}
        with patch.object(type(self.modo), '_modo_verify_webhook', return_value=False):
            self.assertEqual(self._post_webhook(body).status_code, 403)
        self.assertNotEqual(tx.state, 'done')

    def test_webhook_final_status_is_confirmed_against_modo_data(self):
        tx = self._tx()
        # El aviso dice ACCEPTED pero MODO (consulta con nuestras credenciales) dice REJECTED.
        body = {'message': tx.reference, 'id': 'uuid-1', 'status': 'ACCEPTED', 'signature': {}}
        data = dict(self._data(tx, status='REJECTED'), reference=tx.reference)
        with patch.object(type(self.modo), '_modo_verify_webhook', return_value=True), \
                patch.object(type(tx), '_modo_fetch_payment_data', return_value=data), \
                mute_logger('odoo.addons.payment_modo.models.payment_transaction'):
            self.assertEqual(self._post_webhook(body).status_code, 200)
        self.assertEqual(tx.state, 'error')

    def test_webhook_confirms_when_modo_data_matches(self):
        tx = self._tx()
        body = {'message': tx.reference, 'id': 'uuid-1', 'status': 'ACCEPTED', 'signature': {}}
        data = dict(self._data(tx), reference=tx.reference)
        with patch.object(type(self.modo), '_modo_verify_webhook', return_value=True), \
                patch.object(type(tx), '_modo_fetch_payment_data', return_value=data):
            self.assertEqual(self._post_webhook(body).status_code, 200)
        self.assertEqual(tx.state, 'done')

    @mute_logger('odoo.addons.payment_modo.controllers.main')
    def test_webhook_retried_by_modo_when_data_unavailable(self):
        tx = self._tx()
        body = {'message': tx.reference, 'id': 'uuid-1', 'status': 'ACCEPTED', 'signature': {}}
        with patch.object(type(self.modo), '_modo_verify_webhook', return_value=True), \
                patch.object(type(tx), '_modo_fetch_payment_data', side_effect=ValidationError('x')):
            self.assertEqual(self._post_webhook(body).status_code, 503)
        self.assertNotEqual(tx.state, 'done')
