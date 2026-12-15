(() => {
  "use strict";
  const root = document.getElementById("view-editor");
  if (!root) return;
  const inspector = root.querySelector("#editorInspector");
  const caption = root.querySelector("#editorPreviewCaption");
  const assets = root.querySelector("#editorAssetList");
  const preview = root.querySelector("#editorPreview");
  if (!inspector) return;
  const updateInspector = () => {
    const text = caption?.textContent?.trim();
    const hasPreview = preview?.querySelector("video, img, audio");
    if (!text || text === "Пока ничего не выбрано.") {
      inspector.innerHTML = '<span>✧</span><b>Рабочая область</b><p>Выберите материал в библиотеке для предпросмотра. Настройки проекта находятся над рабочей областью.</p>';
      return;
    }
    const safe = document.createElement("p");
    safe.textContent = text;
    inspector.replaceChildren();
    const icon = document.createElement("span"); icon.textContent = "▧";
    const title = document.createElement("b"); title.textContent = "Выбранный материал";
    inspector.append(icon, title, safe);
    if (hasPreview) {
      const note = document.createElement("p");
      note.textContent = "Предпросмотр открыт локально. Исходный файл не загружен на сервер.";
      inspector.append(note);
    }
  };
  if (caption) new MutationObserver(updateInspector).observe(caption, {childList:true,characterData:true,subtree:true});
  if (preview) new MutationObserver(updateInspector).observe(preview, {childList:true});
  root.addEventListener("click", event => {
    const button = event.target.closest("#editorAssetList button");
    if (button && button.textContent.trim() === "Просмотр") window.setTimeout(updateInspector, 0);
  });
  updateInspector();
})();
