import { Component } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

export class ModoQrPopup extends Component {
    static template = "pos_payment_modo.ModoQrPopup";
    static components = { Dialog };
    static props = {
        qrImage: String,
        formattedAmount: String,
        orderName: { type: String, optional: true },
        onCancel: Function,
        close: Function,
    };
}
