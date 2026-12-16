Proveedor de pago para **MODO** (Botón de pago SDK v2), pensado para tiendas Odoo en Argentina.

El comprador elige **MODO y Apps Bancarias** en el checkout, es redirigido al Site de pagos de
MODO y paga con la app de su banco (QR en desktop, selección de app en mobile).

Características:

* La payment request se crea siempre desde el backend; las credenciales nunca llegan al frontend.
* Token de MODO cacheado en el proveedor (dura una semana; el límite es de 10 pedidos cada 10 minutos).
* Webhook con verificación de la firma JWS contra las JWKS de MODO.
* Retorno del comprador (``callbackSuccess`` / ``callback``) con consulta a ``GET /data``.
  Si el pago fue rechazado o abandonado, el checkout web vuelve al paso de pago con un aviso para reintentar.
* Devoluciones totales y parciales a través de la API de MODO.
* Solo ARS. Monto mínimo según el gateway.
