#. Configurar y probar el proveedor MODO (módulo ``payment_modo``) en
   *Facturación ‣ Configuración ‣ Proveedores de pago*.
#. El punto de venta debe cobrar en pesos: usar un diario de ventas en ARS en la configuración del POS y
   dejar disponibles solo listas de precios en ARS.
#. En *Punto de venta ‣ Configuración ‣ Métodos de pago* crear un método de tipo *Terminal*, elegir la
   terminal **MODO** y seleccionar el proveedor MODO.
#. Agregar el método de pago a la configuración del punto de venta.
#. Con el proveedor en *Habilitado*, ``web.base.url`` debe ser una URL pública con HTTPS (si no, el cobro se
   bloquea). En *Modo de prueba* el POS consulta el estado sin necesitar el webhook.

**Cuotas**

El plan de cuotas sale del *cc_code* del proveedor MODO (``payment_modo``). Cada condición es el código del
adquirente más el costo: ``CSI`` (el comercio absorbe el costo) o ``CCI`` (lo absorbe el comprador). Por
ejemplo ``1CSI`` (un pago), ``3CSI-6CSI`` (3 y 6 cuotas sin interés) o ``3CCI-6CCI`` (3 y 6 cuotas con
interés). Los planes habilitados dependen de lo que MODO activó para el comercio; MODO acepta cualquier
valor al crear el cobro, pero el comprador solo verá las cuotas que existan para su tarjeta.

Con planes ``CCI`` el comprador paga un monto mayor al de la venta: el POS acepta montos iguales o
mayores. Sin interés exige el monto exacto.

**Monto mínimo**

Cada gateway tiene un mínimo para crear cobros (por ejemplo, Getnet $400 y Decidir $30); por debajo MODO
rechaza el pedido. Con cuotas, algunos gateways exigen un mínimo por cuota.
