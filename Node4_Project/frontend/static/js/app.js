/* Клиентская логика интерфейса Узла №4. Только vanilla JavaScript. */

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let payload = {};
  try { payload = await response.json(); } catch (_) { payload = {}; }
  if (!response.ok) throw new Error(payload.error || `Ошибка запроса (${response.status})`);
  return payload;
}

function setMessage(element, message, type = "") {
  if (!element) return;
  element.textContent = message || "";
  element.className = `form-message ${type}`.trim();
}

function shortHash(value, size = 15) {
  if (!value) return "—";
  return value.length > size * 2 ? `${value.slice(0, size)}…${value.slice(-size)}` : value;
}

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

async function refreshSidebar() {
  try {
    const payload = await api("/api/node4/status");
    const node = payload.node;
    const card = document.getElementById("sidebar-status");
    const value = document.getElementById("sidebar-status-value");
    const sub = document.getElementById("sidebar-status-sub");
    if (card) card.classList.add("online");
    if (value) value.textContent = "Активен";
    if (sub) sub.textContent = `${node.network} · высота ${node.height}`;
  } catch (_) {
    const value = document.getElementById("sidebar-status-value");
    if (value) value.textContent = "Нет данных";
  }
}

function renderNodes(nodes) {
  const container = document.getElementById("node-grid");
  if (!container) return;
  container.replaceChildren();
  if (!nodes.length) {
    container.append(makeElement("div", "empty-state", "Нет известных соседей. Подключите адрес узла сети ниже."));
    return;
  }
  nodes.forEach((node, index) => {
    const card = makeElement("article", "node-card");
    const top = makeElement("div", "node-card-top");
    top.append(makeElement("strong", "node-card-title", node.label));
    const status = makeElement("span", `pill ${node.status === "Текущий" ? "pill-current" : node.online ? "pill-online" : "pill-wait"}`, node.status);
    top.append(status);
    card.append(top, makeElement("div", "node-card-role", node.role), makeElement("div", "node-card-url", node.url));
    container.append(card);
  });
}

async function loadDashboard() {
  const payload = await api("/api/node4/status");
  const node = payload.node;
  const $ = (id) => document.getElementById(id);
  if ($("stat-network")) $("stat-network").textContent = node.network;
  if ($("stat-owner")) $("stat-owner").textContent = payload.owner_seed === "Не задан" ? "Не задан" : shortHash(payload.owner_seed, 16);
  if ($("stat-nodes")) $("stat-nodes").textContent = String(payload.nodes.length);
  if ($("stat-height")) $("stat-height").textContent = String(node.height);
  if ($("nodes-caption")) $("nodes-caption").textContent = `${payload.nodes.length} известных узлов · высота ${node.height}`;
  if ($("current-status")) $("current-status").textContent = "Активен";
  if ($("current-node")) $("current-node").textContent = node.label;
  if ($("peer-status")) $("peer-status").textContent = node.peer_count ? `Подключено соседей: ${node.peer_count}` : "Соседи не подключены";
  if ($("mempool-count")) $("mempool-count").textContent = String(node.mempool_count);
  if ($("tip-hash")) $("tip-hash").textContent = node.tip_hash;
  if ($("wallet-address")) $("wallet-address").textContent = node.wallet_connected ? node.wallet_address : "Кошелёк не подключён";
  if ($("wallet-status")) {
    $("wallet-status").textContent = node.wallet_connected ? "Подключён" : "Не подключён";
    $("wallet-status").className = `status-pill ${node.wallet_connected ? "status-online" : "status-neutral"}`;
  }
  if ($("create-wallet")) $("create-wallet").disabled = node.wallet_connected;
  if ($("download-wallet-key")) $("download-wallet-key").classList.toggle("hidden", !node.wallet_connected);
  if ($("send-transaction")) $("send-transaction").disabled = !node.wallet_connected;
  if ($("transaction-form-hint")) {
    $("transaction-form-hint").textContent = node.wallet_connected
      ? "Транзакция будет подписана закрытым ключом текущего кошелька."
      : "Сначала создайте кошелёк или войдите по файлу ключа.";
  }
  renderNodes(payload.nodes);
  if (node.wallet_connected) {
    await loadWalletBalance().catch((error) => {
      if ($("wallet-balance-total")) $("wallet-balance-total").textContent = error.message;
    });
  } else {
    ["wallet-balance-total", "wallet-balance-spendable", "wallet-balance-incoming"].forEach((id) => {
      if ($(id)) $(id).textContent = "—";
    });
  }
  await loadMempool().catch((error) => {
    const list = $("mempool-list");
    if (list) list.textContent = error.message;
  });
  await refreshLastTransactionStatus().catch(() => {});
  return payload;
}

