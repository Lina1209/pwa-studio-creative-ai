(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const form = $("#videoPrepareForm");
  if (!form) return;
  const characterSelect = $("#videoPrepareCharacter");\n  const referencesSelect = $("#videoPrepareReferences");
  const status = $("#videoPrepareStatus");
  const submit = $("#videoPrepareSubmit");
  const result = $("#videoPrepareResult");
  const realPerson = $("#videoUsesRealPerson");
  const likenessRow = $("#videoLikenessConsentRow");
  const setStatus = (message, error = false) => {
    status.textContent = message;
    status.dataset.state = error ? "error" : "ready";
  };
  realPerson.addEventListener("change", () => {
    likenessRow.hidden = !realPerson.checked;
    $("#videoLikenessConsent").required = realPerson.checked;
    if (!realPerson.checked) $("#videoLikenessConsent").checked = false;
  });
  const loadCharacters = async () => {
    if (!window.PWAStudioApi?.isAuthenticated()) return;
    try {
      const data = await window.PWAStudioApi.request("/api/characters?limit=100");
      const current = characterSelect.value;
      characterSelect.replaceChildren(new Option("Без выбранного персонажа", ""));
      (Array.isArray(data) ? data : []).filter(item => !item.is_archived).forEach(item => {
        characterSelect.add(new Option(item.name || "Персонаж", item.id));
      });
      if ([...characterSelect.options].some(option => option.value === current)) characterSelect.value = current;
    } catch (error) {
      setStatus("Не удалось загрузить библиотеку персонажей: " + error.message, true);
    }
  };
  const loadCharacterReferences = async characterId => {
    referencesSelect.disabled = true;
    referencesSelect.replaceChildren(new Option(characterId ? "Загружаем референсы…" : "Сначала выберите персонажа", ""));
    if (!characterId || !window.PWAStudioApi?.isAuthenticated()) return;
    try {
      const refs = await window.PWAStudioApi.request("/api/characters/" + encodeURIComponent(characterId) + "/references");
      referencesSelect.replaceChildren();
      if (!Array.isArray(refs) || !refs.length) {
        referencesSelect.add(new Option("У персонажа пока нет прикреплённых изображений", ""));
        return;
      }
      refs.forEach(ref => {
        const label = [ref.file_name || "Изображение", ref.file_type || ""].filter(Boolean).join(" · ");
        referencesSelect.add(new Option(label, ref.asset_id));
      });
      referencesSelect.disabled = false;
    } catch (error) {
      referencesSelect.replaceChildren(new Option("Не удалось загрузить референсы", ""));
      setStatus("Не удалось загрузить референсы персонажа: " + error.message, true);
    }
  };
  characterSelect.addEventListener("change", () => loadCharacterReferences(characterSelect.value));
  form.addEventListener("submit", async event => {
    event.preventDefault();
    result.hidden = true;
    if (!window.PWAStudioApi?.isAuthenticated()) {
      setStatus("Сначала войдите в аккаунт. Подготовка доступна только авторизованным пользователям.", true);
      return;
    }
    const payload = {
      prompt: $("#videoPreparePrompt").value.trim(),
      storyboard: $("#videoPrepareStoryboard").value.trim() || null,
      aspect_ratio: $("#videoPrepareRatio").value,
      duration_seconds: Number($("#videoPrepareDuration").value),
      resolution: $("#videoPrepareResolution").value,
      character_id: characterSelect.value || null,\n      reference_asset_ids: [...referencesSelect.selectedOptions].map(option => option.value).filter(Boolean),
      rights_confirmed: $("#videoRightsConfirmed").checked,
      uses_real_person: realPerson.checked,
      likeness_consent_confirmed: $("#videoLikenessConsent").checked
    };
    if (payload.prompt.length < 10) {
      setStatus("Добавьте описание не короче 10 символов.", true);
      return;
    }
    if (payload.reference_asset_ids.length > 8) {\n      setStatus("Можно выбрать не более 8 референсов.", true);\n      return;\n    }\n    if (payload.reference_asset_ids.length && !payload.character_id) {\n      setStatus("Для референсов сначала выберите персонажа.", true);\n      return;\n    }\n    if (!payload.rights_confirmed || (payload.uses_real_person && !payload.likeness_consent_confirmed)) {
      setStatus("Подтвердите права и, если используется реальный человек, согласие на использование его образа.", true);
      return;
    }
    submit.disabled = true;
    submit.textContent = "Проверяем…";
    setStatus("Проверяем права на персонажа и параметры задания. Списание кредитов отключено.");
    try {
      const prepared = await window.PWAStudioApi.request("/api/generation/video/prepare", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      result.textContent = JSON.stringify(prepared, null, 2);
      result.hidden = false;
      setStatus("Задание проверено и подготовлено. Видео не запускалось, кредиты не списывались.");
    } catch (error) {
      setStatus(error.message || "Не удалось подготовить видеозадание.", true);
    } finally {
      submit.disabled = false;
      submit.textContent = "Проверить и подготовить задание";
    }
  });
  window.addEventListener("pwa-auth-ready", event => {\n    if (event.detail?.authenticated) { loadCharacters(); setStatus("Аккаунт подключён. Можно подготовить видеозадание без запуска генерации."); }\n    else { characterSelect.replaceChildren(new Option("Войдите, чтобы выбрать персонажа", "")); referencesSelect.replaceChildren(new Option("Сначала выберите персонажа", "")); referencesSelect.disabled = true; setStatus("Войдите в аккаунт, чтобы подготовить видеозадание."); }\n  });
  const timer = window.setInterval(() => {
    if (window.PWAStudioApi?.isAuthenticated()) {
      window.clearInterval(timer);
      loadCharacters();
      setStatus("Аккаунт подключён. Можно подготовить видеозадание без запуска генерации.");
    }
  }, 700);
  window.setTimeout(() => window.clearInterval(timer), 15000);
})();