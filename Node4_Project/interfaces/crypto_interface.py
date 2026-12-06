"""Ключи, секретный идентификатор, адреса и подписи.

Криптография: кривая secp256k1, подпись ECDSA.

Закрытый ключ  - целое число k, 1 <= k < n (32 байта, 64 hex).
Открытый ключ  - точка кривой k*G в сжатом виде: байт 02 (если
                 y чётный) или 03 (если нечётный) и 32 байта
                 координаты x - всего 33 байта, 66 hex.

Секретный идентификатор и адрес записываются в "обёртке":
    обёртка(version, payload) = version ||| payload ||| контрольная_сумма,
    контрольная_сумма = первые 8 символов SHA-256(bytes(version ||| payload)).
Хэш берётся от байтов, а не от текста. Изменился один символ -
сумма не сходится.

    Секретный идентификатор: version "80", payload - закрытый ключ;
                             2 + 64 + 8 = 74 символа.
    Адрес:                   version "4b", payload - сжатый открытый
                             ключ; 2 + 66 + 8 = 76 символов.

Адрес и есть открытый ключ владельца, поэтому во входах транзакций
открытый ключ не передаётся. Разные version не дают по ошибке
вставить секрет вместо адреса.

Пример (контрольный), закрытый ключ k = 1:
    секрет: 80000000000000000000000000000000000000000000000000000000000000000141833d67
    открытый ключ: 0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798
    адрес:  4b0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798a4e0452c
Закрытый ключ k = 2:
    адрес:  4b02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee598b85c07

Общий код: обёртка, разбор секрета, проверка адреса и проверка
подписи. Интерфейс: пара ключей (создание ключа и подпись).
"""
from abc import ABC, abstractmethod

from ecdsa import SECP256k1, BadSignatureError, VerifyingKey
from ecdsa.util import sigdecode_string

from .serialization import ValidationError, is_hex, sha256_hex

SECRET_VERSION: str = "80"
"""Префикс секретного идентификатора."""

ADDRESS_VERSION: str = "4b"
"""Префикс адреса, выход которого тратится подписью владельца
ключа. Другие префиксы адресов сейчас невалидны."""

SCRIPT_ADDRESS_VERSION: str = "5c"
"""Зарезервирован под будущие адреса смарт-контрактов (хэш
скрипта); сейчас такие адреса невалидны."""

CHECKSUM_LEN: int = 8
"""Длина контрольной суммы в hex-символах (4 байта)."""

SECRET_LEN: int = 2 + 64 + CHECKSUM_LEN
"""Длина секретного идентификатора: 74."""

ADDRESS_LEN: int = 2 + 66 + CHECKSUM_LEN
"""Длина адреса: 76."""

ORDER: int = SECP256k1.order
"""n - порядок группы точек кривой secp256k1 (см. __init__)."""


# ====================================================================== обёртка

def checksum(version: str, payload: str) -> str:
    """Контрольная сумма обёртки: первые CHECKSUM_LEN символов
    SHA-256(bytes(version ||| payload)).

    Аргументы:
        version: префикс, 2 hex.
        payload: содержимое, hex.

    Возвращает:
        str: 8 hex.
    """
    return sha256_hex(bytes.fromhex(version + payload))[:CHECKSUM_LEN]


def wrap(version: str, payload: str) -> str:
    """Записывает payload в обёртку.

    Возвращает:
        str: version ||| payload ||| checksum(version, payload).
    """
    return version + payload + checksum(version, payload)


