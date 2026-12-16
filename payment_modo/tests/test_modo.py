import base64
import json
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.payment_modo import utils
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _int_b64(n):
    return _b64(n.to_bytes((n.bit_length() + 7) // 8, "big"))


@tagged("post_install", "-at_install")
class TestModo(PaymentCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.currency_ars = cls._enable_currency("ARS")
        cls.modo = cls._prepare_provider(
            "modo",
            update_values={
                "modo_username": "user",
                "modo_password": "pass",
                "modo_merchant_name": "Tienda",
                "modo_processor_code": "P1019",
                "modo_cc_code_preset": "3CSI-6CSI",
            },
        )
        cls.provider = cls.modo
        cls.currency = cls.currency_ars
        cls.amount = 1000.0

    @mute_logger("odoo.addons.payment_modo.models.payment_transaction")
    def test_payment_request_payload(self):
        tx = self._create_transaction("redirect")
        payload = tx._modo_prepare_payment_request_payload()
        self.assertEqual(payload["cc_code"], "3CSI-6CSI")
        self.assertEqual(payload["processor_code"], "P1019")
        self.assertEqual(payload["external_intention_id"], tx._modo_get_external_id(tx.reference))
        self.assertNotEqual(payload["external_intention_id"], tx.reference)
        # El webhook que solo trae external_intention_id resuelve la misma transacción.
        found = self.env["payment.transaction"]._search_by_reference(
            "modo", {"external_intention_id": payload["external_intention_id"]}
        )
        self.assertEqual(found, tx)
        self.assertEqual(payload["currency"], "ARS")
        self.assertLessEqual(len(payload["description"]), 100)

    @mute_logger("odoo.addons.payment_modo.models.payment_transaction")
    def test_cc_code_selector(self):
        self.assertEqual(self.modo.modo_cc_code, "3CSI-6CSI")
        self.modo.modo_cc_code_preset = "3CCI-6CCI"
        self.assertEqual(self.modo.modo_cc_code, "3CCI-6CCI")
        self.modo.write({"modo_cc_code_preset": "custom", "modo_cc_code_custom": " 3csi-12csi "})
        self.assertEqual(self.modo.modo_cc_code, "3CSI-12CSI")
        tx = self._create_transaction("redirect")
        self.assertEqual(tx._modo_prepare_payment_request_payload()["cc_code"], "3CSI-12CSI")
        with self.assertRaises(ValidationError):
            self.modo.modo_cc_code_custom = "3CSI 6CSI"
        with self.assertRaises(ValidationError):
            self.modo.modo_cc_code_custom = ""

    @mute_logger("odoo.addons.payment_modo.models.payment_transaction")
    def test_webhook_only_sent_with_public_url(self):
        tx = self._create_transaction("redirect")
        self.assertFalse(tx._modo_is_public_url("http://localhost:8069"))
        self.assertFalse(tx._modo_is_public_url("http://192.168.1.5:8069"))
        self.assertFalse(tx._modo_is_public_url("http://127.0.0.1"))
        self.assertTrue(tx._modo_is_public_url("https://tienda.example.com"))
        with patch.object(type(tx.provider_id), "get_base_url", return_value="http://localhost:8069"):
            self.assertNotIn("webhook_notification", tx._modo_prepare_payment_request_payload())
        with patch.object(type(tx.provider_id), "get_base_url", return_value="https://tienda.example.com"):
            self.assertIn("webhook_notification", tx._modo_prepare_payment_request_payload())

    @mute_logger("odoo.addons.payment_modo.models.payment_transaction")
    def test_rendering_values_redirect_to_site(self):
        tx = self._create_transaction("redirect")
        with patch.object(
            self.env.registry["payment.provider"],
            "_send_api_request",
            return_value={"id": "uuid-1"},
        ):
            values = tx._get_specific_rendering_values({})
        self.assertEqual(tx.provider_reference, "uuid-1")
        self.assertEqual(values["url_params"]["id"], "uuid-1")
        self.assertIn("ref=", values["url_params"]["callbackSuccess"])
        self.assertIn("/checkout", values["api_url"])

    def test_minimum_amount(self):
        self.modo.modo_gateway = "getnet"
        tx = self._create_transaction("redirect", amount=100.0)
        self.assertEqual(tx._get_specific_rendering_values({}), {})
        self.assertEqual(tx.state, "error")

    def test_status_flow_and_idempotency(self):
        tx = self._create_transaction("redirect")
        data = {"reference": tx.reference, "id": "uuid-1"}
        tx._process("modo", dict(data, status="PROCESSING"))
        self.assertEqual(tx.state, "pending")
        tx._process("modo", dict(data, status="ACCEPTED"))
        self.assertEqual(tx.state, "done")
        tx._process("modo", dict(data, status="ACCEPTED"))  # Webhook retry.
        self.assertEqual(tx.state, "done")

    @mute_logger("odoo.addons.payment_modo.models.payment_transaction")
    def test_rejected(self):
        tx = self._create_transaction("redirect")
        tx._process("modo", {"reference": tx.reference, "status": "REJECTED"})
        self.assertEqual(tx.state, "error")

    @mute_logger("odoo.addons.payment_modo.models.payment_provider")
    def test_jws_verification(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        nums = key.public_key().public_numbers()
        jwks = {"keys": [{"kty": "RSA", "kid": "k1", "n": _int_b64(nums.n), "e": _int_b64(nums.e)}]}
        body = {"id": "uuid-1", "status": "ACCEPTED", "amount": 50.0}
        protected = _b64(json.dumps({"alg": "RS256", "kid": "k1"}).encode())
        payload = _b64(json.dumps(body).encode())
        sig = key.sign(f"{protected}.{payload}".encode(), padding.PKCS1v15(), hashes.SHA256())
        jws = {"protected": protected, "payload": payload, "signature": _b64(sig)}
        self.assertEqual(utils.verify_jws(jws, jwks), body)

        with patch.object(self.env.registry["payment.provider"], "_modo_get_jwks", return_value=jwks):
            self.assertTrue(self.modo._modo_verify_webhook(dict(body, signature=jws)))
            self.assertFalse(  # Body alterado respecto del payload firmado.
                self.modo._modo_verify_webhook(dict(body, status="REJECTED", signature=jws))
            )
            bad = dict(jws, signature=_b64(b"x" * 256))
            self.assertFalse(self.modo._modo_verify_webhook(dict(body, signature=bad)))