async function loadWalletBalance() {
  const payload = await api("/api/node4/wallet/balance");
  const set = (id, value) => {
    const element = document.getElementById(id);
    if (element) element.textContent = `${value} KC`;
  };
  set("wallet-balance-total", payload.total_kc);
  set("wallet-balance-spendable", payload.spendable_kc);
  set("wallet-balance-incoming", payload.incoming_kc);
  return payload;
}

function renderMempool(transactions) {
  const container = document.getElementById("mempool-list");
  const count = document.getElementById("mempool-list-count");
  if (!container) return;
  if (count) count.textContent = `${transactions.length} транзакций ожидают включения в блок`;
  container.replaceChildren();
  if (!transactions.length) {
    container.append(makeElement("div", "empty-state", "Необработанных транзакций пока нет."));
    return;
  }
  transactions.forEach((tx) => {
    const card = makeElement("article", "mempool-card");
    const top = makeElement("div", "mempool-card-top");
    top.append(makeElement("strong", "mempool-txid", shortHash(tx.txid, 18)));
    top.append(makeElement("span", "pill pill-wait", "Ожидает"));
    card.append(top);
    const outputs = makeElement("div", "mempool-outputs");
    (tx.outputs || []).forEach((output) => {
      const row = makeElement("div", "mempool-output");
      row.append(makeElement("span", "mempool-address", shortHash(output.address, 14)));
      row.append(makeElement("strong", "", `${output.amount_kc} KC`));
      outputs.append(row);
    });
    card.append(outputs);
    const details = makeElement("div", "mempool-meta", `Комиссия: ${tx.fee_kc} KC · Размер: ${tx.size} байт`);
    card.append(details);
    if (tx.data) card.append(makeElement("p", "mempool-data", `Данные: ${tx.data}`));
    container.append(card);
  });
}

async function loadMempool() {
  const payload = await api("/api/node4/mempool");
  renderMempool(payload.transactions || []);
  return payload;
}

async function refreshLastTransactionStatus() {
  const txid = window.sessionStorage.getItem("node4-last-transaction");
  const panel = document.getElementById("last-transaction-status");
  if (!txid || !panel) return;
  panel.classList.remove("hidden");
  const idElement = document.getElementById("last-transaction-id");
  const badge = document.getElementById("last-transaction-badge");
  const description = document.getElementById("last-transaction-description");
  if (idElement) idElement.textContent = txid;
  const payload = await api(`/api/node4/transactions/${encodeURIComponent(txid)}/status`);
  if (!payload.found) {
    badge.textContent = "Пока не найдена";
    badge.className = "pill pill-wait";
    description.textContent = payload.message || "Транзакция отсутствует в mempool и основной цепочке этого узла.";
    return payload;
  }
  if (payload.status === "confirmed") {
    badge.textContent = "Подтверждена";
    badge.className = "pill pill-online";
    description.textContent = `Включена в блок №${payload.block_index}. Подтверждений: ${payload.confirmations}.`;
  } else {
    badge.textContent = "Ожидает включения";
    badge.className = "pill pill-wait";
    description.textContent = `Транзакция находится в mempool. Комиссия: ${payload.fee_kc || "—"} KC.`;
  }
  return payload;
}