def unwrap(text: str, version: str, length: int, what: str) -> str:
    """Проверяет обёртку, введённую человеком, и достаёт payload.

    Пробелы по краям отбрасываются, буквы приводятся к нижнему
    регистру. Затем проверяется: длина length, только hex,
    префикс version, контрольная сумма сходится.

    Аргументы:
        text: строка в обёртке.
        version: ожидаемый префикс.
        length: ожидаемая длина.
        what: что проверяется (для текста ошибки).

    Возвращает:
        str: payload.

    Исключения:
        ValidationError: условие нарушено; текст называет причину.
    """
    text = str(text).strip().lower()
    if len(text) != length or not is_hex(text):
        raise ValidationError(f"{what}: длина должна быть {length}, только символы 0-9 и a-f")
    if not text.startswith(version):
        raise ValidationError(f"{what}: должен начинаться с {version}")
    payload, check = text[len(version):-CHECKSUM_LEN], text[-CHECKSUM_LEN:]
    if checksum(version, payload) != check:
        raise ValidationError(f"{what}: контрольная сумма не сходится - опечатка?")
    return payload


def parse_secret(secret: str) -> str:
    """Проверяет секретный идентификатор и достаёт закрытый ключ.

    unwrap(secret, "80", 74), затем ключ k = int(payload)
    ОБЯЗАН удовлетворять 1 <= k < n.

    Аргументы:
        secret: секретный идентификатор.

    Возвращает:
        str: закрытый ключ, 64 hex.

    Исключения:
        ValidationError: какое-либо условие нарушено.
    """
    key_hex = unwrap(secret, SECRET_VERSION, SECRET_LEN, "Секретный идентификатор")
    if not 1 <= int(key_hex, 16) < ORDER:
        raise ValidationError("Секретный идентификатор: недопустимое значение ключа")
    return key_hex


# ====================================================================== адреса

def address_to_public_key(address: str) -> str:
    """Достаёт сжатый открытый ключ из адреса: unwrap(address,
    "4b", 76), затем payload обязан начинаться с 02 или 03.

    Аргументы:
        address: адрес.

    Возвращает:
        str: открытый ключ, 66 hex.

    Исключения:
        ValidationError: адрес неверен.
    """
    key_hex = unwrap(address, ADDRESS_VERSION, ADDRESS_LEN, "Адрес")
    if key_hex[:2] not in ("02", "03"):
        raise ValidationError("Адрес: внутри должен быть сжатый открытый ключ (02... или 03...)")
    return key_hex


def is_valid_address(address: str) -> bool:
    """Проверяет адрес, полученный по сети (без исправлений).

    Аргументы:
        address: строка адреса.

    Возвращает:
        bool: True, если одновременно: длина 76; только
        hex-символы в нижнем регистре, без пробелов; префикс "4b";
        контрольная сумма сходится; payload начинается с 02 или 03
        и задаёт точку, лежащую на кривой secp256k1.
    """
    if not isinstance(address, str) or address != address.strip().lower():
        return False
    try:
        VerifyingKey.from_string(bytes.fromhex(address_to_public_key(address)), curve=SECP256k1)
        return True
    except (ValidationError, ValueError, AssertionError):
        return False


def normalize_address(text: str) -> str:
    """Проверяет адрес, введённый человеком: отбрасывает пробелы
    по краям, приводит буквы к нижнему регистру, затем применяет
    правила is_valid_address.

    Аргументы:
        text: введённый адрес.

    Возвращает:
        str: адрес в каноническом виде (нижний регистр).

    Исключения:
        ValidationError: адрес неверен; текст называет причину
            (длина, префикс, контрольная сумма, не точка кривой).
    """
    address = str(text).strip().lower()
    if not is_valid_address(address):
        address_to_public_key(address)          # бросит понятную ошибку про длину/контрольную сумму
        raise ValidationError("Адрес: это не точка кривой secp256k1")
    return address


# ====================================================================== подпись

