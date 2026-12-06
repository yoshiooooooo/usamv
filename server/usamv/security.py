"""Password hashing (scrypt, stdlib), random tokens and token hashing."""
import base64
import hashlib
import hmac
import secrets

N, R, P = 2 ** 15, 8, 1   # ~32 MiB, ~60-100 ms per check


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=N, r=R, p=P, maxmem=64 * 1024 * 1024, dklen=32)
    return "scrypt$%d$%d$%d$%s$%s" % (N, R, P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(pw: str, stored: str) -> bool:
    try:
        alg, n, r, p, salt, dk = stored.split("$")
        if alg != "scrypt":
            return False
        calc = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                              maxmem=64 * 1024 * 1024, dklen=len(base64.b64decode(dk)))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except Exception:
        return False


# A dummy hash so unknown usernames take the same time as known ones.
DUMMY_HASH = hash_password(secrets.token_hex(8))


def new_token(nbytes=32) -> str:
    return secrets.token_urlsafe(nbytes)


def token_hash(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def new_id(prefix="") -> str:
    return prefix + secrets.token_hex(6)
