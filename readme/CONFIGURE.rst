Requisitos
~~~~~~~~~~

* Estar dado de alta en un gateway soportado por MODO (Decidir / Decidir Plus, IPG / Fiserv,
  Getnet o Line) y haber pedido las credenciales a MODO. Llegan por mail en 48 h hábiles
  con ``username``, ``password`` y los ``processor_code``.
* Para vender desde el sitio web, instalar además ``website_sale``.
* La moneda de venta del sitio debe ser **ARS** y el comprador debe tener dirección en Argentina.
* La integración con el backend de MODO **no funciona con una VPN activa**.

Configuración del proveedor
~~~~~~~~~~~~~~~~~~~~~~~~~~~

#. Ir a *Facturación ‣ Configuración ‣ Proveedores de pago* (o *Sitio web ‣ Configuración ‣ Proveedores de pago*) y abrir **MODO**.
#. En la pestaña *Credenciales* completar:

   * **Usuario MODO** y **Contraseña MODO**: las credenciales entregadas por MODO.
   * **Nombre del comercio**: se envía en el header ``User-Agent`` de todos los requests
     (MODO rechaza los que no lo traen).
   * **Gateway**: el gateway al que está integrado el comercio. Define el monto mínimo
     por pago (Decidir y Line: $30, IPG: $0,01, Getnet: $400).
   * **Processor code**: el código de configuración del gateway informado por MODO (por ejemplo ``P1019``
     para Decidir en test).
   * **Condición de cuotas**: selector con las condiciones más comunes (código de cuota más ``CSI``,
     sin interés, o ``CCI``, con interés). Para otras combinaciones elegir *Otro (personalizado)*
     y escribir el ``cc_code``, encadenando opciones con guion (ejemplo: ``3CSI-6CSI-9CSI-12CSI``).
#. Presionar **Verificar credenciales**. Debe informar que son correctas.
#. Elegir el estado:

   * **Modo de prueba**: usa el ambiente de preproducción de MODO.
   * **Habilitado**: usa producción.
#. Publicar el proveedor para que aparezca en el sitio web.

Credenciales de prueba
~~~~~~~~~~~~~~~~~~~~~~

MODO publica credenciales genéricas de preproducción en su documentación (usuario
``PLAYDIGITAL SA-318979-preprod``). Processor codes: Decidir ``P1019``, IPG ``P1097``,
Getnet ``P1240``, Line ``P1020``. Como son compartidas por todos los integradores,
el módulo prefija el ``external_intention_id`` con un identificador de la base de datos
para evitar colisiones.

Webhook
~~~~~~~

El cierre confiable del pago es el webhook de MODO, no el retorno del navegador.

* Configurar ``web.base.url`` con una URL **pública y con HTTPS**. El módulo envía en cada payment request
  la URL ``<web.base.url>/payment/modo/webhook``.
* Si ``web.base.url`` no es pública (``localhost``, IP privada, dominios ``.local``), MODO rechazaría
  el request. En **Modo de prueba** el módulo omite el webhook y el estado se actualiza cuando el comprador
  vuelve al sitio (en ese caso MODO usa el webhook configurado en la tienda). Con el proveedor **Habilitado**
  los cobros se bloquean hasta configurar una URL pública con HTTPS.
* Para pruebas en local se puede usar un túnel (ngrok, cloudflared).
* El webhook se responde con HTTP 200; una firma inválida responde 403. Un aviso solo se acepta si trae
  el id de la orden de pago guardado al crearla; para estados finales el resultado se confirma con una
  consulta a MODO. Si esa consulta falla, responde 503 para que MODO reintente.

Copias de la base de datos
~~~~~~~~~~~~~~~~~~~~~~~~~~

Al duplicar o neutralizar una base, el proveedor MODO se deshabilita y se borran credenciales,
token y claves cacheadas. El token y las claves de MODO se descartan solos si cambian el estado,
el usuario o el processor code.

Cuotas por categoría de producto
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Para ofrecer cuotas distintas según el carrito, sobrescribir ``payment.transaction._modo_get_cc_code()``
y devolver el ``cc_code`` correspondiente.
