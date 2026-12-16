Pago desde el sitio web
~~~~~~~~~~~~~~~~~~~~~~~

#. Agregar productos al carrito y avanzar hasta el paso de pago.
#. Elegir **MODO y Apps Bancarias** y presionar *Pay now*.
#. El comprador es redirigido al Site de pagos de MODO y paga con su app bancaria.
#. Al volver, el pedido se confirma. Si el pago fue rechazado o abandonado, se vuelve al paso
   de pago con un aviso y se puede reintentar (cada intento genera una nueva payment request).

Devoluciones
~~~~~~~~~~~~

Desde la transacción de pago, usar el botón de devolución (total o parcial). Toda devolución
se hace por la API de MODO; si se gestiona por fuera, MODO no actualiza el estado. Restricciones
por gateway: Getnet aplica D+1 y Payway con cuenta bancaria solo admite devolución total.

Pruebas en preproducción
~~~~~~~~~~~~~~~~~~~~~~~~

* El QR de preproducción solo lo lee la **app de stage de MODO** (Android, distribuida por
  Firebase App Tester). Los bancos reales no lo reconocen.
* En la app: código SMS ``000000``; tarjeta de prueba con CVV ``123`` y vencimiento ``01/31``.
* Para forzar rechazos, el monto del pedido debe ser uno de la tabla de MODO; por ejemplo
  ``25.64`` devuelve ``INSUFFICIENT_FUNDS`` y ``25.61`` devuelve ``DENIED``.
* Cada payment request vence a los 10 minutos y es de un solo uso.