function initDashboard() {
  const refresh = document.getElementById("refresh-network");
  const form = document.getElementById("connect-form");
  const message = document.getElementById("connect-message");

  loadDashboard().catch((error) => setMessage(message, error.message, "error"));
  if (refresh) refresh.addEventListener("click", async () => {
    refresh.disabled = true;
    refresh.textContent = "Обновление…";
    try {
      await api("/api/node4/refresh", { method: "POST", body: "{}" });
      await loadDashboard();
      setMessage(message, "Состояние сети обновлено.", "success");
    } catch (error) {
      setMessage(message, error.message, "error");
    } finally {
      refresh.disabled = false;
      refresh.textContent = "↻ Обновить сеть";
    }
  });
  if (form) form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const url = document.getElementById("peer-url").value.trim();
    if (!url) return setMessage(message, "Введите адрес узла.", "error");
    const submit = form.querySelector("button[type='submit']");
    submit.disabled = true;
    try {
      await api("/api/node4/peers", { method: "POST", body: JSON.stringify({ url }) });
      document.getElementById("peer-url").value = "";
      await loadDashboard();
      setMessage(message, "Узел подключён.", "success");
    } catch (error) {
      setMessage(message, error.message, "error");
    } finally {
      submit.disabled = false;
    }
  });

  const walletMessage = document.getElementById("wallet-message");
  const createWallet = document.getElementById("create-wallet");
  const walletFile = document.getElementById("wallet-file");
  const loginWallet = document.getElementById("login-wallet");
  const transactionForm = document.getElementById("transaction-form");
  const transactionMessage = document.getElementById("transaction-message");
  const sendTransaction = document.getElementById("send-transaction");
  const refreshMempoolButton = document.getElementById("refresh-mempool");
  if (createWallet) createWallet.addEventListener("click", async () => {
    createWallet.disabled = true;
    let created = false;
    try {
      const wallet = await api("/api/wallet/create", { method: "POST", body: "{}" });
      created = true;
      const blob = new Blob([wallet.file_text], { type: "text/plain;charset=utf-8" });
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = wallet.file_name;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
      document.getElementById("recovery-phrase").textContent = wallet.mnemonic;
      document.getElementById("recovery-box").classList.remove("hidden");
      await loadDashboard();
      setMessage(walletMessage, "Кошелёк создан. Файл ключа скачан — сохраните его.", "success");
    } catch (error) {
      setMessage(walletMessage, error.message, "error");
    } finally {
      createWallet.disabled = created;
    }
  });
  if (loginWallet) loginWallet.addEventListener("click", async () => {
    const file = walletFile.files[0];
    if (!file) return setMessage(walletMessage, "Сначала выберите файл ключа.", "error");
    loginWallet.disabled = true;
    try {
      const keyFile = await file.text();
      await api("/api/wallet/login", { method: "POST", body: JSON.stringify({ key_file: keyFile }) });
      document.getElementById("recovery-box").classList.add("hidden");
      await loadDashboard();
      setMessage(walletMessage, "Вход выполнен. Теперь можно создавать блоки.", "success");
    } catch (error) {
      setMessage(walletMessage, error.message, "error");
    } finally {
      loginWallet.disabled = false;
    }
  });
  if (transactionForm) transactionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const recipient = document.getElementById("transaction-recipient").value.trim();
    const amount = document.getElementById("transaction-amount").value.trim();
    const fee = document.getElementById("transaction-fee").value.trim();
    const data = document.getElementById("transaction-data").value.trim();
    if (!recipient || !amount) {
      setMessage(transactionMessage, "Укажите адрес получателя и сумму перевода.", "error");
      return;
    }
    if (sendTransaction) { sendTransaction.disabled = true; sendTransaction.textContent = "Создание и подписание…"; }
    try {
      const payload = await api("/api/node4/transactions", {
        method: "POST",
        body: JSON.stringify({ to_address: recipient, amount_kc: amount, fee_kc: fee, data }),
      });
      if (payload.status !== "accepted" && payload.status !== "known") {
        throw new Error(payload.message || `Транзакция не принята: ${payload.status}`);
      }
      window.sessionStorage.setItem("node4-last-transaction", payload.txid);
      transactionForm.reset();
      document.getElementById("transaction-fee").value = "0.0001";
      setMessage(transactionMessage, payload.message || "Транзакция отправлена.", "success");
      // Отправка уже подтверждена сервером; ошибка обновления панели не должна
      // создавать впечатление, что сама транзакция не была принята.
      await Promise.allSettled([loadDashboard(), loadMempool(), refreshLastTransactionStatus()]);
    } catch (error) {
      setMessage(transactionMessage, error.message, "error");
    } finally {
      if (sendTransaction) {
        sendTransaction.disabled = !document.getElementById("wallet-address").textContent ||
          document.getElementById("wallet-address").textContent === "Кошелёк не подключён";
        sendTransaction.textContent = "Подписать и отправить";
      }
    }
  });

  if (refreshMempoolButton) refreshMempoolButton.addEventListener("click", async () => {
    refreshMempoolButton.disabled = true;
    try { await loadMempool(); }
    catch (error) { setMessage(transactionMessage, error.message, "error"); }
    finally { refreshMempoolButton.disabled = false; }
  });

  window.setInterval(() => loadDashboard().catch(() => {}), 7000);
}

