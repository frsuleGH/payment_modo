{
    "name": "Payment Provider: MODO",
    "version": "19.0.1.0.0",
    "category": "Accounting/Payment Providers",
    "sequence": 350,
    "summary": "Cobros con MODO y Apps Bancarias (Botón de pago SDK v2, redirección al Site de pagos).",
    "depends": ["payment"],
    "data": [
        "views/payment_modo_templates.xml",
        "views/payment_provider_views.xml",
        "data/payment_method_data.xml",
        "data/payment_provider_data.xml",
    ],
    "demo": [
        "demo/payment_provider_demo.xml",
    ],
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "author": "Francisco Sulé, Plugberry",
    "license": "LGPL-3",
    "installable": True,
}
