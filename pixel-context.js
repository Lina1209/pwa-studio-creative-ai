(() => {
  "use strict";
  if (window.__pwaPixelContextLoaded) return;
  window.__pwaPixelContextLoaded = true;

  const views = {
    home: ["Главная", "Помочь начать работу и выбрать следующий шаг."],
    create: ["Создание видео", "Помочь собрать идею, формат, сценарий и план генерации."],
    movie: ["Миникиностудия", "Помочь развить фильм, персонажей, сцены и версии сценария."],
    editor: ["Видеоредактор", "Помочь с монтажным планом, последовательностью кадров и экспортом."],
    prompts: ["Prompt Studio", "Помочь улучшить промт, структуру и параметры результата."],
    library: ["Медиатека", "Помочь организовать материалы и подготовить их к проекту."],
    showcase: ["Афиша", "Помочь оформить публикацию и описание творческой работы."],
    characters: ["Библиотека персонажей", "Помочь описать персонажа и подготовить карточку референсов."],
    account: ["Личный кабинет", "Помочь разобраться с профилем и доступными настройками."],
    voice: ["Голос и музыка", "Помочь подготовить текст, музыкальную концепцию и план озвучивания."],
    scenes: ["Сценарий и сцены", "Помочь разбить историю на сцены и описать действия."],
    assistant: ["AI Companion", "Помочь сформулировать запрос Кати и продолжить работу."],
    guide: ["Путеводитель", "Подсказать порядок работы с инструментами студии."],
    rules: ["Правила и безопасность", "Проверить приватность, авторские права и безопасную публикацию."],
    settings: ["Настройки", "Помочь понять доступные настройки студии."],
    about: ["О студии", "Объяснить возможности PWA Studio и назначение её инструментов."],
    guestspace: ["Гостевое пространство", "Помочь подготовить черновик и объяснить ограничения гостевого режима."]
  };

  const style = document.createElement("style");
  style.textContent = `
    #pixel-context-launch{position:fixed;right:18px;bottom:18px;z-index:9000;border:1px solid #b89aff;background:#241b3c;color:#fff;border-radius:999px;padding:12px 17px;font:700 13px system-ui;box-shadow:0 8px 28px #0005;cursor:pointer}
    #pixel-context-panel{position:fixed;right:18px;bottom:76px;z-index:9001;width:min(360px,calc(100vw - 28px));max-height:min(70vh,560px);overflow:auto;background:#171426;color:#f7f3ff;border:1px solid #8c70c6;border-radius:18px;padding:17px;box-shadow:0 18px 60px #0009;font:14px/1.5 system-ui}
    #pixel-context-panel[hidden]{display:none}
    #pixel-context-panel h2{font-size:18px;margin:0 0 5px;color:#d7c2ff}
    #pixel-context-panel p{color:#c8bfd9;margin:7px 0 12px}
    #pixel-context-panel .pixel-context-actions{display:flex;flex-wrap:wrap;gap:7px;margin:10px 0}
    #pixel-context-panel button{border:1px solid #64547e;border-radius:9px;padding:8px 10px;background:#29213b;color:#fff;cursor:pointer;font:600 12px system-ui}
    #pixel-context-panel button:focus-visible,#pixel-context-launch:focus-visible{outline:3px solid #f3d67a;outline-offset:3px}
    #pixel-context-panel .pixel-context-status{font-size:11px;color:#b7a9ce;border-top:1px solid #443954;padding-top:10px}
    #pixel-context-panel .pixel-context-close{float:right}
    @media(max-width:480px){#pixel-context-launch{right:12px;bottom:12px}#pixel-context-panel{right:12px;bottom:68px}}
  `;
  document.head.appendChild(style);

  const launch = document.createElement("button");
  launch.id = "pixel-context-launch";
  launch.type = "button";
  launch.textContent = "✦ Pixel";
  launch.setAttribute("aria-expanded", "false");
  launch.setAttribute("aria-controls", "pixel-context-panel");

  const panel = document.createElement("section");
  panel.id = "pixel-context-panel";
  panel.hidden = true;
  panel.setAttribute("aria-label", "Контекстный помощник Pixel");
  panel.innerHTML = `
    <button type="button" class="pixel-context-close" data-pixel-action="close" aria-label="Закрыть">×</button>
    <h2>Pixel · помощник рабочего места</h2>
    <p id="pixel-context-view"></p>
    <p id="pixel-context-guidance"></p>
    <div class="pixel-context-actions">
      <button type="button" data-pixel-action="explain">Объяснить</button>
      <button type="button" data-pixel-action="create">Помочь создать</button>
      <button type="button" data-pixel-action="check">Проверить</button>
      <button type="button" data-pixel-action="copy">Скопировать контекст</button>
      <button type="button" data-pixel-action="kati">Передать задачу Кати</button>
    </div>
    <p class="pixel-context-status" id="pixel-context-status" role="status" aria-live="polite">Контекст формируется локально. Pixel пока не запускает модели, не отправляет данные и не изменяет проекты.</p>
  `;
  document.body.append(launch, panel);

  const activeView = () => {
    const active = document.querySelector(".view.active[id^='view-']");
    const key = active?.id.replace("view-", "") || "home";
    return { key, data: views[key] || ["Рабочее пространство", "Помочь с текущей задачей."] };
  };
  const contextText = () => {
    const { key, data } = activeView();
    const active = document.querySelector(".view.active[id^='view-']");
    const title = active?.querySelector("h1")?.textContent?.trim().slice(0, 120) || data[0];
    return ["PWA Studio — контекст рабочего места", "Раздел: " + data[0], "Ключ раздела: " + key, "Заголовок экрана: " + title, "Задача Pixel: " + data[1], "Ограничение: только подготовка контекста; без внешних вызовов и изменений данных."].join("\n");
  };
  const refresh = () => {
    const { data } = activeView();
    panel.querySelector("#pixel-context-view").textContent = "Сейчас открыт раздел: " + data[0] + ".";
    panel.querySelector("#pixel-context-guidance").textContent = data[1];
  };
  const open = () => { refresh(); panel.hidden = false; launch.setAttribute("aria-expanded", "true"); panel.querySelector('[data-pixel-action="explain"]').focus(); };
  const close = () => { panel.hidden = true; launch.setAttribute("aria-expanded", "false"); launch.focus(); };
  launch.addEventListener("click", () => panel.hidden ? open() : close());
  panel.addEventListener("click", async event => {
    const button = event.target.closest("[data-pixel-action]");
    if (!button) return;
    const action = button.dataset.pixelAction;
    const status = panel.querySelector("#pixel-context-status");
    if (action === "close") return close();
    if (action === "copy") {
      try { await navigator.clipboard.writeText(contextText()); status.textContent = "Контекст скопирован. Он не отправлялся на сервер."; }
      catch (_) { status.textContent = "Копирование недоступно в этом браузере. Используйте кнопку передачи Кати."; }
      return;
    }
    const intent = action === "kati" ? "Помоги мне продолжить работу в этом разделе." :
      action === "explain" ? "Объясни, как работать в этом разделе, пошагово." :
      action === "create" ? "Помоги создать результат в этом разделе. Сначала уточни необходимые параметры." :
      "Составь проверочный список для результата в этом разделе и укажи, какие доказательства нужны.";
    const nav = document.querySelector('[data-view="assistant"]');
    if (!nav) {
      status.textContent = "Не удалось найти переход к Кати. Контекст можно скопировать отдельно.";
      return;
    }
    // Capture the originating workspace before navigation changes the active view.
    const originatingContext = contextText();
    nav.click();
    window.setTimeout(() => {
      const input = document.querySelector("#assistantInput");
      if (!input) {
        status.textContent = "Раздел Кати открыт, но поле сообщения не найдено. Контекст не отправлен.";
        return;
      }
      input.value = originatingContext + "\nЗапрос: " + intent;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
      status.textContent = "Задача подготовлена в поле сообщения Кати. Проверьте текст и нажмите «Отправить» — без вашего нажатия запрос не уйдёт. Панель Pixel можно закрыть кнопкой ×.";
      refresh();
    }, 120);
  });

  document.addEventListener("click", event => {
    if (event.target.closest("[data-view]") || event.target.closest("[data-go]")) {
      window.setTimeout(() => { if (!panel.hidden) refresh(); }, 0);
    }
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !panel.hidden) close();
  });
})();