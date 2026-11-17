# Узел №4 — KnowledgeCoin

Самостоятельное приложение полного узла частной сети KnowledgeCoin. Интерфейс сделан по макету команды: **Вход**, **Создание**, **Просмотр**, **Справка**. Общие правила сети и формат обмена сохраняют совместимость с узлом владельца.

## Структура проекта

```text
Node4_Project/
├── interfaces/              # общий пакет specification/interfaces (не изменять)
├── knowledgecoin/           # собственная реализация блокчейн-узла
│   ├── block_header.py      # BlockHeader
│   ├── transaction.py       # TxInput, TxOutput, Transaction
│   ├── block.py             # Block
│   ├── crypto.py            # KeyPair, secp256k1, low-S
│   ├── wallet.py            # Wallet
│   ├── blockchain.py        # UTXO, mempool, проверки, forks/reorg
│   ├── headers.py           # HeaderChain для SPV
│   ├── light_wallet.py      # проверка Merkle proof
│   ├── storage.py           # локальные файлы
│   ├── full_node.py         # соседи, синхронизация, gossip, майнинг
│   └── p2p_server.py        # ExternalAPIInterface и внешние маршруты
├── backend/                 # серверная логика своего приложения
│   ├── app.py               # страницы и локальный API
│   └── node_service.py      # данные для интерфейса
├── frontend/                # интерфейс по макету команды
│   ├── templates/           # dashboard, create, blocks, help
│   └── static/              # CSS и JavaScript
├── tests/                   # автоматические тесты
├── run.py                   # запуск Узла №4
├── requirements.txt
├── TEAM_API.md              # договорённости между участниками
└── QUICK_START.md           # инструкция запуска
```

## Соответствие минимальному порядку реализации

1. Общий пакет `interfaces/` скопирован из `specification/interfaces/`, включая `wordlist_en.txt`.
2. Собственные `BlockHeader`, `TxInput`, `TxOutput`, `Transaction`, `Block`; методы разбора используют проверки `check_header_dict`, `check_transaction_dict`, `check_block_dict`.
3. Собственные `KeyPair` на secp256k1 с детерминированной подписью и low-S; реализован `Wallet`.
4. Собственный `Blockchain`: валидация блоков и транзакций, UTXO, mempool, выбор ветки по накопленной работе, реорганизация и восстановление состояния.
5. Реализован `ExternalAPIInterface`: `/info`, `/peers`, `/tx`, `/block`, `/headers`, `/mempool`, `/address/<address>/utxos`, `/address/<address>/history`.
6. Дополнительно реализованы `HeaderChainInterface` и проверка Merkle proof для лёгкого кошелька.
7. Локальный API и HTML/CSS/JS приложения заменены собственной реализацией по макету команды.

## Быстрый запуск

Требуется Python 3.12. Подробные команды Windows и подключение к Узлу 0 указаны в [QUICK_START.md](QUICK_START.md).

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python run.py
```

Открыть <http://127.0.0.1:5004>.

## Разделение командной работы

- **Марат — блокчейн-ядро:** `knowledgecoin/block_header.py`, `transaction.py`, `block.py`, `crypto.py`, `wallet.py`, `blockchain.py`, `headers.py`, `light_wallet.py`, `miner.py`.
- **Маша — бэкенд и интеграция:** `knowledgecoin/storage.py`, `full_node.py`, `p2p_client.py`, `p2p_server.py`, `backend/`, `run.py`.
- **Настя — фронтенд:** `frontend/templates/`, `frontend/static/`.
- **Общий контракт:** каталог `interfaces/` не изменять без согласования всей команды; он задаёт совместимость с остальными узлами.

Перед объединением изменений участники сверяют интерфейсы вызовов из [TEAM_API.md](TEAM_API.md).

## Проверка

```powershell
python -m pytest -q
```

Зависимости: Flask, requests и ecdsa. Сетевой запуск требует доступности IP/порта соседнего узла и одинакового имени сети/Genesis block.
