(() => {
  document.body.insertAdjacentHTML("beforeend", `
    <div id="chat" role="dialog" aria-label="Чат поддержки" hidden>
      <div class="head">
        <span class="avatar"><i class="icon i-logo"></i></span>
        <div class="who"><b>Нетти</b><small id="chat-state">Отвечает бот</small></div>
      </div>
      <div class="modes" id="chat-modes" role="group" aria-label="Кто отвечает">
        <button type="button" data-mode="bot" aria-pressed="true"><i class="icon i-logo"></i>Бот</button>
        <button type="button" data-mode="operator" aria-pressed="false"><i class="icon i-operator"></i>Оператор</button>
      </div>
      <div class="log" id="chat-log"><div class="msg">Здравствуйте! Я Нетти, помогу с тарифами, оплатой и настройкой. Что случилось?</div></div>
      <div id="chat-typing" aria-label="Печатает" hidden><i></i><i></i><i></i></div>
      <div class="chips" id="chat-chips"><button>Какие есть тарифы?</button><button>Не работает интернет</button><button>Как оплатить?</button></div>
      <form class="row" id="chat-form"><input id="chat-input" placeholder="Напишите вопрос" maxlength="1000" autocomplete="off"><button class="round" aria-label="Отправить"><i class="icon i-send"></i></button></form>
    </div>
    <button id="chat-toggle" aria-label="Открыть чат поддержки"><i class="icon i-chat"></i></button>`);
  const $ = (id) => document.getElementById(id);
  let id = localStorage.getItem("chatId");
  let last = 0;
  let loading = false;
  let pending = 0;
  let status = "bot";

  async function api(path, body) {
    const res = await fetch("/api/chat" + path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!res.ok) throw Object.assign(new Error(res.statusText), { status: res.status });
    return res.status === 204 ? null : res.json();
  }

  async function ensureChat() {
    if (!id) {
      id = (await api("", {})).id;
      localStorage.setItem("chatId", id);
    }
  }

  function render(next) {
    status = next;
    $("chat-state").textContent = { bot: "Отвечает бот", waiting: "Ждём оператора…", operator: "С вами оператор" }[status];
    for (const b of $("chat-modes").children) {
      b.setAttribute("aria-pressed", (b.dataset.mode === "bot") === (status === "bot"));
    }
  }

  async function refresh() {
    if (!id || loading) return;
    loading = true;
    try {
      const data = await api(`/${id}?after=${last}`);
      if (data.messages.length) $("chat-chips").hidden = true;
      for (const m of data.messages) {
        const div = document.createElement("div");
        div.className = `msg ${m.sender}` + (m.sender === "client" ? " mine" : "");
        div.textContent = (m.sender === "operator" ? "Оператор: " : "") + m.text;
        $("chat-log").append(div);
        last = m.id;
      }
      if (data.messages.length) $("chat-log").scrollTop = $("chat-log").scrollHeight;
      render(data.status);
    } catch (e) {
      if (e.status === 404) { id = null; last = 0; localStorage.removeItem("chatId"); }
    } finally {
      loading = false;
    }
  }

  function show(open) {
    $("chat").hidden = !open;
    $("chat-toggle").firstElementChild.className = `icon ${open ? "i-close" : "i-chat"}`;
    if (open) { refresh(); $("chat-input").focus(); }
  }
  $("chat-toggle").onclick = () => show($("chat").hidden);
  document.querySelectorAll("[data-open-chat]").forEach((b) => (b.onclick = () => show(true)));
  $("chat-chips").onclick = (e) => {
    if (e.target.tagName !== "BUTTON") return;
    $("chat-input").value = e.target.textContent;
    $("chat-form").requestSubmit();
    $("chat-chips").hidden = true;
  };
  if (location.hash === "#chat") show(true);
  $("chat-form").onsubmit = async (e) => {
    e.preventDefault();
    const text = $("chat-input").value.trim();
    if (!text) return;
    $("chat-input").value = "";
    pending++;
    $("chat-typing").hidden = false;
    try {
      await ensureChat();
      const sending = api(`/${id}/messages`, { text });
      setTimeout(refresh, 200);
      await sending;
      await refresh();
    } catch {
      $("chat-input").value = text;
    } finally {
      $("chat-typing").hidden = --pending === 0;
    }
  };
  $("chat-modes").onclick = async (e) => {
    const mode = e.target.closest("button")?.dataset.mode;
    if (!mode || (mode === "bot") === (status === "bot")) return;
    await ensureChat();
    await api(`/${id}/${mode === "bot" ? "cancel" : "operator"}`, {});
    await refresh();
  };
  setInterval(refresh, 2000);
})();
