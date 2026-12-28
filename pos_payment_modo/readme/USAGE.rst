#. Abrir una sesión del punto de venta y armar la orden.
#. En la pantalla de pago elegir **MODO**: se abre una ventana con el código QR.
#. El cliente escanea el QR con MODO o con la app de su banco y confirma el pago.
#. El POS detecta la aprobación y cierra el cobro. Si el pago se rechaza, se cancela o pasan 5 minutos,
   la línea queda para reintentar.

**Pruebas en Sandbox**

Las tarjetas de prueba se asocian en la app *MODO Stage* (Android); después de agregarlas hay que cerrar y
abrir la app, y el código de seguridad (123) se ingresa al pagar. Vencimiento 01/31.

* Getnet: Visa 4123 2201 0000 7630, Visa 4784 0249 0447 0899, Mastercard 5308 4183 3041 0236.
* Decidir: Visa crédito 4507 9900 0000 1026, Mastercard crédito 5505 6841 6996 5290.
* Fiserv: Mastercard 5165 8500 0000 0008, Visa 4704 5500 0000 0005.

Cada comercio se enruta a un solo gateway: una tarjeta de otro gateway se rechaza (por ejemplo, "Bin not
found"). Para forzar un rechazo se usan montos con centavos entre 25,55 y 25,74 (por ejemplo, 25,64 es
fondos insuficientes).
