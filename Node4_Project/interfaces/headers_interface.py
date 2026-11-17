"""Правила для заголовков блоков (консенсус) - общие для полного
узла и лёгкого кошелька.

Лёгкий кошелёк не хранит транзакции, но заголовки проверяет сам
и по тем же правилам, что и полный узел. Поэтому подсунуть ему
поддельную цепь можно, только потратив на неё больше работы, чем
вся честная сеть.

Lookup - функция, которая по хэшу возвращает уже известный
заголовок. Все предки проверяемого блока берутся по его собственной
цепочке prev_hash (а не из основной цепи узла): правила одинаково
применяются к блокам любой ветки.

Общий код: правила проверки заголовка и locator. Интерфейс: цепь
заголовков лёгкого кошелька.
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable

from .block_header_interface import BlockHeaderInterface
from .params import Params
from .serialization import ValidationError, expect

Lookup = Callable[[str], BlockHeaderInterface]


class FutureBlockError(ValidationError):
    """Время блока опережает часы узла больше чем на
    params.max_future (п. 5 check_header).

    Отказ ВРЕМЕННЫЙ: правило зависит от часов проверяющего узла,
    поэтому такой блок НЕЛЬЗЯ считать невалидным - его не заносят
    в invalid, не помечают невалидными его потомков и не запоминают.
    Когда часы узла догонят время блока, тот же блок будет принят
    (узел получит его снова при рассылке или синхронизации).
    Иначе узел с отстающими часами навсегда ушёл бы на свою ветку.
    """


def median_time_past(params: Params, lookup: Lookup, block_hash: str) -> int:
    """Вычисляет медиану времени последних блоков - нижнюю границу
    для времени следующего блока. Так майнер не может сильно
    "отмотать" время назад, а сдвинуть медиану в одиночку не может
    никто.

    Берутся timestamp блока block_hash и его предков, всего
    m = params.median_span блоков (меньше, если цепочка до генезиса
    короче). Значения сортируются по возрастанию; медиана -
    элемент с номером floor(k / 2) (считая с 0), где k - число взятых
    значений. При чётном k это верхний из двух средних.

    Аргументы:
        params: параметры сети.
        lookup: поиск заголовка по хэшу.
        block_hash: хэш последнего блока выборки (родителя
            проверяемого блока).

    Возвращает:
        int: медианное время, Unix timestamp.
    """
    times, h = [], lookup(block_hash)
    for _ in range(params.median_span):
        times.append(h.timestamp)
        if h.index == 0:
            break
        h = lookup(h.prev_hash)
    return sorted(times)[len(times) // 2]


def next_target(params: Params, lookup: Lookup, parent_hash: str) -> int:
    """Вычисляет обязательный target блока, у которого родитель -
    parent_hash. Сложность подстраивается так, чтобы блоки
    появлялись в среднем раз в block_time секунд, сколько бы
    майнеров ни было в сети.

    Обозначения: R = retarget_interval, T = block_time,
    F = max_retarget_factor, N = номер нового блока
    (номер родителя + 1).

    1. Если N не делится на R или N <= R - target родителя
       (без изменений).
    2. Иначе: first - предок нового блока с номером N - R - 1
       (по цепочке prev_hash);
       expected = R * T;
       actual = timestamp родителя - timestamp first;
       actual ограничивается отрезком
           [floor(expected / F), expected * F];
       target = floor(int(target родителя) * actual / expected);
       target ограничивается отрезком [1, params.max_target].

    Первый пересчёт - у блока номер 2R (при R = 10 - у блока 20,
    по времени блоков 9...19).

    Аргументы:
        params: параметры сети.
        lookup: поиск заголовка по хэшу.
        parent_hash: хэш родителя нового блока.

    Возвращает:
        int: target нового блока (число).
    """
    parent = lookup(parent_hash)
    n = parent.index + 1
    if n % params.retarget_interval or n - params.retarget_interval - 1 < 0:
        return parent.target_int
    first = parent
    while first.index > n - params.retarget_interval - 1:
        first = lookup(first.prev_hash)
    expected = params.retarget_interval * params.block_time
    actual = parent.timestamp - first.timestamp
    actual = max(expected // params.max_retarget_factor, min(actual, expected * params.max_retarget_factor))
    return max(1, min(parent.target_int * actual // expected, params.max_target))


def check_header(params: Params, lookup: Lookup,
                 header: BlockHeaderInterface, now: int | None = None) -> None:
    """Проверяет заголовок в контексте цепи; родитель
    (header.prev_hash) уже известен и проверен.

    Проверяется:
    1. index = index родителя + 1.
    2. int(target) = next_target(родитель).
    3. Proof of Work: int(хэш заголовка) <= int(target).
    4. timestamp > median_time_past(родитель).
    5. timestamp <= now + params.max_future (временное правило,
       см. FutureBlockError).
    Проверки идут в этом порядке, поэтому FutureBlockError
    бросается только для заголовка, прошедшего п. 1-4.

    Аргументы:
        params: параметры сети.
        lookup: поиск заголовка по хэшу.
        header: проверяемый заголовок.
        now: текущее время узла, Unix timestamp; по умолчанию -
            системные часы.

    Исключения:
        FutureBlockError: нарушен только п. 5 (временный отказ).
        ValidationError: нарушен один из п. 1-4.
    """
    parent = lookup(header.prev_hash)
    now = int(time.time()) if now is None else now
    expect(header.index == parent.index + 1, "Номер блока должен быть на 1 больше, чем у предыдущего")
    expect(header.target_int == next_target(params, lookup, header.prev_hash), "Неверная сложность (target)")
    if not header.check_pow():
        raise ValidationError("Нет Proof-of-Work: хэш больше target")
    expect(header.timestamp > median_time_past(params, lookup, header.prev_hash),
           "Время блока должно быть больше медианы 11 предыдущих")
    if header.timestamp > now + params.max_future:
        raise FutureBlockError("Время блока слишком далеко в будущем (сверьте часы компьютера)")


def build_locator(main_chain_hash_at: Callable[[int], str], height: int) -> list[str]:
    """Строит locator - список хэшей своей основной цепи,
    по которому сосед найдёт последний общий блок.

    Алгоритм: i = height, шаг = 1, список пуст. Пока i > 0:
    добавить хэш блока номер i; если в списке уже 10 или больше
    хэшей - удвоить шаг; i = i - шаг. В конце добавить хэш генезиса.

    Пример (контрольный): height = 30 -> номера
    30, 29, ..., 21, 19, 15, 7, 0.

    Аргументы:
        main_chain_hash_at: хэш блока основной цепи по номеру.
        height: высота своей цепи.

    Возвращает:
        list[str]: хэши от вершины к генезису.
    """
    hashes, i, step = [], height, 1
    while i > 0:
        hashes.append(main_chain_hash_at(i))
        if len(hashes) >= 10:
            step *= 2
        i -= step
    hashes.append(main_chain_hash_at(0))
    return hashes


class HeaderChainInterface(ABC):
    """Цепь заголовков лёгкого кошелька: дерево всех полученных
    валидных заголовков и самая тяжёлая ветка.

    Атрибуты:
        params: Параметры сети.
        headers: Все известные заголовки: хэш -> заголовок.
        chainwork: Работа цепи до заголовка включительно:
            хэш -> работа.
        main: Хэши основной цепи по номерам: main[i] - хэш блока
            номер i.
    """
    params: Params
    headers: dict[str, BlockHeaderInterface]
    chainwork: dict[str, int]
    main: list[str]

    @abstractmethod
    def __init__(self, params: Params, genesis: BlockHeaderInterface):
        """Создаёт цепь из одного заголовка генезиса.

        Аргументы:
            params: параметры сети.
            genesis: заголовок генезиса
                (blockchain_interface.make_genesis(params).header).
        """
        pass

    @property
    @abstractmethod
    def tip(self) -> BlockHeaderInterface:
        """Вершина основной цепи.

        Возвращает:
            BlockHeaderInterface: заголовок с хэшем main[-1].
        """
        pass

    @abstractmethod
    def add(self, header: BlockHeaderInterface, now: int | None = None) -> bool:
        """Проверяет и добавляет заголовок.

        1. Заголовок с таким хэшем уже есть -> False.
        2. Родитель ОБЯЗАН быть известен; заголовок проходит
           check_header.
        3. chainwork[хэш] = chainwork[родитель] + работа заголовка.
        4. Если эта работа строго больше работы вершины -
           основная цепь переключается: main обрезается до общего
           с новой веткой блока, и к нему дописываются хэши новой
           ветки по возрастанию номеров.

        Аргументы:
            header: новый заголовок.
            now: текущее время; по умолчанию - системные часы.

        Возвращает:
            bool: True - заголовок новый; False - уже был.

        Исключения:
            FutureBlockError: заголовок из будущего; он
                не сохраняется и будет принят при следующей
                синхронизации, когда часы догонят его время.
            ValidationError: родитель неизвестен или заголовок
                не прошёл проверку.
        """
        pass

    @abstractmethod
    def depth(self, block_hash: str) -> int:
        """Вычисляет глубину блока в основной цепи заголовков.

        Аргументы:
            block_hash: хэш блока.

        Возвращает:
            int: число блоков основной цепи - номер блока, если
            блок в основной цепи (1 - вершина); иначе 0.
        """
        pass

    @abstractmethod
    def locator(self) -> list[str]:
        """Строит locator основной цепи заголовков (build_locator).

        Возвращает:
            list[str]: хэши от вершины к генезису.
        """
        pass
