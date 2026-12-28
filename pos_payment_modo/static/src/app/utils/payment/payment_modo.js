import { _t } from "@web/core/l10n/translation";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { register_payment_method } from "@point_of_sale/app/services/pos_store";
import { ModoQrPopup } from "@pos_payment_modo/app/components/modo_qr_popup/modo_qr_popup";

// El webhook avisa al instante; la consulta periódica cubre que no llegue (p. ej. sin URL pública).
const POLL_INTERVAL = 4000;
// Tiempo máximo de espera del pago antes de cancelar el cobro.
const PAYMENT_TIMEOUT = 5 * 60 * 1000;

export class PaymentModo extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.request = null;
        this.resolver = null;
        this.pollTimer = null;
        this.closePopup = null;
        this.checking = false;
        this.startedAt = 0;
    }

    async sendPaymentRequest(uuid) {
        await super.sendPaymentRequest(...arguments);
        const order = this.pos.getOrder();
        const line = order.getSelectedPaymentline();
        // Mientras se crea la orden de pago no se puede cancelar.
        line.setPaymentStatus("waitingCapture");
        let request;
        try {
            request = await this.env.services.orm.silent.call(
                "pos.payment.method",
                "modo_create_payment_request",
                [[this.payment_method_id.id], line.amount, order.uuid, this.pos.config.id]
            );
        } catch (error) {
            this._showMsg(error.data?.message || error.message || String(error), _t("System error"));
            return false;
        }
        this.request = request;
        line.transaction_id = request.request_id;
        line.setPaymentStatus("waitingCard");
        this.startedAt = Date.now();
        this.closePopup = this.env.services.dialog.add(
            ModoQrPopup,
            {
                qrImage: request.qr_image,
                formattedAmount: this.env.utils.formatCurrency(line.amount),
                orderName: order.pos_reference || order.name,
                onCancel: () => this._cancelFromPopup(),
            },
            { onClose: () => this._cancelFromPopup() }
        );
        return new Promise((resolve) => {
            this.resolver = resolve;
            this.pollTimer = setInterval(() => this._poll(), POLL_INTERVAL);
        });
    }

    async sendPaymentCancel(order, uuid) {
        await super.sendPaymentCancel(...arguments);
        await this._cancelRequest();
        this._finish(false);
        return true;
    }

    /** Called when the server tells (through the bus) that the payment request changed. */
    handleModoWebhook() {
        return this._check();
    }

    close() {
        this._clear();
        super.close(...arguments);
    }

    // private methods
    async _poll() {
        if (Date.now() - this.startedAt > PAYMENT_TIMEOUT) {
            await this._cancelRequest();
            this._finish(false, _t("Se agotó el tiempo de espera del pago."));
            return;
        }
        await this._check();
    }

    async _check() {
        if (!this.request || !this.resolver || this.checking) {
            return;
        }
        this.checking = true;
        try {
            const result = await this.env.services.orm.silent.call(
                "pos.payment.method",
                "modo_check_payment_request",
                [[this.payment_method_id.id], this.request.request_id]
            );
            if (result.state === "approved") {
                this._finish(true);
            } else if (["rejected", "cancelled", "error"].includes(result.state)) {
                this._finish(false, result.message || _t("El pago no fue aprobado."));
            }
        } catch {
            // Error transitorio (red, MODO): se vuelve a consultar en el próximo ciclo.
        } finally {
            this.checking = false;
        }
    }

    async _cancelFromPopup() {
        if (!this.resolver) {
            return; // El cierre del popup lo provocó el propio flujo.
        }
        await this._cancelRequest();
        this._finish(false);
    }

    async _cancelRequest() {
        if (!this.request) {
            return;
        }
        try {
            await this.env.services.orm.silent.call(
                "pos.payment.method",
                "modo_cancel_payment_request",
                [[this.payment_method_id.id], this.request.request_id]
            );
        } catch {
            // Si falla, el timeout del POS y la validación del servidor evitan un cobro huérfano.
        }
    }

    _finish(success, message) {
        // El estado de la línea (hecho / reintentar) lo fija el POS según el resultado.
        const resolver = this.resolver;
        this.resolver = null;
        this._clear();
        if (message) {
            this._showMsg(message, _t("Payment"));
        }
        resolver?.(success);
    }

    _clear() {
        clearInterval(this.pollTimer);
        this.pollTimer = null;
        const closePopup = this.closePopup;
        this.closePopup = null;
        closePopup?.();
    }

    _showMsg(msg, title) {
        this.env.services.dialog.add(AlertDialog, {
            title: _t("MODO %s", title),
            body: msg,
        });
    }
}

register_payment_method("modo", PaymentModo);
