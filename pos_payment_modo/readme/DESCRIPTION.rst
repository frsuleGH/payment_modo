Cobro en el punto de venta con **MODO y Apps Bancarias** mediante un código QR dinámico.

Al cobrar con el método de pago MODO, el POS crea una orden de pago en MODO (la misma API del botón de
pago de ``payment_modo``), muestra el QR en una ventana y espera la confirmación. Cuando el pago se aprueba
cierra el cobro automáticamente.

* El QR es dinámico: lleva el monto y solo sirve para esa venta.
* El resultado se obtiene siempre de ``GET /v2/payment-requests/{id}/data``; el webhook solo avisa al POS
  para que consulte sin esperar.
* Si el webhook no llega (por ejemplo sin URL pública), el POS consulta a MODO cada pocos segundos.
* Solo pesos argentinos (ARS).
