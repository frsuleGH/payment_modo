=====================
MODO Payment Provider
=====================

.. Archivo armado a partir de los fragmentos de readme/ (estilo OCA).
   Editar los fragmentos y regenerar; no modificar este archivo a mano.

.. |badge1| image:: https://img.shields.io/badge/licence-LGPL--3-blue.png
    :target: http://www.gnu.org/licenses/lgpl-3.0-standalone.html
    :alt: License: LGPL-3
.. |badge2| image:: https://img.shields.io/badge/github-frsuleGH%2Fpayment_modo-lightgray.png?logo=github
    :target: https://github.com/frsuleGH/payment_modo/tree/19.0
    :alt: frsuleGH/payment_modo

|badge1| |badge2|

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

**Tabla de contenidos**

.. contents::
   :local:

Configuración
=============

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

Uso
===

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

Pendientes / limitaciones conocidas
===================================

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

Bug Tracker
===========

Los bugs se gestionan en `GitHub Issues <https://github.com/frsuleGH/payment_modo/issues>`_.
Antes de reportar, verificá que no esté ya informado.

Créditos
========

Autores
~~~~~~~

* Francisco Sulé

Colaboradores
~~~~~~~~~~~~~

* Francisco Sulé

Este módulo es parte del proyecto `frsuleGH/payment_modo <https://github.com/frsuleGH/payment_modo/tree/19.0>`_ (rama 19.0).
