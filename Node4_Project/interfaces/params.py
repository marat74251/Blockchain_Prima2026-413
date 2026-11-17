"""Параметры сети (общий код, консенсус).

У всех узлов одной сети параметры ОБЯЗАНЫ совпадать, иначе узлы
не примут блоки друг друга. Локальные настройки (минимальная
комиссия для очереди, комиссия кошелька по умолчанию, порог
подтверждений для показа статуса) сюда не входят: их выбирает
каждая реализация сама.
"""
from dataclasses import dataclass

COIN: int = 100_000_000
"""Одна монета = 10^8 единиц. В протоколе все суммы - целые числа
единиц; дробных чисел в протоколе нет."""

VERSION: int = 1
"""Версия формата блоков и транзакций (поле version заголовка
и транзакции). Блок или транзакция другой версии невалидны.
Новая версия вводится с заранее объявленного номера блока,
к которому обновляются все узлы."""


@dataclass(frozen=True)
class Params:
    """Параметры сети KnowledgeCoin. Объект неизменяемый.

    Атрибуты:
        name: Имя сети; узлы сравнивают его при знакомстве.
        block_time: Желаемое время между блоками, секунд
            (входит в пересчёт сложности).
        coinbase_maturity: Выход coinbase блока h можно тратить
            в блоке номер H только при H - h >= coinbase_maturity.
        initial_target: target генезиса и самая лёгкая допустимая
            сложность (чем меньше target, тем сложнее).
        max_future: Время блока не может опережать часы
            проверяющего узла больше чем на столько секунд
            (зависит от часов узла, поэтому отказ по этому правилу
            временный - см. headers_interface.FutureBlockError).
        retarget_interval: Пересчёт сложности раз в столько
            блоков.
        max_retarget_factor: За один пересчёт сложность меняется
            не больше чем во столько раз.
        median_span: Время блока должно быть больше медианы
            времени стольких последних блоков перед ним.
        initial_reward: Награда за блок номер 0 по формуле
            block_reward, в единицах.
        reward_step: На сколько единиц награда уменьшается
            с каждым следующим номером блока.
        tail_reward: Хвостовая эмиссия: ниже этой суммы награда
            не опускается никогда.
        max_block_bytes: Максимальный размер блока в байтах -
            длина канонического JSON блока целиком, включая
            заголовок и coinbase (block_interface.BlockInterface.size).
        genesis_timestamp: Время генезиса, Unix timestamp
            (27.10.2026 00:00 UTC).
        genesis_message: Текст coinbase генезиса.
    """
    name: str
    block_time: int
    coinbase_maturity: int
    initial_target: int
    max_future: int
    retarget_interval: int = 10
    max_retarget_factor: int = 4
    median_span: int = 11
    initial_reward: int = 10 * COIN
    reward_step: int = COIN // 10
    tail_reward: int = COIN // 2
    max_block_bytes: int = 1_000_000
    genesis_timestamp: int = 1793059200
    genesis_message: str = "KnowledgeCoin beginning"

    @property
    def max_target(self) -> int:
        """Самая лёгкая допустимая сложность: сеть не опускается
        ниже стартовой.

        Возвращает:
            int: равно initial_target.
        """
        return self.initial_target

    def block_reward(self, height: int) -> int:
        """Награда майнеру за блок номер height без учёта комиссий.
        Халвинга нет - хвостовая эмиссия: награда линейно убывает,
        пока не дойдёт до tail_reward, и дальше остаётся такой
        навсегда.
            block_reward(h) = max(initial_reward - reward_step * h,
                                  tail_reward)
        При значениях по умолчанию - max(10 - 0,1 * h; 0,5) монеты.
        Считается только в целых единицах.

        Пример (контрольный):
            h = 1    -> 990000000  (9,9 монеты)
            h = 50   -> 500000000  (5 монет)
            h = 94   -> 60000000   (0,6 монеты)
            h = 95   -> 50000000   (0,5 монеты - начало хвоста)
            h = 1000 -> 50000000

        Аргументы:
            height: номер блока (у генезиса выходов нет, поэтому
                для него награда не используется).

        Возвращает:
            int: награда в единицах.

        Исключения:
            ValueError: height - не целое число или меньше 0.
        """
        if type(height) is not int or height < 0:
            raise ValueError("Высота блока должна быть неотрицательным целым числом")
        return max(self.tail_reward, self.initial_reward - self.reward_step * height)


# Один ПК на Python перебирает около 1 млн хэшей в секунду:
# 2^256 / 2^232 = 2^24, примерно 16 млн попыток - около 15 с.
DEMO = Params(name="knowledgecoin-demo", block_time=15, coinbase_maturity=3,
              initial_target=1 << 232, max_future=2 * 60)
"""Сеть "demo" (по умолчанию): блок примерно раз в 15 с на одном ПК.

Генезис (контрольный пример):
    хэш = 76984dea9384549d41978b7370127b0d29ae88c8d9d6f7b5075a798dc79f6de7,
    target = "0000010000000000000000000000000000000000000000000000000000000000",
    работа = 16777215."""

DEMO2 = Params(name="knowledgecoin-demo2", block_time=120, coinbase_maturity=5,
               initial_target=1 << 229, max_future=10 * 60)
"""Сеть "demo2": блок примерно раз в 2 мин на одном ПК.

Генезис (контрольный пример):
    хэш = 2bf45036a99597d893618d5110abfb20fb337eeff4f72e0e7de3b3276f6b48cc,
    target = "0000002000000000000000000000000000000000000000000000000000000000",
    работа = 134217727."""

PRESETS: dict[str, Params] = {"demo": DEMO, "demo2": DEMO2}
"""Сети по имени пресета (параметр запуска --network)."""
