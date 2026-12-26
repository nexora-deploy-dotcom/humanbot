import base64, hashlib, hmac, os, secrets, time
from cryptography.fernet import Fernet

SECRET = os.getenv("SECRET_KEY", "dev-secret").encode()
_F = Fernet(base64.urlsafe_b64encode(hashlib.sha256(SECRET).digest()))


def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return f"{salt}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt.encode(), 240_000).hex()}"


def verify_password(pw, stored):
    if not stored or "$" not in stored:
        return False
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_password(pw, salt), stored)


def _sign(v):
    return hmac.new(SECRET, v.encode(), hashlib.sha256).hexdigest()


def make_session():
    exp = str(int(time.time()) + 86400 * 7)
    return f"{exp}.{_sign(exp)}"


def valid_session(cookie):
    if not cookie or "." not in cookie:
        return False
    exp, sig = cookie.split(".", 1)
    return hmac.compare_digest(sig, _sign(exp)) and int(exp) > time.time()


def encrypt(t):
    return _F.encrypt(t.encode()).decode()


def decrypt(t):
    return _F.decrypt(t.encode()).decode()
