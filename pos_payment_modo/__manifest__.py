{
    "name": "POS MODO",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Cobro en el punto de venta con QR dinámico de MODO y Apps Bancarias.",
    "depends": ["point_of_sale", "payment_modo"],
    "data": [
        "security/ir.model.access.csv",
        "views/pos_payment_method_views.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_payment_modo/static/src/**/*",
        ],
    },
    "author": "Francisco Sulé, Plugberry",
    "license": "LGPL-3",
    "installable": True,
}
