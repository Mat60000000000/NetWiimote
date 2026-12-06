"""Ed25519 en Python pur (RFC 8032, section 5.1), sans aucune dependance : seulement hashlib.

Signature des mises a jour NetWiimote (etape 5 de la publication). Ce fichier ne contient AUCUNE cle.
  public_key(graine)            -> cle publique (32 octets) d'une graine de cle privee (32 octets)
  sign(graine, message)         -> signature (64 octets), deterministe (RFC 8032 5.1.6)
  verify(publique, message, sig)-> True / False ; ne leve jamais d'exception (entree mal formee = False)
Verification stricte : longueurs exactes, point R et cle publique decodes selon 5.1.3 (coordonnee >= p ou point
hors courbe refuses), S < L (refuse une signature « malleable » S + L), puis [S]B = R + [k]A (5.1.7).
Pas pense pour etre a temps constant : la signature se fait chez l'auteur, sur son PC, avec sa cle hors ligne.
Teste par installateur\\bancs\\banc_ed25519.py (exemples officiels de la RFC 8032 + signatures modifiees)."""
import hashlib

p = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493          # ordre du groupe
d = -121665 * pow(121666, p - 2, p) % p
SQRT_M1 = pow(2, (p - 1) // 4, p)


def _sha512(*parts):
    h = hashlib.sha512()
    for x in parts:
        h.update(x)
    return h.digest()


def _int(b):
    return int.from_bytes(b, "little")


# points en coordonnees etendues (X, Y, Z, T), x = X/Z, y = Y/Z, x*y = T/Z
def _add(P, Q):
    A = (P[1] - P[0]) * (Q[1] - Q[0]) % p
    B = (P[1] + P[0]) * (Q[1] + Q[0]) % p
    C = 2 * P[3] * Q[3] * d % p
    D = 2 * P[2] * Q[2] % p
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % p, G * H % p, F * G % p, E * H % p)


def _mul(s, P):
    Q = (0, 1, 1, 0)                                         # element neutre
    while s > 0:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    return Q


def _equal(P, Q):
    return (P[0] * Q[2] - Q[0] * P[2]) % p == 0 and (P[1] * Q[2] - Q[1] * P[2]) % p == 0


def _recover_x(y, sign):
    if y >= p:
        return None
    x2 = (y * y - 1) * pow(d * y * y + 1, p - 2, p) % p
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (p + 3) // 8, p)
    if (x * x - x2) % p != 0:
        x = x * SQRT_M1 % p
    if (x * x - x2) % p != 0:
        return None
    if (x & 1) != sign:
        x = p - x
    return x


_gy = 4 * pow(5, p - 2, p) % p
_gx = _recover_x(_gy, 0)
G = (_gx, _gy, 1, _gx * _gy % p)


def _compress(P):
    zinv = pow(P[2], p - 2, p)
    x, y = P[0] * zinv % p, P[1] * zinv % p
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decompress(s):
    if len(s) != 32:
        return None
    y = _int(s)
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % p)


def _secret_expand(seed):
    if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
        raise ValueError("une graine de cle privee fait 32 octets")
    h = _sha512(bytes(seed))
    a = _int(h[:32])
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed):
    a, _ = _secret_expand(seed)
    return _compress(_mul(a, G))


def sign(seed, msg):
    a, prefix = _secret_expand(seed)
    A = _compress(_mul(a, G))
    r = _int(_sha512(prefix, msg)) % L
    R = _compress(_mul(r, G))
    k = _int(_sha512(R, A, msg)) % L
    S = (r + k * a) % L
    return R + int.to_bytes(S, 32, "little")


def verify(public, msg, signature):
    try:
        if not isinstance(public, (bytes, bytearray)) or not isinstance(signature, (bytes, bytearray)):
            return False
        if not isinstance(msg, (bytes, bytearray)) or len(public) != 32 or len(signature) != 64:
            return False
        A = _decompress(bytes(public))
        if A is None:
            return False
        Rs = bytes(signature[:32])
        R = _decompress(Rs)
        if R is None:
            return False
        S = _int(signature[32:])
        if S >= L:
            return False
        k = _int(_sha512(Rs, bytes(public), bytes(msg))) % L
        return _equal(_mul(S, G), _add(R, _mul(k, A)))
    except Exception:
        return False