async function initCreate() {
  const $ = (id) => document.getElementById(id);
  const prepareButton = $("prepare-block");
  const mineButton = $("mine-block");
  const clearButton = $("clear-form");
  const message = $("create-message");
  const state = $("create-state");
  const dataInput = $("block-data");
  let preparedIndex = null;
  let polling = false;

  async function updatePreview() {
    const payload = await api("/api/node4/status");
    $("block-number").value = String(payload.node.height + 1);
    $("prev-hash").value = payload.node.tip_hash;
    $("block-time").value = "Будет зафиксировано при подготовке";
    $("nonce-value").value = "Подбирается майнером";
  }

  await updatePreview().catch((error) => setMessage(message, error.message, "error"));

  dataInput.addEventListener("input", () => {
    if (preparedIndex !== null) {
      preparedIndex = null;
      mineButton.disabled = true;
      state.textContent = "Требуется подготовка";
      state.className = "status-pill status-neutral";
      $("hash-status").textContent = "Данные изменены";
      $("proof-state").textContent = "Подготовьте новый шаблон";
      setMessage(message, "Данные изменились. Подготовьте шаблон заново.");
    }
  });

  prepareButton.addEventListener("click", async () => {
    prepareButton.disabled = true;
    mineButton.disabled = true;
    setMessage(message, "Подготавливаем заголовок и список транзакций…");
    try {
      const payload = await api("/api/node4/template", {
        method: "POST",
        body: JSON.stringify({ data: dataInput.value }),
      });
      const block = payload.block;
      preparedIndex = block.index;
      $("block-number").value = String(block.index);
      $("prev-hash").value = block.prev_hash;
      $("block-time").value = block.timestamp_text;
      $("nonce-value").value = "Ожидает Proof-of-Work";
      $("merkle-root").textContent = block.merkle_root;
      $("block-hash").textContent = "Ещё не рассчитан: требуется Proof-of-Work";
      $("hash-status").textContent = "Шаблон готов";
      $("proof-state").textContent = `Готов к расчёту · транзакций: ${block.transactions_count}`;
      $("mining-progress").style.width = "0%";
      state.textContent = "Шаблон готов";
      state.className = "status-pill status-online";
      mineButton.disabled = false;
      setMessage(message, payload.message, "success");
    } catch (error) {
      state.textContent = "Ошибка";
      state.className = "status-pill status-offline";
      setMessage(message, error.message, "error");
    } finally {
      prepareButton.disabled = false;
    }
  });

  mineButton.addEventListener("click", async () => {
    if (preparedIndex === null) return;
    mineButton.disabled = true;
    prepareButton.disabled = true;
    state.textContent = "Майнинг…";
    state.className = "status-pill status-neutral";
    $("hash-status").textContent = "Идёт поиск nonce";
    $("proof-state").textContent = "Подбор значения nonce";
    setMessage(message, "Выполняется Proof-of-Work. Не закрывайте страницу до завершения.");
    $("mining-progress").style.width = "35%";
    try {
      await api("/api/node4/mine", { method: "POST", body: "{}" });
      polling = true;
      await pollMining();
    } catch (error) {
      state.textContent = "Ошибка";
      state.className = "status-pill status-offline";
      setMessage(message, error.message, "error");
      prepareButton.disabled = false;
      mineButton.disabled = false;
    }
  });

  async function pollMining() {
    const start = Date.now();
    while (polling) {
      const payload = await api("/api/node4/status");
      const mining = payload.mining;
      if (mining.mode === "manual") {
        const elapsed = Math.floor((Date.now() - start) / 1000);
        $("mining-progress").style.width = `${Math.min(90, 35 + elapsed * 2)}%`;
        $("proof-state").textContent = `Подбирается nonce · ${elapsed} сек.`;
        await new Promise((resolve) => window.setTimeout(resolve, 900));
        continue;
      }
      polling = false;
      $("mining-progress").style.width = "100%";
      const detail = await api(`/api/node4/blocks/index/${preparedIndex}`).catch(() => null);
      if (detail && detail.block) {
        const block = detail.block;
        $("nonce-value").value = String(block.header.nonce);
        $("block-hash").textContent = block.hash;
        $("merkle-root").textContent = block.header.merkle_root;
        $("proof-state").textContent = block.pow_ok ? "Proof-of-Work подтверждён" : "Проверка не пройдена";
        $("hash-status").textContent = block.pow_ok ? "Сгенерирован" : "Ошибка";
        state.textContent = block.pow_ok ? "Блок создан" : "Не подтверждён";
        state.className = `status-pill ${block.pow_ok ? "status-online" : "status-offline"}`;
        setMessage(message, mining.message || `Блок №${block.index} добавлен в цепочку.`, block.pow_ok ? "success" : "error");
      } else {
        state.textContent = "Остановлен";
        state.className = "status-pill status-neutral";
        $("proof-state").textContent = mining.message || "Майнинг завершён без нового блока";
        setMessage(message, mining.message || "Блок не был добавлен.", "error");
      }
      preparedIndex = null;
      prepareButton.disabled = false;
      mineButton.disabled = true;
      await updatePreview();
      return;
    }
  }

  clearButton.addEventListener("click", async () => {
    dataInput.value = "";
    preparedIndex = null;
    mineButton.disabled = true;
    $("hash-status").textContent = "Не подготовлен";
    $("block-hash").textContent = "Появится после успешного Proof-of-Work";
    $("merkle-root").textContent = "—";
    $("proof-state").textContent = "Заполните данные и подготовьте шаблон";
    $("mining-progress").style.width = "0%";
    state.textContent = "Ожидание";
    state.className = "status-pill status-neutral";
    setMessage(message, "Поля очищены.");
    await updatePreview();
  });
}

