"""Ключи secp256k1 и подписи ECDSA в формате протокола."""
from __future__ import annotations
import secrets
from ecdsa import SECP256k1, SigningKey
from ecdsa.util import sigdecode_string, sigencode_string
from interfaces.crypto_interface import (
    KeyPairInterface, wrap, parse_secret, verify, normalize_address,
    is_valid_address, address_to_public_key, ORDER,
)
from interfaces.serialization import ValidationError, is_hex

class KeyPair(KeyPairInterface):
    def __init__(self, private_hex: str):
        if not is_hex(private_hex, 64) or not 1 <= int(private_hex, 16) < ORDER:
            raise ValidationError("Закрытый ключ имеет неверный формат")
        self._private_hex = private_hex
        self._signing_key = SigningKey.from_string(bytes.fromhex(private_hex), curve=SECP256k1)
        self.public_key_hex = self._signing_key.verifying_key.to_string("compressed").hex()
        self.address = wrap("4b", self.public_key_hex)

    @classmethod
    def generate(cls) -> "KeyPair":
        while True:
            candidate = secrets.token_hex(32)
            if 1 <= int(candidate, 16) < ORDER:
                return cls(candidate)

    @classmethod
    def from_secret(cls, secret: str) -> "KeyPair":
        return cls(parse_secret(secret))

    @property
    def secret(self) -> str:
        return wrap("80", self._private_hex)

    def sign(self, digest_hex: str) -> str:
        if not is_hex(digest_hex, 64):
            raise ValidationError("Для подписи нужен хэш длиной 64 hex")
        raw = self._signing_key.sign_digest_deterministic(
            bytes.fromhex(digest_hex), hashfunc=__import__("hashlib").sha256,
            sigencode=sigencode_string,
        )
        r, s = sigdecode_string(raw, ORDER)
        if s > ORDER // 2:
            s = ORDER - s
        return sigencode_string(r, s, ORDER).hex()

__all__ = ["KeyPair", "verify", "normalize_address", "is_valid_address", "address_to_public_key"]
