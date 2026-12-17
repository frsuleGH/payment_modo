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

Uso
===

#. Abrir una sesión del punto de venta y armar la orden.
#. En la pantalla de pago elegir **MODO**: se abre una ventana con el código QR.
#. El cliente escanea el QR con MODO o con la app de su banco y confirma el pago.
#. El POS detecta la aprobación y cierra el cobro. Si el pago se rechaza, se cancela o pasan 5 minutos,
   la línea queda para reintentar.

Pendientes / limitaciones conocidas
===================================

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

Colaboradores
~~~~~~~~~~~~~

* Francisco Sulé

Este módulo es parte del proyecto `frsuleGH/payment_modo <https://github.com/frsuleGH/payment_modo/tree/19.0>`_ (rama 19.0).