function renderBlockDetail(block) {
  const container = document.getElementById("block-details");
  const title = document.getElementById("selected-block-label");
  title.textContent = `Выбран блок №${block.index}`;
  container.replaceChildren();

  const header = makeElement("div", "detail-title");
  header.append(makeElement("h3", "", `Блок №${block.index}`));
  header.append(makeElement("span", `status-pill ${block.pow_ok && block.merkle_ok ? "status-online" : "status-offline"}`, block.pow_ok && block.merkle_ok ? "Проверен" : "Проверка ошибки"));
  container.append(header);

  const grid = makeElement("div", "detail-grid");
  const fields = [
    ["Хэш блока", block.hash, true],
    ["Номер блока", String(block.index)],
    ["Дата создания", block.timestamp_text],
    ["Предыдущий хэш", block.header.prev_hash, true],
    ["Корень Меркла", block.header.merkle_root, true],
    ["Количество транзакций", String(block.transactions_count)],
    ["Размер блока", `${block.size} байт`],
    ["Nonce", String(block.header.nonce)],
    ["Target", block.header.target, true],
  ];
  fields.forEach(([label, value, full]) => {
    const field = makeElement("div", `detail-field ${full ? "full" : ""}`);
    field.append(makeElement("span", "", label), makeElement("strong", "", value));
    grid.append(field);
  });
  container.append(grid);

  container.append(makeElement("h4", "detail-subheading", "Транзакции блока"));
  if (!block.transactions.length) {
    container.append(makeElement("p", "muted", "В блоке нет транзакций."));
  } else {
    block.transactions.forEach((tx, index) => {
      const card = makeElement("article", "tx-card");
      card.append(makeElement("strong", "", `${index + 1}. ${tx.coinbase ? "Coinbase" : "Транзакция"} · ${shortHash(tx.txid, 18)}`));
      card.append(makeElement("p", "", `Входов: ${tx.inputs_count} · Выходов: ${tx.outputs_count}`));
      if (tx.data) card.append(makeElement("p", "", `Данные: ${tx.data}`));
      container.append(card);
    });
  }
}

