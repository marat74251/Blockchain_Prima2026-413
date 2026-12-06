# Границы модулей и обмен между участниками

## Разделение файлов

| Участник | Каталоги / файлы | Что меняет |
|---|---|---|
| Марат | `knowledgecoin/block_header.py`, `transaction.py`, `block.py`, `crypto.py`, `wallet.py`, `blockchain.py`, `headers.py`, `light_wallet.py`, `miner.py` | Модели, криптография, правила блоков/транзакций, UTXO, mempool, цепочка и reorg |
| Маша | `knowledgecoin/storage.py`, `full_node.py`, `p2p_client.py`, `p2p_server.py`, `backend/`, `run.py` | Хранение, сетевой процесс узла, внешние маршруты, локальный API и интеграция |
| Настя | `frontend/templates/`, `frontend/static/` | HTML-страницы, CSS, JS и пользовательские сценарии |
| Все | `interfaces/` | Только читают и сверяют с общей спецификацией; изменения — по согласованию |

## Поток создания блока

1. Frontend отправляет `POST /api/node4/template` с `{ "data": "..." }`.
2. Backend берёт адрес кошелька и вызывает `Blockchain.build_template(address, data)`.
3. Frontend запускает `POST /api/node4/mine`.
4. FullNode подбирает nonce, передаёт готовый блок в `Blockchain.add_block` и рассылает его соседям.
5. Frontend получает статус через `GET /api/node4/status` и показывает блок в «Просмотре».

## Локальный API интерфейса

| Метод и путь | Назначение |
|---|---|
| `GET /api/node4/status` | Сводка сети, узлов, кошелька и майнинга |
| `GET /api/node4/blocks?q=` | Список блоков с поиском |
| `GET /api/node4/blocks/index/<index>` | Подробности блока по номеру |
| `GET /api/node4/blocks/hash/<hash>` | Подробности блока по хэшу |
| `POST /api/node4/template` | Подготовка шаблона блока |
| `POST /api/node4/mine` | Запуск Proof-of-Work |
| `POST /api/node4/mining/stop` | Остановка майнинга |
| `POST /api/node4/peers` | Подключение к соседнему узлу |
| `POST /api/node4/refresh` | Обновление списка соседей/синхронизация |
| `POST /api/wallet/create` | Создание кошелька |
| `POST /api/wallet/login` | Вход по key-файлу |
| `POST /api/wallet/restore` | Восстановление по фразе |
| `GET /api/node4/wallet-backup` | Скачивание резервного key-файла |
| `POST /api/node4/transactions` | Создание и отправка транзакции |

## Внешний протокол между узлами

Внешние маршруты не зависят от UI и должны сохранять формат владельца сети:

- `GET /info`
- `GET/POST /peers`
- `POST /tx`
- `POST /block`, `GET /block/<hash>`
- `GET /headers`
- `GET /mempool`
- `GET /address/<address>/utxos`
- `GET /address/<address>/history`

**Важно:** локальные `/api/...` — внутренняя часть приложения Узла №4. Между узлами используется только внешний API по общей спецификации.

## Локальные API для кошелька и транзакций

- `POST /api/node4/transactions` — принимает `to_address`, `amount_kc`, `fee_kc`, `data`; сумма и комиссия передаются десятичными строками в KC. Сервер преобразует их в минимальные единицы, формирует и подписывает транзакцию активным кошельком, проверяет через Blockchain и рассылает соседям после принятия.
- `GET /api/node4/mempool` — возвращает список необработанных транзакций для отображения в интерфейсе.
- `GET /api/node4/wallet/balance` — возвращает общий, доступный и ожидаемый баланс активного кошелька.
- `GET /api/node4/transactions/<txid>/status` — возвращает состояние транзакции (`mempool`, `confirmed` или `unknown`).
