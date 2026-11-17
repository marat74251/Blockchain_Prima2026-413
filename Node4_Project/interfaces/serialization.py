"""Сериализация, хэши, проверки формата, суммы (общий код).

Чтобы у всех узлов хэш одного и того же объекта совпадал, объект
переводится в байты всегда одинаково - каноническим JSON.
"""
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation

from .params import COIN


class ValidationError(Exception):
    """Данные нарушают правила сети или записаны неверно.

    Бросается при любой ошибке проверки: формата, подписи,
    правил консенсуса, ввода пользователя. Текст исключения -
    понятное человеку объяснение на русском языке.
    """


# ====================================================================== канонический JSON и хэши

def canonical(obj) -> str:
    r"""Преобразует объект в канонический JSON.

    Правила записи:
    1. Объект: {, затем пары "ключ":значение через запятую,
       затем }. Пары упорядочены по ключам: строки сравниваются
       посимвольно по кодам Unicode (все ключи протокола -
       латиница в нижнем регистре и _, поэтому это обычный
       алфавитный порядок ASCII, _ идёт раньше букв).
    2. Массив: [, элементы через запятую, ]. Порядок элементов
       сохраняется.
    3. Целое число: десятичная запись без ведущих нулей, без +,
       без дробной части и экспоненты; - для отрицательных.
    4. true, false, null - как есть.
    5. Строка: кавычка, символы, кавычка. Символ записывается:
       - кавычка " как \" и обратная косая черта \ как \\;
       - U+0008 как \b, U+000C \f, U+000A \n, U+000D \r, U+0009 \t;
       - остальные символы U+0020...U+007E - как есть;
       - любой другой символ U+0000...U+FFFF (управляющие, U+007F,
         не-ASCII) - как \uXXXX, 4 hex в нижнем регистре;
       - символ выше U+FFFF - суррогатной парой UTF-16:
         \uXXXX\uXXXX (тоже в нижнем регистре).
    6. Ни одного пробела или перевода строки между элементами.

    Результат состоит только из ASCII-символов, поэтому его байты
    (ASCII) однозначны: один символ = один байт.

    Пример:
        {"b": 1, "a": "Ж😀", "c": [true, null]}
        -> {"a":"Ж😀","b":1,"c":[true,null]}

    Аргументы:
        obj: объект JSON (словарь, список, строка, целое число,
            логическое значение, None).

    Возвращает:
        str: канонический JSON.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False)


def sha256_hex(data: str | bytes) -> str:
    """Вычисляет SHA-256. Строка переводится в байты UTF-8 (для
    канонического JSON и hex-строк это то же, что ASCII).

    Аргументы:
        data: строка или байты.

    Возвращает:
        str: 64 hex.
    """
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def hash_object(obj) -> str:
    """Вычисляет хэш объекта: SHA-256(ASCII(canonical(obj))).

    Так считаются txid, хэш заголовка блока и sighash.

    Пример (контрольный):
        hash_object({}) =
        44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a

    Аргументы:
        obj: объект JSON.

    Возвращает:
        str: 64 hex.
    """
    return sha256_hex(canonical(obj))


# ====================================================================== проверки формата

def is_hex(value, length: int | None = None) -> bool:
    """Проверяет, что значение - hex (см. __init__, "Обозначения").

    Аргументы:
        value: проверяемое значение.
        length: требуемая длина в символах или None.

    Возвращает:
        bool: True, если value - непустая строка чётной длины
        только из символов 0-9, a-f (нижний регистр) и, если
        задано, длины length.
    """
    return (isinstance(value, str)
            and (length is None or len(value) == length)
            and len(value) > 0
            and len(value) % 2 == 0
            and re.fullmatch(r"[0-9a-f]+", value) is not None)


def is_int(value) -> bool:
    """Проверяет, что значение - целое число JSON.

    Возвращает:
        bool: True только для int; bool (true/false) - подкласс int
        в Python, поэтому отсекается явно.
    """
    return type(value) is int


def expect(condition: bool, message: str) -> None:
    """Бросает ValidationError(message), если condition ложно."""
    if not condition:
        raise ValidationError(message)


def require_keys(d, keys: set[str], what: str) -> None:
    """Проверяет, что d - объект с ключами ровно keys.

    Аргументы:
        d: проверяемое значение.
        keys: обязательный набор ключей.
        what: что проверяется (для текста ошибки).

    Исключения:
        ValidationError: d не объект или набор ключей другой.
    """
    expect(isinstance(d, dict), f"{what}: ожидается объект")
    expect(set(d) == keys, f"{what}: поля должны быть ровно {sorted(keys)}")


# ====================================================================== разбор JSON из сети

def _no_duplicate_keys(pairs):
    keys = [k for k, _ in pairs]
    expect(len(keys) == len(set(keys)), "JSON: ключ повторяется в одном объекте")
    return dict(pairs)


def _no_float(text):
    raise ValidationError("JSON: в протоколе только целые числа")


def _no_constant(text):
    raise ValidationError(f"JSON: {text} недопустимо")


def loads_strict(text: str | bytes):
    """Разбирает JSON по строгим правилам (как parse_json), но
    результат может быть любым значением JSON, не только объектом.

    Исключения:
        ValidationError: не UTF-8, не JSON или нарушено правило.
    """
    try:
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        return json.loads(text, object_pairs_hook=_no_duplicate_keys, parse_float=_no_float,
                          parse_constant=_no_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValidationError("Это не JSON в UTF-8") from e


def parse_json(text: str | bytes) -> dict:
    """Разбирает JSON, полученный по сети (тело запроса или ответа).

    Байты декодируются как UTF-8. Строгие правила:
    1. Повторяющийся ключ в любом объекте (на любом уровне
       вложенности) -> ValidationError.
    2. Число с дробной частью или экспонентой (42.0, 4.2e1)
       -> ValidationError; в протоколе дробных чисел нет.
    3. NaN, Infinity, -Infinity -> ValidationError.
    4. Результат обязан быть JSON-объектом (dict).

    Пример:
        '{"a": 1, "a": 2}'  -> ValidationError
        '{"a": 1.0}'        -> ValidationError
        '{"a": 1, "b": {"a": 2}}' -> {"a": 1, "b": {"a": 2}}
        (одинаковые ключи в РАЗНЫХ объектах допустимы)

    Аргументы:
        text: JSON-текст или его байты в UTF-8.

    Возвращает:
        dict: разобранный объект.

    Исключения:
        ValidationError: не UTF-8, не JSON, не объект или
            нарушено одно из правил выше.
    """
    obj = loads_strict(text)
    expect(isinstance(obj, dict), "Ожидается JSON-объект")
    return obj


# ====================================================================== суммы для человека

def parse_amount(text: str) -> int:
    """Переводит сумму в монетах, введённую человеком, в единицы.

    Пробелы по краям и между цифрами удаляются; разделитель
    дробной части - "," или ".". Сумма = число * 10^8 и ОБЯЗАНА
    получиться целой (не больше 8 знаков после запятой).
    Пример: "1,5" -> 150000000; "1 000" -> 100000000000.

    Аргументы:
        text: сумма в монетах.

    Возвращает:
        int: сумма в единицах.

    Исключения:
        ValidationError: не число, бесконечность или больше
            8 знаков после запятой.
    """
    try:
        value = Decimal(str(text).strip().replace(",", ".").replace(" ", ""))
    except InvalidOperation:
        raise ValidationError("Сумма - число, например 1,5")
    expect(value.is_finite(), "Сумма - конечное число")
    units = value * COIN
    expect(units == units.to_integral_value(), "Не больше 8 знаков после запятой")
    return int(units)


def format_amount(units: int) -> str:
    """Записывает сумму в единицах как монеты для человека.

    Целая часть floor(|units| / 10^8); если остаток не 0 - ","
    и остаток, дополненный нулями слева до 8 цифр, без нулей
    в конце; "-" перед отрицательной суммой.
    Пример: 150000000 -> "1,5"; 5000000000 -> "50";
    1 -> "0,00000001"; -50000000 -> "-0,5".

    Аргументы:
        units: сумма в единицах.

    Возвращает:
        str: сумма в монетах.
    """
    sign = "-" if units < 0 else ""
    whole, frac = divmod(abs(units), COIN)
    return sign + f"{whole}" + (f",{frac:08d}".rstrip("0") if frac else "")
