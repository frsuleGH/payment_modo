import json
import uuid
from unittest.mock import patch

from odoo import Command
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

QR = "00020101021226530019ar.com.modo.getnet0126TEST"


@tagged("post_install", "-at_install")
class TestPosModoSecurity(TestPointOfSaleHttpCommon):
    """Abuse attempts: calls that do not come from a legitimate POS session."""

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
        cls.env.user.sudo().write({"group_ids": [Command.link(cls.env.ref("point_of_sale.group_pos_manager").id)]})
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
        cls.modo_method, cls.stray_method = (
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
                    for name in ("MODO", "MODO fuera de sesión")
                ]
            )
        )
        cls.main_pos_config.write({"payment_method_ids": [Command.link(cls.modo_method.id)]})
        cls.main_pos_config.open_ui()
        cls.main_pos_config.current_session_id.set_opening_control(0, None)
        patcher = patch.object(cls.registry["pos.payment.method"], "_modo_check_currency")
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        cls.outsider = cls.env["res.users"].create(
            {
                "name": "Outsider",
                "login": "outsider_modo",
                "group_ids": [Command.set([cls.env.ref("base.group_user").id])],
            }
        )

    def _create(self, amount=100.0, order_uuid=None, method=None, request_id="req-1", user=None):
        method = (method or self.modo_method).with_user(user) if user else (method or self.modo_method)
        with patch.object(
            self.registry["payment.provider"], "_send_api_request", return_value={"id": request_id, "qr": QR}
        ) as api:
            result = method.modo_create_payment_request(
                amount, order_uuid or str(uuid.uuid4()), self.main_pos_config.id
            )
        return result, api

    # === CREATION === #

    def test_user_without_pos_access_cannot_create_check_or_cancel(self):
        self._create()
        method = self.modo_method.with_user(self.outsider)
        with patch.object(self.registry["payment.provider"], "_send_api_request") as api:
            for call in (
                lambda: method.modo_create_payment_request(100.0, str(uuid.uuid4()), self.main_pos_config.id),
                lambda: method.modo_check_payment_request("req-1"),
                lambda: method.modo_cancel_payment_request("req-1"),
            ):
                with self.assertRaises(AccessError):
                    call()
            api.assert_not_called()
        self.assertEqual(self.env["pos.modo.request"].search([("request_id", "=", "req-1")]).state, "pending")

    def test_public_user_cannot_call(self):
        public = self.env.ref("base.public_user")
        with self.assertRaises(AccessError):
            self.modo_method.with_user(public).modo_create_payment_request(
                100.0, str(uuid.uuid4()), self.main_pos_config.id
            )

    def test_method_outside_open_session_is_refused(self):
        with (
            patch.object(self.registry["payment.provider"], "_send_api_request") as api,
            self.assertRaises(AccessError),
        ):
            self.stray_method.modo_create_payment_request(100.0, str(uuid.uuid4()), self.main_pos_config.id)
        api.assert_not_called()

    def test_invalid_config_id(self):
        for config_id in (0, -1, 10**9):
            with self.assertRaises(AccessError):
                self.modo_method.modo_create_payment_request(100.0, str(uuid.uuid4()), config_id)
        with self.assertRaises(Exception):  # noqa: B017
            self.modo_method.modo_create_payment_request(100.0, str(uuid.uuid4()), "1; DROP TABLE x")

    def test_non_modo_method_is_refused(self):
        cash = self.env["pos.payment.method"].sudo().create({"name": "Cash2", "journal_id": self.bank_journal.id})
        with self.assertRaises(UserError):
            cash.modo_create_payment_request(100.0, str(uuid.uuid4()), self.main_pos_config.id)

    def test_bad_amounts_never_reach_modo(self):
        bad = (
            0,
            -5,
            -0.001,
            0.001,
            float("nan"),
            float("inf"),
            -float("inf"),
            10**12,
            "100",
            None,
            True,
            [1],
            {"a": 1},
        )
        existing = self.env["pos.modo.request"].search_count([])
        with patch.object(self.registry["payment.provider"], "_send_api_request") as api:
            for amount in bad:
                with self.subTest(amount=amount), self.assertRaises(UserError):
                    self.modo_method.modo_create_payment_request(amount, str(uuid.uuid4()), self.main_pos_config.id)
            api.assert_not_called()
        self.assertEqual(self.env["pos.modo.request"].search_count([]), existing)

    def test_bad_order_uuid_never_reaches_modo(self):
        with patch.object(self.registry["payment.provider"], "_send_api_request") as api:
            for order_uuid in ("", None, 123, ["a"], {"a": 1}, "x" * 65):
                with self.subTest(order_uuid=order_uuid), self.assertRaises(UserError):
                    self.modo_method.modo_create_payment_request(100.0, order_uuid, self.main_pos_config.id)
            api.assert_not_called()

    def test_malicious_strings_are_just_data(self):
        order_uuid = "'; DROP TABLE pos_modo_request; --"
        _result, api = self._create(order_uuid=order_uuid)
        self.assertEqual(self.env["pos.modo.request"].search([("request_id", "=", "req-1")]).order_uuid, order_uuid)
        for request_id in ("' OR 1=1 --", "%", "req-1 ", "REQ-1", ["req-1"]):
            with self.subTest(request_id=request_id), self.assertRaises(AccessError):
                self.modo_method.modo_check_payment_request(request_id)

    def test_request_of_other_method_is_not_reachable(self):
        self._create()
        with self.assertRaises(AccessError):
            self.stray_method.modo_check_payment_request("req-1")
        with self.assertRaises(AccessError):
            self.stray_method.modo_cancel_payment_request("req-1")
        self.assertEqual(self.env["pos.modo.request"].search([("request_id", "=", "req-1")]).state, "pending")

    def test_provider_secrets_are_not_returned(self):
        result, _api = self._create()
        self.assertEqual(set(result), {"request_id", "qr", "qr_image"})
        self.assertNotIn("pass", json.dumps(result))

    # === ACL === #

    def test_request_model_is_read_only_for_pos_users(self):
        self._create()
        request = self.env["pos.modo.request"].search([("request_id", "=", "req-1")])
        pos_user = self.env["res.users"].create(
            {
                "name": "Cashier",
                "login": "cashier_modo",
                "group_ids": [Command.set([self.env.ref("point_of_sale.group_pos_user").id])],
            }
        )
        request_u = request.with_user(pos_user)
        request_u.read(["state"])
        with self.assertRaises(AccessError):
            request_u.write({"state": "approved"})
        with self.assertRaises(AccessError):
            request_u.unlink()
        with self.assertRaises(AccessError):
            self.env["pos.modo.request"].with_user(pos_user).create({"request_id": "x"})
        # Nobody outside the POS can even read them.
        with self.assertRaises(AccessError):
            request.with_user(self.outsider).read(["state"])
        # The provider credentials are not readable by a cashier.
        with self.assertRaises(AccessError):
            self.provider.with_user(pos_user).read(["modo_password"])

    # === WEBHOOK === #

    def _post(self, body, raw=None):
        return self.url_open(
            "/pos_payment_modo/webhook",
            data=raw if raw is not None else json.dumps(body),
            headers={"Content-Type": "application/json"},
        )

    def test_webhook_garbage_never_approves(self):
        self._create()
        request = self.env["pos.modo.request"].search([("request_id", "=", "req-1")])
        with (
            patch.object(self.registry["pos.config"], "_notify") as notify,
            patch.object(self.registry["payment.provider"], "_send_api_request") as api,
            mute_logger("odoo.addons.pos_payment_modo.controllers.main"),
        ):
            for raw in ("", "not json", "null", "[]", "123", '"str"', "{" * 1000):
                with self.subTest(raw=raw[:20]):
                    self.assertLess(self._post(None, raw=raw).status_code, 500)
            # Forged approval without a valid signature (empty, missing, wrong).
            for signature in (None, {}, "x", {"alg": "none"}, {"protected": "e30", "payload": "", "signature": ""}):
                body = {"id": "req-1", "status": "ACCEPTED", "signature": signature}
                with self.subTest(signature=signature):
                    self.assertEqual(self._post(body).status_code, 403)
            # Only the public keys (JWKS) may be fetched to check signatures, never the payment data.
            for call in api.call_args_list:
                self.assertIn("jwks", call.args[1])
            notify.assert_not_called()
        request.invalidate_recordset()
        self.assertEqual(request.state, "pending")

    def test_webhook_rejects_get_and_other_methods(self):
        for method in ("GET", "PUT", "DELETE"):
            response = self.opener.request(method, self.base_url() + "/pos_payment_modo/webhook")
            self.assertIn(response.status_code, (404, 405))

    def test_webhook_status_is_not_trusted(self):
        """Even with a valid signature the outcome comes from MODO's /data, never from the body."""
        self._create()
        provider_cls = self.registry["payment.provider"]
        data = {"id": "req-1", "status": "REJECTED", "transaction_data": {"payment_request_id": "req-1"}}
        with (
            patch.object(self.registry["pos.config"], "_notify"),
            patch.object(provider_cls, "_modo_verify_webhook", return_value=True),
            patch.object(provider_cls, "_send_api_request", return_value=data),
        ):
            self._post({"id": "req-1", "status": "ACCEPTED", "signature": {}})
        self.assertEqual(self.env["pos.modo.request"].search([("request_id", "=", "req-1")]).state, "rejected")

    def test_webhook_replay_does_not_flip_final_state(self):
        self._create()
        provider_cls = self.registry["payment.provider"]
        responses = iter(
            [
                {
                    "id": "req-1",
                    "status": "ACCEPTED",
                    "transaction_data": {"payment_request_id": "req-1", "amount": "100"},
                },
                {"id": "req-1", "status": "REJECTED", "transaction_data": {"payment_request_id": "req-1"}},
            ]
        )
        with (
            patch.object(self.registry["pos.config"], "_notify"),
            patch.object(provider_cls, "_modo_verify_webhook", return_value=True),
            patch.object(provider_cls, "_send_api_request", side_effect=lambda *a, **k: next(responses)),
        ):
            self._post({"id": "req-1", "status": "ACCEPTED", "signature": {}})
            self._post({"id": "req-1", "status": "REJECTED", "signature": {}})
        self.assertEqual(self.env["pos.modo.request"].search([("request_id", "=", "req-1")]).state, "approved")

    def test_webhook_data_for_other_request_is_ignored(self):
        self._create()
        provider_cls = self.registry["payment.provider"]
        data = {
            "id": "req-OTHER",
            "status": "ACCEPTED",
            "transaction_data": {"payment_request_id": "req-OTHER", "amount": "100"},
        }
        with (
            patch.object(self.registry["pos.config"], "_notify"),
            patch.object(provider_cls, "_modo_verify_webhook", return_value=True),
            patch.object(provider_cls, "_send_api_request", return_value=data),
            mute_logger(
                "odoo.addons.pos_payment_modo.models.pos_modo_request", "odoo.addons.pos_payment_modo.controllers.main"
            ),
        ):
            self._post({"id": "req-1", "status": "ACCEPTED", "signature": {}})
        self.assertEqual(self.env["pos.modo.request"].search([("request_id", "=", "req-1")]).state, "pending")
