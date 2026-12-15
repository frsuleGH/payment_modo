from odoo.tools import LazyTranslate

_lt = LazyTranslate(__name__)

# Rutas propias del módulo.
RETURN_SUCCESS_ROUTE = '/payment/modo/return/success'
RETURN_ERROR_ROUTE = '/payment/modo/return/error'
WEBHOOK_ROUTE = '/payment/modo/webhook'

# URLs base por ambiente (state del provider: 'test' -> preprod, 'enabled' -> producción).
API_URLS = {
    'test': 'https://merchants.preprod.playdigital.com.ar',
    'enabled': 'https://merchants.playdigital.com.ar',
}
SITE_URLS = {
    'test': 'https://site.preprod.modo.com.ar/checkout',
    'enabled': 'https://site.modo.com.ar/checkout',
}

# Solo se admite pesos argentinos.
SUPPORTED_CURRENCIES = ('ARS',)

DEFAULT_PAYMENT_METHOD_CODES = {'modo'}

# Gateways soportados por MODO y monto mínimo (ARS) para crear una payment request.
GATEWAYS = [
    ('decidir', "Decidir / Decidir Plus"),
    ('line', "Line"),
    ('ipg', "IPG / Fiserv"),
    ('getnet', "Getnet"),
]
MIN_AMOUNT_BY_GATEWAY = {
    'decidir': 30.0,
    'line': 30.0,
    'ipg': 0.01,
    'getnet': 400.0,
}

# Condiciones de cuotas (cc_code) más comunes. Cualquier otra se carga con la opción 'custom'.
# Código de cuota + CSI (sin interés, lo absorbe comercio/banco) o CCI (con interés, lo absorbe el
# comprador); varias opciones se encadenan con guion.
CC_CODE_PRESETS = [
    ('1CSI', "1 pago, sin interés (1CSI)"),
    ('3CSI', "3 cuotas sin interés (3CSI)"),
    ('6CSI', "6 cuotas sin interés (6CSI)"),
    ('3CSI-6CSI', "3 y 6 cuotas sin interés (3CSI-6CSI)"),
    ('3CSI-6CSI-9CSI-12CSI', "3, 6, 9 y 12 cuotas sin interés (3CSI-6CSI-9CSI-12CSI)"),
    ('3CCI-6CCI', "3 y 6 cuotas con interés (3CCI-6CCI)"),
    ('13CSI-16CSI', "Cuota MiPyME 3 y 6 — solo Decidir/Decidir+ (13CSI-16CSI)"),
]
CC_CODE_CUSTOM = 'custom'

DESCRIPTION_MAX_LENGTH = 100

# Estados de MODO -> estado de la transacción de Odoo.
# La doc es inconsistente entre ACCEPTED y APPROVED: se tratan ambos como aprobado.
TRANSACTION_STATUS_MAPPING = {
    'pending': ('CREATED', 'SCANNED', 'PROCESSING'),
    'done': ('ACCEPTED', 'APPROVED', 'REFUNDED', 'PARTIAL_REFUND'),
    'error': ('REJECTED',),
}

# Estados finales: solo estos pueden confirmar o rechazar un pedido y se verifican contra MODO.
FINAL_STATUSES = (
    TRANSACTION_STATUS_MAPPING['done'] + TRANSACTION_STATUS_MAPPING['error']
)
# Estados de aprobación original (los de devolución no se validan contra el monto del pedido).
APPROVED_STATUSES = ('ACCEPTED', 'APPROVED')

# Cambios en estos campos invalidan el token y las JWKS cacheados.
CACHE_DEPENDENCIES = {'state', 'modo_username', 'modo_password', 'modo_processor_code'}

# El token dura una semana; se renueva con un día de margen (límite: 10 pedidos cada 10 min).
TOKEN_RENEWAL_MARGIN_DAYS = 1
# Mínimo de segundos entre dos descargas de JWKS (evita abuso con `kid` inexistentes).
JWKS_REFRESH_MIN_SECONDS = 300

DEFAULT_ERROR_MESSAGE = _lt("El pago fue rechazado. Intentá nuevamente o usá otro medio de pago.")