async function loadBlockList(query = "") {
  const payload = await api(`/api/node4/blocks?q=${encodeURIComponent(query)}`);
  const container = document.getElementById("block-list");
  const count = document.getElementById("blocks-count");
  container.replaceChildren();
  count.textContent = `${payload.blocks.length} блоков`;
  if (!payload.blocks.length) {
    container.append(makeElement("div", "empty-state", "Ничего не найдено. Проверьте запрос или нажмите «Сброс»."));
    return;
  }
  payload.blocks.forEach((block) => {
    const button = makeElement("button", "block-list-item");
    button.type = "button";
    button.dataset.index = block.index;
    const top = makeElement("div", "block-list-item-top");
    top.append(makeElement("strong", "", `Блок №${block.index}`));
    top.append(makeElement("span", "pill pill-online", block.pow_ok ? "PoW OK" : "Genesis"));
    button.append(top);
    button.append(makeElement("small", "hash-short", `Хэш: ${shortHash(block.hash, 10)}`));
    button.append(makeElement("small", "", `Пред. хэш: ${shortHash(block.prev_hash, 10)}`));
    button.append(makeElement("small", "", `${block.transactions_count} транзакц. · ${block.timestamp_text}`));
    button.addEventListener("click", async () => {
      document.querySelectorAll(".block-list-item").forEach((item) => item.classList.remove("selected"));
      button.classList.add("selected");
      const details = await api(`/api/node4/blocks/index/${block.index}`);
      renderBlockDetail(details.block);
    });
    container.append(button);
  });
  const first = container.querySelector(".block-list-item");
  if (first) first.click();
}

function initBlocks() {
  const form = document.getElementById("block-search-form");
  const input = document.getElementById("block-search");
  const reset = document.getElementById("reset-search");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    loadBlockList(input.value.trim()).catch((error) => {
      document.getElementById("block-list").textContent = error.message;
    });
  });
  reset.addEventListener("click", () => {
    input.value = "";
    loadBlockList().catch(() => {});
  });
  loadBlockList().catch((error) => {
    document.getElementById("block-list").textContent = error.message;
  });
}

document.addEventListener("DOMContentLoaded", () => {
  refreshSidebar();
  const page = document.body.dataset.page;
  if (page === "dashboard") initDashboard();
  if (page === "create") initCreate();
  if (page === "blocks") initBlocks();
});
