* El POS no verifica el monto mínimo del gateway: por debajo del mínimo MODO rechaza la creación del cobro y
  se muestra el error.
* El webhook solo funciona con una URL pública; en local o en pruebas el POS consulta el estado cada 4
  segundos.
* En planes ``CCI`` la línea de pago queda por el monto de la venta, aunque el comprador haya pagado intereses.

**Seguridad**

* Los montos y ids que llegan del navegador se validan (número finito mayor a cero, texto de largo acotado)
  antes de llamar a MODO.
* Solo los usuarios del POS pueden crear, consultar o cancelar cobros, y el método de pago debe pertenecer a
  una sesión abierta del punto de venta indicado.
* El webhook no confía en su cuerpo: verifica la firma JWS y el resultado se lee siempre de MODO
  (``/data``). Un cobro cancelado o ya resuelto no cambia de estado.
* Los cajeros solo pueden leer los cobros (``pos.modo.request``) y no ven las credenciales del proveedor.
