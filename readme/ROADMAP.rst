* Confirmar con un webhook real de MODO el payload completo; la documentación no detalla sus campos
  y la búsqueda de la transacción asume ``external_intention_id``, ``message`` o el ``id`` de la payment request.
* La documentación de MODO es inconsistente entre ``ACCEPTED`` y ``APPROVED``; ambos se tratan como aprobado.
* La validación del monto cobrado asume que, con planes ``CCI``, el monto informado por MODO es
  mayor o igual al del pedido (incluye el interés); falta confirmarlo con un pago real en cuotas con interés.
* No se envían ``customer`` ni ``items`` en la payment request (son opcionales).
* Cron de reconciliación que consulte ``GET /data`` para las transacciones pendientes.
* Retorno con aviso de reintento también para el portal (facturas, presupuestos y links de pago).
* Punto de venta: probar con ``pos_online_payment``; el cobro presencial (terminal o QR dinámico)
  requiere la documentación del canal presencial de MODO.
* No soporta tokenización ni operaciones de validación.