def verify(address: str, digest_hex: str, signature_hex: str) -> bool:
    """Проверяет подпись владельца адреса (консенсус).

    Подпись верна, если одновременно: адрес проходит
    is_valid_address (в том числе только нижний регистр);
    digest_hex - 64 hex; подпись - ровно 128 hex (64 байта);
    r = int(первые 64 символа), s = int(последние 64)
    и 1 <= r < n, 1 <= s <= floor(n / 2) (форма low-S);
    стандартная проверка ECDSA для открытого ключа из адреса
    и числа z = int(digest_hex) успешна (хэш НЕ хэшируется
    повторно).

    Аргументы:
        address: адрес владельца.
        digest_hex: подписанный хэш, 64 hex.
        signature_hex: подпись.

    Возвращает:
        bool: True, если подпись верна. При любой ошибке
        формата - False (исключений нет).
    """
    if not (is_valid_address(address) and is_hex(digest_hex, 64) and is_hex(signature_hex, 128)):
        return False
    try:
        vk = VerifyingKey.from_string(bytes.fromhex(address_to_public_key(address)), curve=SECP256k1)
        sig = bytes.fromhex(signature_hex)
        r, s = sigdecode_string(sig, ORDER)
        if not (1 <= r < ORDER and 1 <= s <= ORDER // 2):
            return False
        return vk.verify_digest(sig, bytes.fromhex(digest_hex), sigdecode=sigdecode_string)
    except (BadSignatureError, ValidationError, ValueError, AssertionError):
        return False


# ====================================================================== пара ключей

class KeyPairInterface(ABC):
    """Пара ключей одного участника сети.

    Закрытый ключ хранится только в памяти объекта и никогда
    не передаётся по сети.

    Атрибуты:
        public_key_hex: Сжатый открытый ключ, 66 hex
            (начинается с 02 или 03).
        address: Адрес владельца: wrap("4b", public_key_hex).
    """
    public_key_hex: str
    address: str

    @classmethod
    @abstractmethod
    def generate(cls) -> "KeyPairInterface":
        """Создаёт пару со случайным закрытым ключом
        1 <= k < n из криптографически стойкого генератора.

        Возвращает:
            KeyPairInterface: новая пара ключей.
        """
        pass

    @classmethod
    @abstractmethod
    def from_secret(cls, secret: str) -> "KeyPairInterface":
        """Восстанавливает пару по секретному идентификатору:
        закрытый ключ = parse_secret(secret).

        Аргументы:
            secret: секретный идентификатор.

        Возвращает:
            KeyPairInterface: пара ключей.

        Исключения:
            ValidationError: неверный секрет (см. parse_secret).
        """
        pass

    @property
    @abstractmethod
    def secret(self) -> str:
        """Секретный идентификатор для входа в кошелёк:
        wrap("80", закрытый ключ в виде 64 hex).

        Возвращает:
            str: 74 hex.
        """
        pass

    @abstractmethod
    def sign(self, digest_hex: str) -> str:
        """Подписывает 32-байтный хэш (ECDSA, secp256k1).

        Подписывается само число z = int(digest_hex): хэш НЕ
        хэшируется повторно. Подпись - пара (r, s); если
        s > floor(n / 2), s заменяется на n - s (форма low-S,
        ОБЯЗАТЕЛЬНО, иначе verify отвергнет подпись). Одноразовое
        число СЛЕДУЕТ выбирать детерминированно по RFC 6979
        с SHA-256: тогда одна и та же транзакция всегда даёт
        одну и ту же подпись.

        Пример (контрольный): ключ k = 1, digest
        6dca8650249a1d89bbe9122b4b12f7b34bc697fc98b6be6b9a23cc6414027b36
        -> 7ceb7473906edbdda4262debb6e4769bd2086d7814635d877922325ba399db51
           535d4f2b3b3fee6dcf1d8523415890b4b25f1d6e5d0cc9bddffe670f48d7e5c4
        (одна строка, по RFC 6979).

        Аргументы:
            digest_hex: подписываемый хэш, 64 hex.

        Возвращает:
            str: r ||| s, каждое - 32 байта big-endian; всего 128 hex.

        Исключения:
            ValidationError: digest_hex - не 64 hex.
        """
        pass
