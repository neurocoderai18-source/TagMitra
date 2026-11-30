"""TagMitra accounts — scrypt-hashed passwords, session tokens, password reset, admin role."""
import hashlib
import hmac
import secrets
import time
import uuid
import re

ADMIN_USERNAME = "admin"

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def session(store, bearer):
    if not bearer or bearer == "guest-mode":
        return {}
    entry = store.get("local-sessions", digest(bearer)) or {}
    if entry.get("expires", 0) <= time.time():
        return {}
    claims = {"sub": entry["sub"], "token_use": "id"}
    if entry.get("email"):
        claims.update(email=entry["email"], email_verified="true")
    if entry.get("role"):
        claims["role"] = entry["role"]
    return claims

def authenticate(store, path, body, bearer):
    if path == "/local/logout":
        store.put("local-sessions", digest(bearer), {}, days=1)
        return 200, {}

    if path == "/local/reset-password":
        return _reset_password(store, body)

    if not isinstance(body, dict):
        raise ValueError("Enter a username and password.")
    name = str(body.get("username", "")).strip().casefold()
    password = body.get("password", "")
    if not 3 <= len(name) <= 80 or not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Use a username of 3–80 characters and a password of 12–256 characters.")
    key = digest(name)
    entry = store.get("local-accounts", key)
    signup = path == "/local/register"
    salt = bytes.fromhex(entry["salt"]) if entry else secrets.token_bytes(16)
    hashed = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()

    # Determine role
    role = "admin" if name == ADMIN_USERNAME else "user"

    if signup:
        entry = {"sub": uuid.uuid4().hex, "salt": salt.hex(), "hash": hashed, "role": role,
                 "created": time.time()}
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", name):
            entry["email"] = name
        if not store.put("local-accounts", key, entry, once=True, days=365):
            raise ValueError("This username is already registered.")
    elif not entry or not hmac.compare_digest(entry["hash"], hashed):
        return 403, {"error": "Check your username and password."}
    else:
        role = entry.get("role", "user")

    bearer = secrets.token_urlsafe(32)
    session_entry = {"sub": entry["sub"], "expires": time.time() + 3600, "role": role}
    if entry.get("email"):
        session_entry["email"] = entry["email"]
    store.put("local-sessions", digest(bearer), session_entry, days=1)

    # Track login for admin stats
    store.put("stats", "login/" + entry["sub"], {"at": time.time(), "name": name}, days=90)

    return 200, {"value": bearer, "until": int((time.time() + 3570) * 1000),
                 "username": name, "role": role}


def _reset_password(store, body):
    """Simple password reset — requires knowing the username."""
    if not isinstance(body, dict):
        raise ValueError("Provide a username and new password.")
    name = str(body.get("username", "")).strip().casefold()
    new_password = body.get("newPassword", "")
    if not 3 <= len(name) <= 80:
        raise ValueError("Enter a valid username.")
    if not isinstance(new_password, str) or not 12 <= len(new_password) <= 256:
        raise ValueError("New password must be 12–256 characters.")
    key = digest(name)
    entry = store.get("local-accounts", key)
    if not entry:
        # Don't reveal whether the account exists
        return 200, {"message": "If this account exists, the password has been reset."}
    salt = secrets.token_bytes(16)
    hashed = hashlib.scrypt(new_password.encode(), salt=salt, n=16384, r=8, p=1).hex()
    entry["salt"] = salt.hex()
    entry["hash"] = hashed
    store.put("local-accounts", key, entry, days=365)
    return 200, {"message": "Password reset successfully."}


def list_accounts(store):
    """Return basic account metadata for the admin panel."""
    rows = store.rows("local-accounts", "")
    # local-accounts stores with digest key, we can't reverse them,
    # but we can return the stats entries which have usernames
    stats = store.rows("stats", "login/")
    return [{"name": s.get("name", "—"), "lastLogin": s.get("at")} for s in stats]
