========
POS MODO
========

.. Archivo armado a partir de los fragmentos de readme/ (estilo OCA).
   Editar los fragmentos y regenerar; no modificar este archivo a mano.

.. |badge1| image:: https://img.shields.io/badge/licence-LGPL--3-blue.png
    :target: http://www.gnu.org/licenses/lgpl-3.0-standalone.html
    :alt: License: LGPL-3
.. |badge2| image:: https://img.shields.io/badge/github-frsuleGH%2Fpayment_modo-lightgray.png?logo=github
    :target: https://github.com/frsuleGH/payment_modo/tree/19.0
    :alt: frsuleGH/payment_modo

|badge1| |badge2|

Cobro en el punto de venta con **MODO y Apps Bancarias** mediante un código QR dinámico.

Al cobrar con el método de pago MODO, el POS crea una orden de pago en MODO (la misma API del botón de
pago de ``payment_modo``), muestra el QR en una ventana y espera la confirmación. Cuando el pago se aprueba
cierra el cobro automáticamente.

* El QR es dinámico: lleva el monto y solo sirve para esa venta.
* El resultado se obtiene siempre de ``GET /v2/payment-requests/{id}/data``; el webhook solo avisa al POS
  para que consulte sin esperar.
* Si el webhook no llega (por ejemplo sin URL pública), el POS consulta a MODO cada pocos segundos.
* Solo pesos argentinos (ARS).

**Tabla de contenidos**

.. contents::
   :local:

Configuración
=============

Requisitos
~~~~~~~~~~

* Módulo ``payment_modo`` instalado, con un proveedor MODO configurado y probado
  (*Verificar credenciales*).
* Punto de venta que cobre en **pesos argentinos (ARS)**.

Pasos
~~~~~

#. Configurar y probar el proveedor MODO (módulo ``payment_modo``) en
   *Facturación ‣ Configuración ‣ Proveedores de pago*.
#. El punto de venta debe cobrar en pesos: usar un diario de ventas en ARS en la configuración del POS y
   dejar disponibles solo listas de precios en ARS.
#. En *Punto de venta ‣ Configuración ‣ Métodos de pago* crear un método de tipo *Terminal*, elegir la
   terminal **MODO** y seleccionar el proveedor MODO.
#. Agregar el método de pago a la configuración del punto de venta.
#. Con el proveedor en *Habilitado*, ``web.base.url`` debe ser una URL pública con HTTPS (si no, el cobro se
   bloquea). En *Modo de prueba* el POS consulta el estado sin necesitar el webhook.

Cuotas
~~~~~~

El plan de cuotas sale del *cc_code* del proveedor MODO (``payment_modo``). Cada condición es el código del
adquirente más el costo: ``CSI`` (el comercio absorbe el costo) o ``CCI`` (lo absorbe el comprador). Por
ejemplo ``1CSI`` (un pago), ``3CSI-6CSI`` (3 y 6 cuotas sin interés) o ``3CCI-6CCI`` (3 y 6 cuotas con
interés). Los planes habilitados dependen de lo que MODO activó para el comercio; MODO acepta cualquier
valor al crear el cobro, pero el comprador solo verá las cuotas que existan para su tarjeta.

Con planes ``CCI`` el comprador paga un monto mayor al de la venta: el POS acepta montos iguales o
mayores. Sin interés exige el monto exacto.

Monto mínimo
~~~~~~~~~~~~~

Cada gateway tiene un mínimo para crear cobros (por ejemplo, Getnet $400 y Decidir $30); por debajo MODO
rechaza el pedido. Con cuotas, algunos gateways exigen un mínimo por cuota.

Uso
===

#. Abrir una sesión del punto de venta y armar la orden.
#. En la pantalla de pago elegir **MODO**: se abre una ventana con el código QR.
#. El cliente escanea el QR con MODO o con la app de su banco y confirma el pago.
#. El POS detecta la aprobación y cierra el cobro. Si el pago se rechaza, se cancela o pasan 5 minutos,
   la línea queda para reintentar.

Pruebas en Sandbox
~~~~~~~~~~~~~~~~~~

Las tarjetas de prueba se asocian en la app *MODO Stage* (Android); después de agregarlas hay que cerrar y
abrir la app, y el código de seguridad (123) se ingresa al pagar. Vencimiento 01/31.

* Getnet: Visa 4123 2201 0000 7630, Visa 4784 0249 0447 0899, Mastercard 5308 4183 3041 0236.
* Decidir: Visa crédito 4507 9900 0000 1026, Mastercard crédito 5505 6841 6996 5290.
* Fiserv: Mastercard 5165 8500 0000 0008, Visa 4704 5500 0000 0005.

Cada comercio se enruta a un solo gateway: una tarjeta de otro gateway se rechaza (por ejemplo, "Bin not
found"). Para forzar un rechazo se usan montos con centavos entre 25,55 y 25,74 (por ejemplo, 25,64 es
fondos insuficientes).

Problemas conocidos
===================

* El POS no verifica el monto mínimo del gateway: por debajo del mínimo MODO rechaza la creación del cobro y
  se muestra el error.
* El webhook solo funciona con una URL pública; en local o en pruebas el POS consulta el estado cada 4
  segundos.
* En planes ``CCI`` la línea de pago queda por el monto de la venta, aunque el comprador haya pagado intereses.

Seguridad
~~~~~~~~~

* Los montos y ids que llegan del navegador se validan (número finito mayor a cero, texto de largo acotado)
  antes de llamar a MODO.
* Solo los usuarios del POS pueden crear, consultar o cancelar cobros, y el método de pago debe pertenecer a
  una sesión abierta del punto de venta indicado.
* El webhook no confía en su cuerpo: verifica la firma JWS y el resultado se lee siempre de MODO
  (``/data``). Un cobro cancelado o ya resuelto no cambia de estado.
* Los cajeros solo pueden leer los cobros (``pos.modo.request``) y no ven las credenciales del proveedor.

Pendientes
==========

* Devolución de pagos desde el POS (``/refund`` de MODO).
* Confirmar con MODO que el API esté habilitado para cobro presencial y si existe un endpoint para cancelar
  una orden de pago.
* Plan de cuotas por venta o por categoría (hoy se usa el cc_code del proveedor).
* Tour de pruebas del POS.

Bug Tracker
===========

Los bugs se gestionan en `GitHub Issues <https://github.com/frsuleGH/payment_modo/issues>`_.
Antes de reportar, verificá que no esté ya informado.

Créditos
========

Autores
~~~~~~~

* Francisco Sulé
* Plugberry

Colaboradores
~~~~~~~~~~~~~

* Francisco Sulé

Este módulo es parte del proyecto `frsuleGH/payment_modo <https://github.com/frsuleGH/payment_modo/tree/19.0>`_ (rama 19.0).
