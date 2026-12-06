"""Фраза восстановления: закрытый ключ, записанный 24 словами
(общий код).

Локальный формат кошелька: в сеть фраза не передаётся, поэтому
на совместимость узлов не влияет; общий код нужен, чтобы фраза,
записанная в одной реализации, открывала кошелёк в любой другой.
Кто знает фразу, тот владеет монетами.

Кодировка как в BIP39 для 256 бит:
    биты  = закрытый ключ (256 бит) ||| первые 8 бит SHA-256(32 байта ключа)
            - всего 264 бита;
    слова = 24 группы по 11 бит, старшие биты первыми; каждая группа -
            номер слова в словаре (0...2047).
Преобразование прямое: без PBKDF2 и без пароля к фразе. Поэтому
другие кошельки BIP39 выведут из той же фразы другой ключ.

Пример (контрольный):
    ключ = 32 байта 0x7f ->
    "legal winner thank year wave sausage worth useful
     legal winner thank year wave sausage worth useful
     legal winner thank year wave sausage worth title"
    ключ = 1 -> 23 раза "abandon", затем "diesel".
"""
import hashlib
import re
from pathlib import Path

from .serialization import ValidationError, is_hex

WORDS_COUNT: int = 24
"""Число слов во фразе."""

WORDLIST: list[str] = Path(__file__).with_name("wordlist_en.txt").read_text(encoding="ascii").split()
"""Английский словарь BIP39 (файл wordlist_en.txt рядом с модулем,
SHA-256 файла 2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda):
2048 слов в установленном BIP39 порядке (номер слова - позиция,
считая с 0). Первые 4 буквы каждого слова уникальны."""
if len(WORDLIST) != 2048:
    raise RuntimeError("wordlist_en.txt повреждён: в словаре BIP39 должно быть 2048 слов")

_INDEX = {word: i for i, word in enumerate(WORDLIST)}
_BY_PREFIX = {word[:4]: i for i, word in enumerate(WORDLIST)}
_NUMBERING = re.compile(r"^\d+[.)]?$")          # "1.", "2)" при копировании из интерфейса


def key_to_words(key_hex: str) -> list[str]:
    """Записывает закрытый ключ словами (см. кодировку выше).

    Аргументы:
        key_hex: закрытый ключ, 64 hex.

    Возвращает:
        list[str]: 24 слова из WORDLIST.

    Исключения:
        ValidationError: ключ - не 64 hex.
    """
    if not is_hex(key_hex, 64):
        raise ValidationError("Фраза восстановления: ключ должен содержать 64 hex-символа")
    key = bytes.fromhex(key_hex)
    bits = int.from_bytes(key, "big") << 8 | hashlib.sha256(key).digest()[0]
    return [WORDLIST[(bits >> (11 * (WORDS_COUNT - 1 - i))) & 0x7FF] for i in range(WORDS_COUNT)]


def _word_index(word: str, position: int) -> int:
    if word in _INDEX:
        return _INDEX[word]
    i = _BY_PREFIX.get(word[:4])
    if len(word) >= 4 and i is not None and WORDLIST[i].startswith(word):
        return i
    raise ValidationError(f"Фраза восстановления: слово №{position} \"{word}\" не из словаря - опечатка?")


def words_to_key(text: str) -> str:
    """Восстанавливает закрытый ключ по фразе.

    Разбор ввода:
    1. Текст приводится к нижнему регистру и делится на части
       по пробельным символам, "," и ";"; пустые части
       отбрасываются.
    2. Отбрасываются части вида "число", "число." или "число)" -
       нумерация слов.
    3. Частей ОБЯЗАНО остаться ровно 24.
    4. Каждая часть - слово словаря целиком либо начало слова
       длиной от 4 букв (тогда первые 4 буквы определяют слово
       однозначно, а часть обязана быть началом этого слова).
    5. Из номеров слов собираются 264 бита; первые 256 - ключ,
       последние 8 обязаны совпасть с первыми 8 битами
       SHA-256(32 байта ключа).
    Диапазон ключа 1 <= k < n проверяет KeyPair.from_secret.

    Аргументы:
        text: фраза из 24 слов.

    Возвращает:
        str: закрытый ключ, 64 hex.

    Исключения:
        ValidationError: не 24 слова, слово не из словаря
            или контрольная сумма не сходится.
    """
    tokens = [t for t in re.split(r"[\s,;]+", str(text).strip().lower()) if t and not _NUMBERING.match(t)]
    if len(tokens) != WORDS_COUNT:
        raise ValidationError(f"Фраза восстановления: нужно {WORDS_COUNT} слова, а введено {len(tokens)}")
    bits = 0
    for position, word in enumerate(tokens, start=1):
        bits = bits << 11 | _word_index(word, position)
    key = (bits >> 8).to_bytes(32, "big")
    if hashlib.sha256(key).digest()[0] != bits & 0xFF:
        raise ValidationError("Фраза восстановления: контрольная сумма не сходится - проверьте слова и их порядок")
    return key.hex()
