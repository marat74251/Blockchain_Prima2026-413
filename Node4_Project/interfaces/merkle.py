"""Дерево Меркла (общий код, консенсус).

Узел дерева - hex-строка из 64 символов. Родитель двух узлов
L и R:  P(L, R) = SHA-256(ASCII(L ||| R)) - хэшируется ТЕКСТ
из 128 hex-символов, а не 64 байта. Хэш одинарный
(не SHA-256 от SHA-256).

Переставить или заменить транзакцию блока нельзя: изменится весь
путь от неё до корня, а корень записан в заголовке.
"""
from .serialization import sha256_hex


def _parent(left: str, right: str) -> str:
    return sha256_hex(left + right)


def merkle_root(txids: list[str]) -> str:
    """Вычисляет корень дерева Меркла.

    Алгоритм:
    1. Уровень = список txids в порядке транзакций блока.
    2. Пока на уровне больше одного элемента:
       - если элементов нечётное число, в конец дописывается
         копия последнего;
       - новый уровень = [P(у[0], у[1]), P(у[2], у[3]), ...].
    3. Корень - единственный оставшийся элемент.
    Для блока из одной транзакции корень равен её txid.

    Пример (контрольный), txids = ["a"*64, "b"*64, "c"*64]:
        P("a"*64, "b"*64) = fa0dafbf43f1f551e536353e9d1a942a8e86e41a0b58dfeaf264ef217f6b862a
        корень            = f372961e0178fea099eb05057b8b6a363a21f7ee2456e6e17a8f92990d01d1f9

    Аргументы:
        txids: идентификаторы транзакций в порядке блока.

    Возвращает:
        str: корень, 64 hex; для пустого списка - "0" * 64.
    """
    if not txids:
        return "0" * 64
    level = list(txids)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [_parent(level[i], level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def merkle_proof(txids: list[str], index: int) -> list[str]:
    """Создаёт доказательство Меркла - данные, по которым лёгкий
    кошелёк проверит, что транзакция входит в блок, не имея
    остальных транзакций.

    Доказательство - список "парных" хэшей снизу вверх. На каждом
    уровне дерева (с той же достройкой копией последнего элемента,
    что и в merkle_root) берётся элемент, который хэшируется в пару
    с элементом на пути от транзакции к корню: позиция index + 1,
    если index чётный, и index - 1, если нечётный. Затем
    index = floor(index / 2) и переход на уровень выше.

    Пример (контрольный), txids = ["a"*64, "b"*64, "c"*64], index = 2:
        ["c"*64, "fa0dafbf43f1f551e536353e9d1a942a8e86e41a0b58dfeaf264ef217f6b862a"]

    Аргументы:
        txids: идентификаторы транзакций блока.
        index: позиция транзакции в блоке (с 0).

    Возвращает:
        list[str]: парные хэши от нижнего уровня к верхнему;
        для блока из одной транзакции - пустой список.
    """
    proof, level = [], list(txids)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        proof.append(level[index ^ 1])
        level = [_parent(level[i], level[i + 1]) for i in range(0, len(level), 2)]
        index //= 2
    return proof


def verify_merkle_proof(txid: str, index: int, proof: list[str], root: str) -> bool:
    """Проверяет доказательство Меркла.

    Алгоритм: h = txid; для каждого хэша p из proof по порядку:
    если index чётный - h = P(h, p), иначе h = P(p, h);
    затем index = floor(index / 2).

    Аргументы:
        txid: идентификатор проверяемой транзакции.
        index: её позиция в блоке.
        proof: парные хэши.
        root: корень Меркла из проверенного заголовка.

    Возвращает:
        bool: True, если в конце index = 0 и h = root.
    """
    h = txid
    for pair in proof:
        h = _parent(h, pair) if index % 2 == 0 else _parent(pair, h)
        index //= 2
    return index == 0 and h == root
