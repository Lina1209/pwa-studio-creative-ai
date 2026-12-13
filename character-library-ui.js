(() => {
  const byId = id => document.getElementById(id);
  const grid = byId("characterGrid");
  if (!grid) return;
  const status = byId("characterLibraryStatus");
  const form = byId("characterForm");
  const saveButton = byId("characterSave");
  const apiBase = () => (localStorage.getItem("pwa-studio-api-url") || "https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/, "");
  const config = window.PWA_SUPABASE_CONFIG || {};
  const client = window.supabase && config.url && config.publishableKey
    ? window.supabase.createClient(config.url, config.publishableKey)
    : null;
  let session = null;
  let characters = [];
  let mediaItems = [];
  let editingId = null;
  let referencesByCharacter = new Map();
  let previewUrls = new Map();
  let busy = false;

  const say = (message, error = false) => {
    status.textContent = message;
    status.dataset.state = error ? "error" : "info";
  };
  const request = async (path, options = {}) => {
    if (!session?.access_token) throw new Error("Войдите в аккаунт, чтобы открыть личную библиотеку персонажей.");
    const response = await fetch(apiBase() + path, {
      ...options,
      headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), Authorization: "Bearer " + session.access_token, ...(options.headers || {}) }
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Ошибка API (" + response.status + ").");
    return data;
  };
  const clearPreviews = () => {
    previewUrls.forEach(url => URL.revokeObjectURL(url));
    previewUrls.clear();
  };
  const imagePreview = async assetId => {
    if (previewUrls.has(assetId)) return previewUrls.get(assetId);
    const response = await fetch(apiBase() + "/api/media/" + encodeURIComponent(assetId) + "/preview", {
      headers: { Authorization: "Bearer " + session.access_token }
    });
    if (!response.ok) return null;
    const url = URL.createObjectURL(await response.blob());
    previewUrls.set(assetId, url);
    return url;
  };
  const openForm = character => {
    editingId = character?.id || null;
    byId("characterFormTitle").textContent = editingId ? "Изменить персонажа" : "Новый персонаж";
    byId("characterName").value = character?.name || "";
    byId("characterDescription").value = character?.description || "";
    byId("characterAppearance").value = character?.appearance_notes || "";
    byId("characterFormFeedback").textContent = "Описание и детали внешности будут доступны в проектах студии.";
    form.hidden = false;
    form.scrollIntoView({ behavior: "smooth", block: "start" });
    byId("characterName").focus();
  };
  const emptyState = (title, note) => {
    const box = document.createElement("div");
    box.className = "character-empty panel";
    const icon = document.createElement("span"); icon.textContent = "✧";
    const heading = document.createElement("b"); heading.textContent = title;
    const hint = document.createElement("small"); hint.textContent = note;
    box.append(icon, heading, hint); return box;
  };
  const button = (label, action, className = "") => {
    const el = document.createElement("button");
    el.type = "button"; el.textContent = label; el.className = className;
    el.addEventListener("click", action); return el;
  };
  const loadReferences = async characterId => {
    const refs = await request("/api/characters/" + encodeURIComponent(characterId) + "/references");
    referencesByCharacter.set(characterId, refs);
    return refs;
  };
  const renderCard = async character => {
    const card = document.createElement("article"); card.className = "character-card";
    const head = document.createElement("div"); head.className = "character-card-head";
    const avatar = document.createElement("div"); avatar.className = "character-avatar"; avatar.textContent = (character.name || "?").trim().slice(0,1).toUpperCase();
    const title = document.createElement("div"); title.className = "character-card-title";
    const name = document.createElement("h3"); name.textContent = character.name || "Без имени";
    const meta = document.createElement("small"); meta.textContent = character.is_archived ? "В архиве" : "Персонаж · личная библиотека";
    title.append(name, meta); head.append(avatar, title); card.append(head);
    if (character.description) { const desc = document.createElement("p"); desc.className = "character-description"; desc.textContent = character.description; card.append(desc); }
    if (character.appearance_notes) {
      const appearance = document.createElement("div"); appearance.className = "character-appearance";
      const label = document.createElement("b"); label.textContent = "ПОСТОЯННЫЕ ДЕТАЛИ ОБРАЗА";
      const text = document.createElement("p"); text.textContent = character.appearance_notes;
      appearance.append(label, text); card.append(appearance);
    }
    const referenceArea = document.createElement("div"); referenceArea.className = "character-reference-area";
    const referenceHead = document.createElement("div"); referenceHead.className = "character-reference-head";
    const referenceLabel = document.createElement("b"); referenceLabel.textContent = "Изображения-референсы";
    referenceHead.append(referenceLabel); referenceArea.append(referenceHead);
    const referenceList = document.createElement("div"); referenceList.className = "character-reference-list";
    const refs = await loadReferences(character.id).catch(() => []);
    for (const ref of refs) {
      const chip = document.createElement("div"); chip.className = "character-reference";
      const thumb = document.createElement("img"); thumb.alt = ""; thumb.loading = "lazy";
      const url = await imagePreview(ref.asset_id).catch(() => null); if (url) thumb.src = url;
      const file = document.createElement("span"); file.textContent = ref.file_name || "Изображение";
      const remove = button("×", async () => {
        try { await request("/api/characters/" + character.id + "/references/" + ref.asset_id, { method: "DELETE" }); await render(); say("Изображение-референс отвязано. Сам файл в медиатеке сохранён."); }
        catch (error) { say(error.message, true); }
      });
      remove.setAttribute("aria-label", "Убрать референс " + (ref.file_name || ""));
      chip.append(thumb, file, remove); referenceList.append(chip);
    }
    if (!refs.length) { const noRefs = document.createElement("small"); noRefs.textContent = "Пока нет изображений. Выберите изображение из приватной медиатеки ниже."; noRefs.style.color = "var(--muted)"; referenceList.append(noRefs); }
    referenceArea.append(referenceList);
    const picker = document.createElement("div"); picker.className = "character-reference-picker";
    const select = document.createElement("select"); select.setAttribute("aria-label", "Выбрать изображение из медиатеки");
    const placeholder = document.createElement("option"); placeholder.value = ""; placeholder.textContent = "Выберите изображение из медиатеки"; select.append(placeholder);
    const attached = new Set(refs.map(ref => ref.asset_id));
    mediaItems.filter(item => String(item.file_type || "").toLowerCase().startsWith("image/") && !attached.has(item.id)).forEach(item => {
      const option = document.createElement("option"); option.value = item.id; option.textContent = item.file_name || "Изображение"; select.append(option);
    });
    const attach = button("＋ Прикрепить", async () => {
      if (!select.value) return say("Сначала выберите изображение из медиатеки.", true);
      attach.disabled = true;
      try { await request("/api/characters/" + character.id + "/references/" + select.value, { method: "POST" }); await refresh(); say("Референс прикреплён к персонажу."); }
      catch (error) { say(error.message, true); attach.disabled = !select.value; }
    });
    select.addEventListener("change", () => { attach.disabled = !select.value; });
    attach.disabled = !select.value;

    const uploadInput = document.createElement("input");
    uploadInput.type = "file";
    uploadInput.accept = "image/png,image/jpeg,image/webp,image/gif";
    uploadInput.hidden = true;
    uploadInput.setAttribute("aria-label", "Загрузить изображение-референс");
    const uploadButton = button("↑ Загрузить с устройства", () => uploadInput.click());
    uploadInput.addEventListener("change", async () => {
      const file = uploadInput.files?.[0];
      uploadInput.value = "";
      if (!file) return;
      if (!/^image\\/(png|jpeg|webp|gif)$/i.test(file.type)) return say("Поддерживаются PNG, JPEG, WEBP и GIF.", true);
      if (file.size > 100 * 1024 * 1024) return say("Файл больше лимита 100 МБ.", true);
      uploadButton.disabled = true;
      attach.disabled = true;
      say("Загружаем изображение в приватную медиатеку…");
      try {
        const body = new FormData();
        body.append("file", file, file.name);
        const response = await fetch(apiBase() + "/api/media/upload", {
          method: "POST",
          headers: {
            Authorization: "Bearer " + session.access_token,
            "Idempotency-Key": "character-reference-" + (crypto.randomUUID ? crypto.randomUUID() : Date.now() + "-" + file.size)
          },
          body
        });
        const uploaded = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(uploaded.detail || "Не удалось загрузить изображение (" + response.status + ").");
        if (!uploaded.id) throw new Error("Сервер сохранил файл, но не вернул его ID. Обновите библиотеку и попробуйте прикрепить файл из списка.");
        await request("/api/characters/" + character.id + "/references/" + encodeURIComponent(uploaded.id), { method: "POST" });
        await refresh();
        say("Изображение загружено и прикреплено к «" + character.name + "».");
      } catch (error) {
        await refresh().catch(() => {});
        say(error.message, true);
      } finally {
        uploadButton.disabled = false;
      }
    });
    if (select.options.length === 1) select.disabled = true;
    picker.append(select, attach, uploadButton, uploadInput);
    referenceArea.append(picker); card.append(referenceArea);
    const actions = document.createElement("div"); actions.className = "character-card-actions";
    actions.append(
      button("Изменить", () => openForm(character)),
      button(character.is_archived ? "Вернуть из архива" : "В архив", async () => {
        try { await request("/api/characters/" + character.id, { method: "PATCH", body: JSON.stringify({ is_archived: !character.is_archived }) }); await render(); say("Статус персонажа обновлён."); }
        catch (error) { say(error.message, true); }
      }),
      button("Удалить", async () => {
        if (!window.confirm("Удалить персонажа «" + character.name + "»? Прикреплённые файлы в медиатеке не удаляются.")) return;
        try { await request("/api/characters/" + character.id, { method: "DELETE" }); await render(); say("Персонаж удалён. Файлы медиатеки сохранены."); }
        catch (error) { say(error.message, true); }
      }, "character-delete")
    );
    card.append(actions); return card;
  };
  const render = async () => {
    if (busy) return;
    busy = true; clearPreviews(); grid.replaceChildren();
    try {
      const showArchived = byId("characterShowArchived").checked;
      const visible = characters.filter(item => showArchived || !item.is_archived);
      if (!visible.length) grid.append(emptyState(showArchived ? "Персонажей пока нет" : "Активных персонажей пока нет", "Создайте героя или включите показ архива."));
      for (const character of visible) grid.append(await renderCard(character));
    } finally { busy = false; }
  };
  const refresh = async () => {
    if (!session) { characters = []; mediaItems = []; clearPreviews(); grid.replaceChildren(emptyState("Войдите в аккаунт", "Библиотека персонажей приватная и доступна только после входа.")); say("Войдите в аккаунт, чтобы открыть личную библиотеку.", true); return; }
    say("Загружаем персонажей и приватную медиатеку…");
    try {
      const [items, media] = await Promise.all([request("/api/characters?limit=100"), request("/api/media?limit=100")]);
      characters = Array.isArray(items) ? items : [];
      mediaItems = Array.isArray(media?.items) ? media.items : [];
      await render();
      say("Загружено персонажей: " + characters.length + ". Приватные изображения можно прикреплять из медиатеки.");
    } catch (error) { say(error.message, true); grid.replaceChildren(emptyState("Не удалось загрузить библиотеку", error.message)); }
  };

  byId("characterNewButton").addEventListener("click", () => openForm(null));
  byId("characterCancel").addEventListener("click", () => { form.hidden = true; editingId = null; });
  byId("characterShowArchived").addEventListener("change", render);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (saveButton.disabled) return;
    const name = byId("characterName").value.trim();
    if (!name) return say("Укажите имя персонажа.", true);
    saveButton.disabled = true;
    try {
      const payload = { name, description: byId("characterDescription").value.trim(), appearance_notes: byId("characterAppearance").value.trim() };
      if (editingId) await request("/api/characters/" + editingId, { method: "PATCH", body: JSON.stringify(payload) });
      else await request("/api/characters", { method: "POST", body: JSON.stringify(payload) });
      form.hidden = true; editingId = null; await refresh(); say("Персонаж сохранён в вашей приватной библиотеке.");
    } catch (error) { say(error.message, true); }
    finally { saveButton.disabled = false; }
  });
  if (client) {
    client.auth.getSession().then(({ data }) => { session = data?.session || null; refresh(); });
    client.auth.onAuthStateChange((_event, next) => { session = next || null; refresh(); });
  } else {
    grid.replaceChildren(emptyState("Авторизация недоступна", "Проверьте подключение Supabase Auth."));
    say("Не удалось подключить авторизацию Supabase.", true);
  }
  window.addEventListener("beforeunload", clearPreviews);
})();