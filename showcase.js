(() => {
  "use strict";
  const STORAGE_KEY = "pwa-studio-afisha-drafts-v1";
  const title = document.querySelector("#afishaTitle");
  const description = document.querySelector("#afishaDescription");
  const assetRef = document.querySelector("#afishaAssetRef");
  const saveButton = document.querySelector("#afishaSaveDraft");
  const status = document.querySelector("#afishaStatus");
  const list = document.querySelector("#afishaDraftList");
  if (!title || !description || !saveButton || !list) return;

  const readDrafts = () => {
    try {
      const value = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
      return Array.isArray(value) ? value.filter(item =>
        item && typeof item.id === "string" &&
        typeof item.title === "string" &&
        typeof item.description === "string"
      ).slice(0, 30) : [];
    } catch {
      return [];
    }
  };

  const writeDrafts = (drafts) => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(drafts.slice(0, 30)));
      return true;
    } catch {
      return false;
    }
  };

  const render = () => {
    const drafts = readDrafts();
    list.replaceChildren();
    if (!drafts.length) {
      const empty = document.createElement("div");
      empty.className = "media-library-empty";
      const icon = document.createElement("span");
      icon.textContent = "✦";
      const heading = document.createElement("b");
      heading.textContent = "Пока нет сохранённых черновиков";
      const note = document.createElement("small");
      note.textContent = "Создайте первую публикацию — она останется приватной.";
      empty.append(icon, heading, note);
      list.append(empty);
      return;
    }
    drafts.forEach((draft) => {
      const card = document.createElement("article");
      card.className = "afisha-draft-card";
      const heading = document.createElement("h3");
      heading.textContent = draft.title;
      const copy = document.createElement("p");
      copy.textContent = draft.description || "Без описания";
      const meta = document.createElement("small");
      meta.textContent = "Приватный черновик · " + new Date(draft.updatedAt).toLocaleString();
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary-button";
      remove.textContent = "Удалить черновик";
      remove.addEventListener("click", () => {
        const next = readDrafts().filter(item => item.id !== draft.id);
        if (writeDrafts(next)) {
          if (status) status.textContent = "Черновик удалён из этого браузера.";
          render();
        } else if (status) status.textContent = "Не удалось обновить локальное хранилище.";
      });
      card.append(heading, copy, meta, remove);
      list.append(card);
    });
  };

  saveButton.addEventListener("click", () => {
    const name = title.value.trim();
    if (!name) {
      title.focus();
      if (status) status.textContent = "Добавьте название работы.";
      return;
    }
    const drafts = readDrafts();
    const draft = {
      id: globalThis.crypto?.randomUUID?.() || String(Date.now()) + "-" + Math.random().toString(16).slice(2),
      title: name.slice(0, 140),
      description: description.value.trim().slice(0, 5000),
      assetRef: assetRef?.value.trim().slice(0, 80) || "",
      updatedAt: new Date().toISOString(),
      visibility: "private",
      state: "draft"
    };
    if (!writeDrafts([draft, ...drafts])) {
      if (status) status.textContent = "Не удалось сохранить черновик. Проверьте свободное место браузера.";
      return;
    }
    title.value = "";
    description.value = "";
    if (assetRef) assetRef.value = "";
    if (status) status.textContent = "✓ Черновик сохранён только в этом браузере. Публичная публикация пока отключена.";
    render();
  });

  render();
})();
