#. Configurar y probar el proveedor MODO (módulo ``payment_modo``) en
   *Facturación ‣ Configuración ‣ Proveedores de pago*.
#. El punto de venta debe cobrar en pesos: usar un diario de ventas en ARS en la configuración del POS y
   dejar disponibles solo listas de precios en ARS.
#. En *Punto de venta ‣ Configuración ‣ Métodos de pago* crear un método de tipo *Terminal*, elegir la
   terminal **MODO** y seleccionar el proveedor MODO.
#. Agregar el método de pago a la configuración del punto de venta.
#. Con el proveedor en *Habilitado*, ``web.base.url`` debe ser una URL pública con HTTPS (si no, el cobro se
   bloquea). En *Modo de prueba* el POS consulta el estado sin necesitar el webhook.
