"""Verificación de firmas JWS (Flat JSON Serialization, RFC 7515 §7.2.2) de los webhooks de MODO."""
import base64
import ipaddress
import json
from urllib.parse import urlparse

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

_HASHES = {'256': hashes.SHA256, '384': hashes.SHA384, '512': hashes.SHA512}


def _b64d(value):
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def _int(value):
    return int.from_bytes(_b64d(value), 'big')


def _public_key(jwk):
    if jwk.get('kty') == 'RSA':
        return rsa.RSAPublicNumbers(_int(jwk['e']), _int(jwk['n'])).public_key()
    if jwk.get('kty') == 'EC':
        curve = {'P-256': ec.SECP256R1, 'P-384': ec.SECP384R1, 'P-521': ec.SECP521R1}[jwk['crv']]()
        return ec.EllipticCurvePublicNumbers(_int(jwk['x']), _int(jwk['y']), curve).public_key()
    raise ValueError("Unsupported JWK type")


def get_jws_kid(jws):
    """Return the `kid` of the JWS protected header (or None)."""
    header = json.loads(_b64d(jws['protected']))
    return header.get('kid')


def verify_jws(jws, jwks):
    """Verify a flat JWS against a JWKS and return the decoded payload (dict).

    :param dict jws: {'protected', 'payload', 'signature', ...}
    :param dict jwks: {'keys': [...]}
    :raise ValueError: if the signature is not valid or the key is not found.
    """
    header = json.loads(_b64d(jws['protected']))
    alg = header.get('alg', '')
    kid = header.get('kid')
    keys = jwks.get('keys', [])
    candidates = [k for k in keys if kid is None or k.get('kid') == kid]
    if not candidates:
        raise ValueError("Signing key not found")
    signing_input = f"{jws['protected']}.{jws['payload']}".encode()
    signature = _b64d(jws['signature'])
    hash_cls = _HASHES.get(alg[2:])
    if alg[:2] not in ('RS', 'ES') or not hash_cls:
        raise ValueError(f"Unsupported algorithm {alg}")
    for jwk in candidates:
        key = _public_key(jwk)
        try:
            if alg.startswith('RS'):
                key.verify(signature, signing_input, padding.PKCS1v15(), hash_cls())
            else:
                half = len(signature) // 2
                der = encode_dss_signature(
                    int.from_bytes(signature[:half], 'big'), int.from_bytes(signature[half:], 'big')
                )
                key.verify(der, signing_input, ec.ECDSA(hash_cls()))
            return json.loads(_b64d(jws['payload']))
        except (InvalidSignature, TypeError):
            continue
    raise ValueError("Invalid signature")


def is_public_url(url):
    """Whether `url` is an http(s) URL pointing to a publicly reachable host."""
    parsed = urlparse(url or '')
    host = (parsed.hostname or '').lower()
    if parsed.scheme not in ('http', 'https') or not host:
        return False
    if host == 'localhost' or host.endswith(('.localhost', '.local', '.internal', '.lan')):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return '.' in host  # Nombre de dominio.
    return ip.is_global
