import secrets
import hashlib

def generate_api_key():
    return secrets.token_urlsafe(32)

def hash_api_key(api_key: str):
    return hashlib.sha256(
        api_key.encode("utf-8")
    ).hexdigest()

def verify_api_key(api_key: str, api_key_hash: str):
    return hash_api_key(api_key) == api_key_hash