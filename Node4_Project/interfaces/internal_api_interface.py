"""Внутреннее API: взаимодействие визуального интерфейса (страницы
в браузере) с программой на том же компьютере - полным узлом или
лёгким кошельком.

Локальная часть: на совместимость с другими участниками сети
не влияет. Обобщено для обеих программ: общие маршруты (кошелёк)
есть у обеих, остальные - только у той, где указано.

========================================================== Общие правила

* Отвечает только запросам с этого же компьютера (адрес клиента
  127.0.0.1 или ::1); с другого адреса - код 403
  и {"error": "текст"}.
* Тела - JSON-объекты в UTF-8 (serialization.parse_json). Тело
  POST, которое не JSON-объект, и ошибка проверки -> код 400
  и {"error": "текст"}.
* Суммы на выходе - строки в монетах (serialization.format_amount),
  на входе - строки, которые принимает serialization.parse_amount.
* Кошелёк: ни файл ключа, ни фраза восстановления, ни секрет
  на диск программы не пишутся; закрытый ключ живёт только
  в памяти и в сеть не уходит.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class InternalAPIInterface(ABC):
    """Маршруты внутреннего API."""

    # ================================================================== общие (узел и кошелёк)
    @abstractmethod
    def index(self) -> str:
        """GET / - HTML-страница интерфейса.

        Возвращает:
            str: HTML.
        """
        pass

    @abstractmethod
    def status(self) -> dict:
        """GET /api/status - состояние программы.

        Общая часть:
        {"app": "full" | "light", "network": params.name,
        "height": высота своей цепи (у кошелька - цепи
        заголовков), "tip": хэш вершины,
        "events": [последние записи журнала, новые первыми:
        {"time": Unix timestamp, "text": "..."}],
        "wallet": null | {"address"},
        "params": {"name", "block_time", "coinbase_maturity",
        "next_reward" (строка: params.block_reward(высота + 1)),
        "max_block_bytes"}}
        Только у полного узла дополнительно:
        "url": собственный адрес узла, "work" (строка),
        "tip_time": timestamp вершины, "mempool": размер очереди,
        "side_blocks": число блоков вне основной цепи,
        "peers": [как в GET /peers внешнего API],
        "mining": {"mode": "off" | "manual" | "auto",
        "hashrate", "found", "message", "template": вид шаблона
        как в /api/block | null}.
        Только у лёгкого кошелька дополнительно:
        "headers": число известных заголовков,
        "nodes": [{"url", "ok": true | false | null, "height",
        "note": причина ошибки}].

        Возвращает:
            dict: состояние.
        """
        pass

    @abstractmethod
    def wallet_create(self) -> dict:
        """POST /api/wallet/create - создать кошелёк (Wallet.create)
        и открыть его.

        Возвращает:
            dict: {"address", "mnemonic", "file_name", "file_text"}.
        """
        pass

    @abstractmethod
    def wallet_login(self) -> dict:
        """POST /api/wallet/login - открыть кошелёк.

        Тело - одно из: {"key_file": "<содержимое файла ключа>"}
        (Wallet.from_key_file), {"mnemonic": "<24 слова>"}
        (Wallet.from_mnemonic), {"secret": "<секрет>"}
        (Wallet.from_secret). Если есть key_file, используется он,
        иначе mnemonic, иначе secret.

        Возвращает:
            dict: {"address": "..."}; неверные данные - код 400.
        """
        pass

    @abstractmethod
    def wallet_key_file(self) -> dict:
        """GET /api/wallet/key-file - файл ключа открытого кошелька.

        Возвращает:
            dict: Wallet.key_file(); кошелёк не открыт - код 400.
        """
        pass

    @abstractmethod
    def wallet_mnemonic(self) -> dict:
        """GET /api/wallet/mnemonic - фраза восстановления
        открытого кошелька.

        Возвращает:
            dict: {"mnemonic": Wallet.recovery_phrase()}; кошелёк
            не открыт - код 400.
        """
        pass

    @abstractmethod
    def wallet_logout(self) -> dict:
        """POST /api/wallet/logout - закрыть кошелёк. У полного
        узла: если майнинг включён и адреса для награды без
        кошелька нет, майнинг выключается.

        Возвращает:
            dict: {"ok": true}.
        """
        pass

    @abstractmethod
    def wallet(self) -> dict:
        """GET /api/wallet - баланс и история открытого кошелька.

        Полный узел берёт данные из своей цепи, лёгкий кошелёк -
        из проверенных ответов узлов (см. external_api_interface,
        "Лёгкий кошелёк").

        Структура ответа:
        {"address",
        "total": сумма всех монет, "spendable": сумма монет, которые
        можно потратить в следующем блоке (coinbase - только
        созревшие), "incoming": сумма выходов на адрес в очереди,
        "history": [{"txid", "delta": изменение баланса (строка;
        null, если неизвестно), "coinbase",
        "status": "mempool" | "confirmed",
        "confirmations": число подтверждений (0 для mempool),
        "block_index": номер блока | null,
        "verified": проверено ли доказательство Меркла
        (у полного узла всегда true), "data",
        "counterparties": [адреса выходов, кроме своего]}]}
        История - сначала транзакции очереди, затем по убыванию
        номера блока. Суммы - строки.

        Возвращает:
            dict: сведения о кошельке; кошелёк не открыт -
            код 400.
        """
        pass

    @abstractmethod
    def wallet_preview(self) -> dict:
        """POST /api/wallet/preview - собрать и подписать перевод
        (Wallet.build_transaction по монетам, которые можно
        тратить), но не отправлять: показать владельцу для
        подтверждения.

        Тело: {"to": "<адрес>", "amount": "1,5",
        "fee": "" (по умолчанию) | "0,01", "data": "текст"};
        data - по правилам transaction_interface.check_data
        (иначе код 400).

        Возвращает:
            dict: {"transaction": <TransactionInterface.info()>,
            "fee": "0,0001", "inputs": число входов,
            "outputs": [{"address", "amount", "change": это сдача}]}.
        """
        pass

    @abstractmethod
    def wallet_send(self) -> dict:
        """POST /api/wallet/send - собрать, подписать и отправить
        перевод. Тело как у /api/wallet/preview.

        Полный узел добавляет транзакцию в свою очередь и рассылает
        соседям; лёгкий кошелёк отправляет её всем известным узлам
        (POST /tx внешнего API).

        Возвращает:
            dict: {"txid", "status": "accepted" | "known",
            "answers": {адрес узла: "accepted" | "known" |
            "rejected: <причина>" | "недоступен"}} ("answers" -
            только у лёгкого кошелька). Ни один узел
            не принял - код 400.
        """
        pass

    @abstractmethod
    def fee(self) -> dict:
        """GET /api/fee?amount=1,5 - комиссия по умолчанию для
        такой суммы (её выбирает реализация, локально).

        Возвращает:
            dict: {"fee": "0,0001"}; при amount <= 0 или неверной
            сумме - {"fee": ""}.
        """
        pass

    # ================================================================== только полный узел
    @abstractmethod
    def block(self) -> dict:
        """GET /api/block?hash=<хэш> или ?index=<номер> (по умолчанию
        вершина) - блок для обзора. По номеру ищется в основной
        цепи, по хэшу - в любой ветке.

        Вид блока: {"hash", "header": <заголовок>,
        "transactions": [{"txid", "coinbase", "senders": [адреса
        владельцев тратимых выходов, "?" если неизвестен],
        "data", "outputs": [{"address", "amount"}], "fee"}],
        "total_out", "in_main_chain", "confirmations",
        "siblings": [хэши других блоков с тем же номером],
        "next": хэш следующего блока основной цепи | null}.

        Возвращает:
            dict: {"block": вид блока, "height": высота};
            нет блока - код 404 и {"error": "текст"}.
        """
        pass

    @abstractmethod
    def forks(self) -> dict:
        """GET /api/forks - блоки боковых веток (следы развилок),
        до 100, по убыванию номера.

        Возвращает:
            dict: {"side": [{"index", "hash", "prev_hash",
            "main_hash": хэш блока основной цепи с тем же
            номером | null}]}.
        """
        pass

    @abstractmethod
    def tx(self, txid: str) -> dict:
        """GET /api/tx/<txid> - состояние транзакции.

        Возвращает:
            dict: BlockchainInterface.transaction_status();
            неизвестна - код 404 и {"error": "текст"}.
        """
        pass

    @abstractmethod
    def mempool(self) -> dict:
        """GET /api/mempool - очередь по убыванию комиссии за байт.

        Возвращает:
            dict: {"transactions": [{"txid", "fee", "amount"
            (сумма выходов), "senders", "data", "size" (байт),
            "fee_rate" (единиц за байт, 2 знака после точки),
            "in_next_block": попадёт ли в следующий блок
            (BlockchainInterface.select_transactions)}],
            "max_block_bytes": params.max_block_bytes}.
        """
        pass

    @abstractmethod
    def validate(self) -> dict:
        """GET /api/validate - проверка целостности основной цепи
        (BlockchainInterface.chain_report).

        Возвращает:
            dict: {"valid": все проверки всех блоков прошли,
            "blocks": [последние 50 элементов отчёта],
            "height": высота}.
        """
        pass

    @abstractmethod
    def mining_template(self) -> dict:
        """POST /api/mining/template - "Создать блок": шаблон
        BlockchainInterface.build_template с наградой на адрес
        открытого кошелька (если не открыт - на адрес для награды,
        заданный при запуске), data = "miner " + собственный адрес
        узла.

        Возвращает:
            dict: как /api/status; нет адреса для награды -
            код 400.
        """
        pass

    @abstractmethod
    def mining_start(self) -> dict:
        """POST /api/mining/start - включить майнинг.
        Тело: {"mode": "manual" | "auto"}.

        "manual" - добыть шаблон из /api/mining/template один раз;
        если за это время вершина сменилась, майнинг выключается
        с сообщением. "auto" - майнить непрерывно, пересобирая
        шаблон при смене вершины и раз в 30 с. Найденный блок
        проходит BlockchainInterface.add_block и рассылается
        соседям.

        Возвращает:
            dict: как /api/status; неизвестный режим, нет шаблона
            или адреса для награды - код 400.
        """
        pass

    @abstractmethod
    def mining_stop(self) -> dict:
        """POST /api/mining/stop - выключить майнинг.

        Возвращает:
            dict: как /api/status.
        """
        pass

    @abstractmethod
    def peers(self) -> dict:
        """POST /api/peers - подключиться к узлу вручную
        (connect, см. external_api_interface).
        Тело: {"url": "http://...:5000"}.

        Возвращает:
            dict: {"peers": [...]}; не удалось - код 400
            и {"error": "текст"}.
        """
        pass

    # ================================================================== только лёгкий кошелёк
    @abstractmethod
    def nodes(self) -> dict:
        """POST /api/nodes - добавить полный узел, к которому
        обращается кошелёк. Тело: {"url": "http://...:5000"}
        (external_api_interface.normalize_url); сразу скачиваются
        и проверяются его заголовки.

        Возвращает:
            dict: как /api/status.
        """
        pass
