import json
import uuid
from unittest.mock import patch

from odoo import Command
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

QR = "00020101021226530019ar.com.modo.decidir0126TEST"


@tagged("post_install", "-at_install")
class TestPosModo(TestPointOfSaleHttpCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The tests cause these warnings on purpose, and runbot fails on any warning.
        cls.enterClassContext(
            mute_logger(
                "odoo.addons.payment_modo.models.payment_provider",
                "odoo.addons.pos_payment_modo.controllers.main",
                "odoo.addons.pos_payment_modo.models.pos_modo_request",
                "odoo.addons.pos_payment_modo.models.pos_payment_method",
            )
        )
        cls.env.user.sudo().write(
            {
                "group_ids": [Command.link(cls.env.ref("point_of_sale.group_pos_manager").id)],
            }
        )
        cls.provider = cls.env.ref("payment_modo.payment_provider_modo").sudo()
        cls.provider.write(
            {
                "state": "test",
                "modo_username": "user",
                "modo_password": "pass",
                "modo_merchant_name": "Tienda",
                "modo_processor_code": "P1019",
                "modo_cc_code_preset": "1CSI",
            }
        )
        cls.modo_method, cls.other_modo_method = (
            cls.env["pos.payment.method"]
            .sudo()
            .create(
                [
                    {
                        "name": name,
                        "journal_id": cls.bank_journal.id,
                        "use_payment_terminal": "modo",
                        "modo_provider_id": cls.provider.id,
                    }
                    for name in ("MODO", "MODO sin sesión")
                ]
            )
        )
        cls.main_pos_config.write({"payment_method_ids": [Command.link(cls.modo_method.id)]})
        cls.main_pos_config.open_ui()
        cls.session = cls.main_pos_config.current_session_id
        cls.session.set_opening_control(0, None)
        # Los tests de esta clase usan pesos; el chequeo de moneda tiene su propio test.
        cls._original_check_currency = staticmethod(cls.registry["pos.payment.method"]._modo_check_currency)
        patcher = patch.object(cls.registry["pos.payment.method"], "_modo_check_currency")
        patcher.start()
        cls.addClassCleanup(patcher.stop)

    # === HELPERS === #

    def _create_request(self, amount=100.0, order_uuid=None, request_id="req-1"):
        order_uuid = order_uuid or str(uuid.uuid4())
        with patch.object(
            self.registry["payment.provider"],
            "_send_api_request",
            return_value={"id": request_id, "qr": QR},
        ) as api:
            result = self.modo_method.modo_create_payment_request(
                amount,
                order_uuid,
                self.main_pos_config.id,
            )
        return result, api, order_uuid

    def _data(self, request_id="req-1", status="ACCEPTED", amount="100.000"):
        return {
            "id": request_id,
            "status": status,
            "transaction_data": {"payment_request_id": request_id, "amount": amount},
        }

    def _check(self, data, request_id="req-1"):
        with patch.object(self.registry["payment.provider"], "_send_api_request", return_value=data):
            return self.modo_method.modo_check_payment_request(request_id)

    # === CREATION === #

    def test_create_request(self):
        result, api, order_uuid = self._create_request()
        self.assertEqual(result["request_id"], "req-1")
        self.assertEqual(result["qr"], QR)
        self.assertTrue(result["qr_image"].startswith("data:image/png;base64,"))
        payload = api.call_args.kwargs["json"]
        self.assertEqual(payload["amount"], 100.0)
        self.assertEqual(payload["currency"], "ARS")
        self.assertEqual(payload["processor_code"], "P1019")
        self.assertEqual(payload["cc_code"], "1CSI")
        self.assertIn("-pos-", payload["external_intention_id"])
        self.assertNotIn("webhook_notification", payload)  # localhost no es público
        request = self.env["pos.modo.request"].search([("request_id", "=", "req-1")])
        self.assertEqual(request.state, "pending")
        self.assertEqual(request.order_uuid, order_uuid)
        self.assertEqual(request.amount, 100.0)
        self.assertEqual(request.config_id, self.main_pos_config)

    def test_retry_replaces_pending_request(self):
        _result, _api, order_uuid = self._create_request(request_id="req-1")
        self._create_request(order_uuid=order_uuid, request_id="req-2")
        requests = self.env["pos.modo.request"]
        self.assertEqual(requests.search([("request_id", "=", "req-1")]).state, "cancelled")
        self.assertEqual(requests.search([("request_id", "=", "req-2")]).state, "pending")

    def test_enabled_provider_requires_public_url(self):
        self.provider.state = "enabled"
        self.addCleanup(self.provider.write, {"state": "test"})
        with (
            self.assertRaises(UserError),
            patch.object(
                self.registry["payment.provider"],
                "_send_api_request",
            ) as api,
        ):
            self.modo_method.modo_create_payment_request(100.0, str(uuid.uuid4()), self.main_pos_config.id)
        api.assert_not_called()

    def test_public_url_sends_webhook(self):
        with patch.object(
            self.registry["payment.provider"],
            "get_base_url",
            return_value="https://erp.example.com",
        ):
            _result, api, _uuid = self._create_request()
        self.assertEqual(
            api.call_args.kwargs["json"]["webhook_notification"],
            "https://erp.example.com/pos_payment_modo/webhook",
        )

    def test_currency_must_be_ars(self):
        self.assertNotEqual(self.main_pos_config.currency_id.name, "ARS")
        with self.assertRaises(UserError):
            self._original_check_currency(self.env["pos.payment.method"], self.main_pos_config)

    def test_method_must_belong_to_an_open_session(self):
        with self.assertRaises(AccessError):
            self.other_modo_method.modo_create_payment_request(
                100.0,
                str(uuid.uuid4()),
                self.main_pos_config.id,
            )

    # === STATE === #

    def test_approved_with_matching_amount(self):
        self._create_request()
        self.assertEqual(self._check(self._data(status="CREATED"))["state"], "pending")
        self.assertEqual(self._check(self._data(amount="100.000"))["state"], "approved")

    def test_amount_below_or_above_without_interest_is_error(self):
        for request_id, amount in (("req-low", "99.000"), ("req-high", "101.000")):
            self._create_request(request_id=request_id)
            result = self._check(self._data(request_id, amount=amount), request_id)
            self.assertEqual(result["state"], "error", amount)

    def test_interest_plan_accepts_higher_amount_only(self):
        self.provider.modo_cc_code_preset = "3CCI-6CCI"
        self.addCleanup(self.provider.write, {"modo_cc_code_preset": "1CSI"})
        self._create_request(request_id="req-hi")
        self.assertEqual(self._check(self._data("req-hi", amount="112.000"), "req-hi")["state"], "approved")
        self._create_request(request_id="req-lo")
        self.assertEqual(self._check(self._data("req-lo", amount="99.000"), "req-lo")["state"], "error")

    def test_missing_amount_stays_pending(self):
        self._create_request()
        data = self._data()
        data["transaction_data"].pop("amount")
        result = self._check(data)
        self.assertEqual(result["state"], "pending")
        self.assertTrue(result["message"])

    def test_rejected(self):
        self._create_request()
        self.assertEqual(self._check(self._data(status="REJECTED"))["state"], "rejected")

    def test_data_of_another_request_is_ignored(self):
        self._create_request()
        self.assertEqual(self._check(self._data(request_id="other"))["state"], "pending")

    def test_final_state_is_not_overwritten(self):
        self._create_request()
        self.assertEqual(self._check(self._data(status="REJECTED"))["state"], "rejected")
        self.assertEqual(self._check(self._data())["state"], "rejected")

    def test_cancelled_request_ignores_late_approval(self):
        self._create_request()
        self.modo_method.modo_cancel_payment_request("req-1")
        self.assertEqual(self._check(self._data())["state"], "cancelled")

    def test_api_error_keeps_pending(self):
        self._create_request()
        with patch.object(
            self.registry["payment.provider"],
            "_send_api_request",
            side_effect=ValidationError("boom"),
        ):
            result = self.modo_method.modo_check_payment_request("req-1")
        self.assertEqual(result["state"], "pending")

    def test_unknown_request_is_refused(self):
        with self.assertRaises(AccessError):
            self.modo_method.modo_check_payment_request("nope")

    # === WEBHOOK === #

    def _post(self, body):
        return self.url_open(
            "/pos_payment_modo/webhook",
            data=json.dumps(body),
            headers={"Content-Type": "application/json"},
        )

    def test_webhook(self):
        _result, _api, order_uuid = self._create_request()
        provider_cls = self.registry["payment.provider"]
        config_cls = self.registry["pos.config"]
        body = {"id": "req-1", "status": "ACCEPTED", "signature": {}}

        with patch.object(config_cls, "_notify", autospec=True) as notify:
            # Id desconocido: se ignora sin tocar nada.
            self.assertEqual(self._post({"id": "unknown", "status": "ACCEPTED"}).status_code, 200)
            # Cuerpo que no es un objeto.
            self.assertEqual(self._post([1, 2]).status_code, 200)
            notify.assert_not_called()

            # Firma inválida.
            with (
                patch.object(provider_cls, "_modo_verify_webhook", return_value=False),
                mute_logger("odoo.addons.pos_payment_modo.controllers.main"),
            ):
                self.assertEqual(self._post(body).status_code, 403)
            notify.assert_not_called()

            # /data no disponible: 503 para que MODO reintente.
            with (
                patch.object(provider_cls, "_modo_verify_webhook", return_value=True),
                patch.object(provider_cls, "_send_api_request", side_effect=ValidationError("x")),
                mute_logger("odoo.addons.pos_payment_modo.controllers.main"),
            ):
                self.assertEqual(self._post(body).status_code, 503)

            # Firma válida: el resultado sale de /data, no del cuerpo, y se avisa al POS.
            forged = dict(body, status="ACCEPTED")
            with (
                patch.object(provider_cls, "_modo_verify_webhook", return_value=True),
                patch.object(provider_cls, "_send_api_request", return_value=self._data(status="REJECTED")),
            ):
                self.assertEqual(self._post(forged).status_code, 200)

        request = self.env["pos.modo.request"].search([("request_id", "=", "req-1")])
        self.assertEqual(request.state, "rejected")
        self.assertEqual(
            notify.call_args.args[1:],
            (
                "MODO_LATEST_MESSAGE",
                {
                    "config_id": self.main_pos_config.id,
                    "payment_method_id": self.modo_method.id,
                    "pos_order_uuid": order_uuid,
                },
            ),
        )
