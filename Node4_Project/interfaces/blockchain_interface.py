"""Цепочка блоков полного узла: правила консенсуса.

Каждый полный узел держит свою копию цепочки и сам проверяет каждый
блок и каждую транзакцию. Главного узла нет: если двое майнеров нашли
блоки одновременно, у узлов временно разные вершины (развилка).
Побеждает ветка, в которую вложено больше работы; блоки проигравшей
ветки откатываются, а их транзакции возвращаются в очередь.

==================================================== Правила консенсуса

Блок B с номером h > 0 валиден, если:
1. Формат верен (BlockInterface.from_dict), родитель известен
   и валиден.
2. Заголовок проходит headers_interface.check_header.
3. Блок проходит BlockInterface.check_structure(), и его размер
   BlockInterface.size() <= params.max_block_bytes. То есть:
   а) первая транзакция - coinbase, остальные - не coinbase;
   б) vout входа coinbase равен номеру блока h;
   в) нет двух транзакций с одинаковым txid;
   г) корень Меркла по txid транзакций (merkle.merkle_root)
      равен header.merkle_root;
   д) int(хэш заголовка) <= int(target);
   е) длина канонического JSON всего блока <= max_block_bytes.
4. Каждая транзакция, кроме coinbase, проходит проверку входов
   (_check_inputs) относительно множества UTXO, каким оно было
   ПОСЛЕ родителя B на ветке B. Значит:
   - тратить можно только выходы транзакций из предыдущих блоков
     этой ветки; выходы транзакций того же блока B тратить НЕЛЬЗЯ;
   - один выход не может тратиться двумя входами блока.
5. Сумма выходов coinbase <= params.block_reward(h) (хвостовая
   эмиссия: max(10 - 0,1 * h; 0,5) монеты) + сумма комиссий всех
   остальных транзакций блока. Недобранная майнером сумма
   пропадает навсегда.
Генезис не проверяется: он задаётся make_genesis.

Применение валидного блока к множеству UTXO: из него удаляются
выходы, потраченные входами транзакций блока (кроме coinbase),
и добавляются все выходы всех транзакций блока, включая coinbase,
с пометкой номера блока и признака coinbase.

Выбор цепи: основная цепь - валидная цепь с наибольшей работой
(сумма floor(2^256 / (int(target) + 1)) по всем блокам, включая
генезис). Узел переключается на другую ветку, только если её работа
строго больше. Блок с невалидным предком невалиден.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from .block_interface import BlockInterface
from .params import Params
from .storage_interface import BlockStoreInterface
from .transaction_interface import TransactionInterface, TxOutputInterface

MAX_ORPHANS: int = 50
"""Сколько сирот узел держит в памяти (локально). При переполнении
удаляется самый давний."""

MAX_MEMPOOL: int = 1000
"""Максимальное число транзакций в очереди (локально)."""


class CoinInterface(ABC):
    """Непотраченный выход (UTXO) и место его появления.
    Объект неизменяемый.

    Атрибуты:
        output: Выход целиком (у будущих типов выходов в нём будут
            и другие поля, нужные проверке траты).
        height: Номер блока, где выход появился.
        coinbase: True, если выход создан coinbase (награда
            майнера) - его можно тратить только после созревания.
    """
    output: TxOutputInterface
    height: int
    coinbase: bool

    @property
    def address(self) -> str:
        """Адрес владельца выхода.

        Возвращает:
            str: output.address.
        """
        return self.output.address

    @property
    def amount(self) -> int:
        """Сумма выхода.

        Возвращает:
            int: output.amount.
        """
        return self.output.amount


def make_genesis(params: Params) -> BlockInterface:
    """Создаёт генезис-блок. Он одинаков у всех узлов сети
    и не проверяется. Премайна нет.

    Coinbase: version = params.VERSION, один вход
    {"txid": "0" * 64, "vout": 0, "signature": ""}, выходов нет,
    data = params.genesis_message.
    Заголовок: version = params.VERSION, index 0,
    prev_hash = "0" * 64, merkle_root = txid этой coinbase,
    timestamp = params.genesis_timestamp,
    target = initial_target в виде 64 hex, nonce = 0.
    Proof of Work у генезиса не выполняется и не проверяется.

    Пример (контрольный):
        coinbase в каноническом JSON:
        {"data":"KnowledgeCoin beginning","inputs":[{"signature":"",
        "txid":"0000...0000","vout":0}],"outputs":[],"version":1}
        txid coinbase = fc489ad2449d4f0b2b660b1f2429461971d9a60674f8296c1e973d04daa3bf11
    Хэши генезиса сетей - в params.DEMO и params.DEMO2.

    Аргументы:
        params: параметры сети.

    Возвращает:
        BlockInterface: генезис-блок.
    """
    pass


class BlockchainInterface(ABC):
    """Интерфейс цепочки блоков полного узла.

    Атрибуты:
        params: Параметры сети.
        chain: Основная цепь: chain[i] - блок номер i.
        mempool: Очередь: проверенные транзакции, ждущие
            включения в блок, в порядке поступления.
        blocks: Все известные валидные блоки, включая боковые
            ветки: хэш -> блок.
        chainwork: Работа цепи до блока включительно:
            хэш -> работа.
        orphans: Сироты: хэш -> блок.
        adopted_orphans: Сироты, принятые после прихода
            родителя; их нужно разослать соседям.
        invalid: Хэши блоков, признанных невалидными.
        utxo: Множество UTXO основной цепи:
            (txid, vout) -> Coin.
        undo: Для каждого блока основной цепи - потраченные им
            выходы, чтобы вернуть их при откате:
            хэш блока -> [((txid, vout), Coin)].
        tx_index: Транзакции основной цепи:
            txid -> (хэш блока, позиция в блоке).
        address_txs: Транзакции основной цепи, где адрес получает
            или тратит: адрес -> [txid] по порядку.
        store: Хранилище на диске или None.
    """
    params: Params
    chain: list[BlockInterface]
    mempool: list[TransactionInterface]
    blocks: dict[str, BlockInterface]
    chainwork: dict[str, int]
    orphans: dict[str, BlockInterface]
    adopted_orphans: list[BlockInterface]
    invalid: set[str]
    utxo: dict[tuple[str, int], CoinInterface]
    undo: dict[str, list[tuple[tuple[str, int], CoinInterface]]]
    tx_index: dict[str, tuple[str, int]]
    address_txs: dict[str, list[str]]
    store: BlockStoreInterface | None

    @abstractmethod
    def __init__(self, params: Params, data_dir=None):
        """Создаёт цепь из генезиса (make_genesis); его выходы
        (их нет) применяются к UTXO.

        Если задана папка данных: генезис в ней ОБЯЗАН совпасть
        с генезисом сети params; остальные блоки читаются
        по возрастанию номера и заново проходят add_block, как
        будто пришли из сети (файлам узел не доверяет); блоки,
        не прошедшие проверку, удаляются с диска (кроме
        отвергнутых временно - headers_interface.FutureBlockError).
        Затем сохранённая очередь заново проходит add_transaction.

        Аргументы:
            params: параметры сети.
            data_dir: папка данных или None (только в памяти).

        Исключения:
            ValidationError: в папке генезис другой сети.
        """
        pass

    @property
    @abstractmethod
    def tip(self) -> BlockInterface:
        """Вершина основной цепи.

        Возвращает:
            BlockInterface: последний блок chain.
        """
        pass

    @property
    @abstractmethod
    def height(self) -> int:
        """Высота основной цепи.

        Возвращает:
            int: номер вершины.
        """
        pass

    @abstractmethod
    def in_main_chain(self, block_hash: str) -> bool:
        """Проверяет, лежит ли блок в основной цепи.

        Аргументы:
            block_hash: хэш блока.

        Возвращает:
            bool: True, если блок известен и chain[его номер]
            имеет этот хэш.
        """
        pass

    @abstractmethod
    def depth(self, block_hash: str) -> int:
        """Вычисляет глубину блока.

        Аргументы:
            block_hash: хэш известного блока.

        Возвращает:
            int: высота - номер блока + 1 для блока основной
            цепи (1 - вершина); 0 - блок не в основной цепи.
        """
        pass

    @abstractmethod
    def coins_of(self, address: str) -> list[tuple[str, int, CoinInterface]]:
        """Находит все UTXO основной цепи, принадлежащие адресу.

        Аргументы:
            address: адрес владельца.

        Возвращает:
            list[tuple[str, int, CoinInterface]]:
            [(txid, vout, выход)].
        """
        pass

    @abstractmethod
    def balance(self, address: str) -> dict:
        """Вычисляет баланс адреса.

        total - сумма всех UTXO адреса; spendable - сумма тех,
        что можно потратить в следующем блоке (не coinbase или
        созревшие: высота + 1 - номер блока выхода >=
        coinbase_maturity); incoming - сумма выходов на этот
        адрес в транзакциях очереди.

        Структура словаря:
        {"total": 0, "spendable": 0, "incoming": 0}

        Аргументы:
            address: адрес владельца.

        Возвращает:
            dict: суммы в единицах.
        """
        pass

    @abstractmethod
    def find_transaction(self, txid: str) -> tuple[BlockInterface, int] | None:
        """Ищет транзакцию в основной цепи.

        Аргументы:
            txid: идентификатор транзакции.

        Возвращает:
            tuple[BlockInterface, int] | None: (блок, позиция
            в блоке) или None.
        """
        pass

    @abstractmethod
    def transaction_status(self, txid: str) -> dict | None:
        """Определяет состояние транзакции.

        Для транзакции в основной цепи:
        {"status": "confirmed", "transaction": {...},
        "block_hash": "<64 hex>", "block_index": 5,
        "confirmations": глубина}

        Для транзакции в очереди:
        {"status": "mempool", "transaction": {...}, "fee": комиссия}

        "transaction" - TransactionInterface.info().

        Аргументы:
            txid: идентификатор транзакции.

        Возвращает:
            dict | None: состояние или None, если транзакция
            неизвестна.
        """
        pass

    @abstractmethod
    def fee_of(self, tx: TransactionInterface) -> int:
        """Вычисляет комиссию транзакции: сумма тратимых выходов
        минус total_out. Тратимый выход ищется среди UTXO, а если
        он уже потрачен - в транзакциях основной цепи.

        Аргументы:
            tx: транзакция.

        Возвращает:
            int: комиссия в единицах; 0, если хотя бы один
            тратимый выход неизвестен.
        """
        pass

    @abstractmethod
    def add_block(self, block: BlockInterface, now: int | None = None) -> str:
        """Принимает блок от своего майнера или соседа.

        Алгоритм:
        1. Хэш уже в blocks или в orphans -> "known". Хэш в invalid
           или родитель в invalid -> ValidationError (во втором
           случае хэш блока тоже заносится в invalid).
        2. check_structure() и size() <= params.max_block_bytes
           (правило 3); при ошибке хэш заносится в invalid,
           ValidationError.
        3. Родитель неизвестен: дополнительно проверяется, что
           int(target) <= params.max_target и выполнен Proof
           of Work по заявленному target (защита от мусора); блок
           откладывается в orphans (при переполнении MAX_ORPHANS
           удаляется самый давний) -> "orphan".
        4. headers_interface.check_header; при ошибке хэш
           заносится в invalid и бросается ValidationError.
           Исключение - FutureBlockError (время блока
           опережает часы узла): отказ временный, блок
           НЕ заносится в invalid, никуда не записывается,
           FutureBlockError пробрасывается дальше.
           Блок записывается в blocks, chainwork и на диск.
        5. Родитель - вершина: проверяются правила 4-5 консенсуса,
           блок применяется к UTXO (потраченные выходы
           запоминаются в undo), обновляются tx_index
           и address_txs; блок становится вершиной. Если правила
           нарушены - блок и все известные его потомки забываются
           (invalid, удаление из blocks и с диска), ValidationError.
        6. Иначе, если работа цепи блока строго больше работы
           вершины, - реорганизация:
           а) найти общего предка (последний блок новой ветки,
              лежащий в основной цепи);
           б) откатывать вершину до общего предка: удалить из UTXO
              выходы транзакций блока, вернуть выходы из undo,
              убрать транзакции блока из tx_index и address_txs;
           в) применить блоки новой ветки по возрастанию номеров,
              как в п. 5;
           г) если блок новой ветки нарушает правила - он и все
              блоки ветки после него (и их потомки) забываются,
              ветка откатывается до общего предка, старые блоки
              применяются заново, ValidationError.
        7. После п. 5 или 6 очередь проверяется заново
           (add_transaction для каждой транзакции): сначала
           транзакции откатанных блоков (кроме coinbase), затем
           прежняя очередь. Непрошедшие выбрасываются.
        8. Сироты, родитель которых - этот блок, проходят
           add_block рекурсивно; принятые ("accepted" или "side")
           добавляются в adopted_orphans.

        Аргументы:
            block: новый блок.
            now: текущее время; по умолчанию - системные часы.

        Возвращает:
            str: "accepted" - блок в основной цепи;
            "side" - блок валиден, но его ветка не тяжелее;
            "orphan" - отложен; "known" - уже был.

        Исключения:
            FutureBlockError: время блока опережает часы
                узла; блок не принят, но и не признан невалидным.
            ValidationError: блок нарушает правила сети.
        """
        pass

    @abstractmethod
    def _check_inputs(self, tx: TransactionInterface, height: int, spent: set) -> int:
        """Проверяет входы транзакции (консенсус). Общая проверка
        для транзакции в блоке и в очереди.

        Для каждого входа номер i по порядку:
        1. Пара (txid, vout) не входит в spent (двойная трата).
        2. Пара есть в utxo - выход существует и не потрачен
           в основной цепи.
        3. Если выход создан coinbase:
           height - номер его блока >= coinbase_maturity.
        4. spending_interface.check_spend для контекста
           (tx, i, выход, height, tx.sighash()).
        5. Пара добавляется в spent.
        Затем: сумма тратимых выходов >= total_out.

        Аргументы:
            tx: проверяемая транзакция (не coinbase).
            height: номер блока, в который она попадёт.
            spent: уже потраченные выходы (txid, vout);
                пополняется входами tx.

        Возвращает:
            int: комиссия транзакции.

        Исключения:
            ValidationError: какое-либо условие нарушено.
        """
        pass

    @abstractmethod
    def add_transaction(self, tx: TransactionInterface) -> str:
        """Проверяет транзакцию и добавляет её в конец очереди.

        1. txid уже в очереди или в основной цепи -> "known".
        2. Транзакция не coinbase.
        3. В очереди меньше MAX_MEMPOOL транзакций (локально).
        4. _check_inputs для блока номер высота + 1; spent -
           выходы, которые уже тратят транзакции очереди (первая
           пришедшая трата выхода побеждает, замены нет).
        5. Комиссия не меньше минимальной комиссии, которую
           принимает узел (локально: значение выбирает
           реализация).
        Очередь сохраняется на диск.

        Аргументы:
            tx: транзакция.

        Возвращает:
            str: "accepted" - добавлена; "known" - уже известна.

        Исключения:
            ValidationError: транзакция отвергнута.
        """
        pass

    @abstractmethod
    def select_transactions(self) -> list[TransactionInterface]:
        """Выбирает транзакции очереди для нового блока
        (локально: выбор принадлежит майнеру).

        Транзакции перебираются по убыванию комиссии за байт
        (fee_of(tx) / tx.size()); транзакция берётся, если блок
        с ней не превысит max_block_bytes. Каждая транзакция
        добавляет к блоку size() + 1 байт (запятая в списке).
        Под заголовок и coinbase резервируется место по самым
        длинным возможным значениям: timestamp 2^40 - 1,
        nonce 2^64 - 1, сумма MAX_AMOUNT, data из 100 символов
        по 12 байт (символ выше U+FFFF в каноническом JSON -
        \\uXXXX\\uXXXX). Так блок не превысит лимит ни при каком
        nonce и тексте майнера.

        Возвращает:
            list[TransactionInterface]: выбранные транзакции
            в порядке убывания комиссии за байт.
        """
        pass

    @abstractmethod
    def build_template(self, miner_address: str, data: str = "",
                       now: int | None = None) -> BlockInterface:
        """Собирает шаблон нового блока (ещё без Proof of Work).

        Транзакции: coinbase, затем select_transactions().
        Coinbase: vout = высота + 1, один выход на miner_address
        суммой params.block_reward(высота + 1) + комиссии
        выбранных транзакций.
        Заголовок: index = высота + 1, prev_hash = хэш вершины,
        merkle_root по txid транзакций, timestamp = max(now,
        median_time_past вершины + 1), target = next_target
        вершины, nonce = 0.

        Аргументы:
            miner_address: адрес для награды.
            data: текст в coinbase (transaction_interface.check_data).
            now: текущее время; по умолчанию - системные часы.

        Возвращает:
            BlockInterface: шаблон блока.
        """
        pass

    @abstractmethod
    def locator(self) -> list[str]:
        """Строит locator основной цепи
        (headers_interface.build_locator).

        Возвращает:
            list[str]: хэши от вершины к генезису.
        """
        pass

    @abstractmethod
    def headers_after(self, locator: list[str], limit: int = 500) -> list[dict]:
        """Отдаёт заголовки основной цепи, начиная с блока,
        следующего за первым хэшем из locator, который лежит
        в основной цепи. Если таких хэшей нет - начиная с генезиса.

        Аргументы:
            locator: хэши цепи соседа (от вершины к генезису).
            limit: максимальное число заголовков.

        Возвращает:
            list[dict]: заголовки (to_dict) по возрастанию номера.
        """
        pass

    @abstractmethod
    def chain_report(self) -> list[dict]:
        """Проверяет целостность основной цепи по блокам
        (для страницы обзора).

        link_ok - prev_hash блока равен хэшу предыдущего блока
        (у генезиса всегда True); pow_ok - Proof of Work выполнен
        (у генезиса всегда True); merkle_ok - корень Меркла
        совпадает с транзакциями.

        Структура элемента:
        {"index": 1, "hash": "<64 hex>", "link_ok": true,
        "pow_ok": true, "merkle_ok": true}

        Возвращает:
            list[dict]: результат для каждого блока, от генезиса.
        """
        pass
