(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const form = $("#videoPrepareForm");
  if (!form) return;
  const characterSelect = $("#videoPrepareCharacter");
  const referencesSelect = $("#videoPrepareReferences");
  const status = $("#videoPrepareStatus");
  const submit = $("#videoPrepareSubmit");
  const result = $("#videoPrepareResult");
  const realPerson = $("#videoUsesRealPerson");
  const likenessRow = $("#videoLikenessConsentRow");
  let currentUserId = window.PWAStudioCurrentUserId || null;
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
      await applyMovieHandoff();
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
  const applyMovieHandoff = async () => {
    const handoff = window.PWAMovieGeneratorHandoff?.read(currentUserId);
    if (!handoff || ![...characterSelect.options].some(option => option.value === handoff.characterId)) return;
    characterSelect.value = handoff.characterId;
    await loadCharacterReferences(handoff.characterId);
    if (currentUserId !== handoff.ownerId) return;
    const wanted = new Set(handoff.referenceAssetIds);
    [...referencesSelect.options].forEach(option => { option.selected = wanted.has(option.value); });
    const applied = [...referencesSelect.selectedOptions].length;
    setStatus(applied
      ? "Персонаж и " + applied + " приватных референсов перенесены из Миникиностудии. Проверьте параметры и вручную нажмите «Проверить и подготовить задание»."
      : "Персонаж перенесён из Миникиностудии, но выбранные референсы больше недоступны. Выберите их вручную.", !applied && handoff.referenceAssetIds.length > 0);
  };
  characterSelect.addEventListener("change", () => loadCharacterReferences(characterSelect.value));
  form.addEventListener("submit", async event => {
    event.preventDefault();
    result.hidden = true;
    if (!window.PWAStudioApi?.isAuthenticated()) {
      setStatus("Сначала войдите в аккаунт. Подготовка доступна только авторизованным пользователям.", true);
      return;
    }
    const handoff = window.PWAMovieGeneratorHandoff?.read(currentUserId);
    const linkedProjectId = handoff && handoff.ownerId === currentUserId &&
      handoff.characterId === (characterSelect.value || null)
      ? handoff.projectId
      : null;
    const payload = {
      project_id: linkedProjectId,
      prompt: $("#videoPreparePrompt").value.trim(),
      storyboard: $("#videoPrepareStoryboard").value.trim() || null,
      aspect_ratio: $("#videoPrepareRatio").value,
      duration_seconds: Number($("#videoPrepareDuration").value),
      resolution: $("#videoPrepareResolution").value,
      character_id: characterSelect.value || null,
      reference_asset_ids: [...referencesSelect.selectedOptions].map(option => option.value).filter(Boolean),
      rights_confirmed: $("#videoRightsConfirmed").checked,
      uses_real_person: realPerson.checked,
      likeness_consent_confirmed: $("#videoLikenessConsent").checked
    };
    if (payload.prompt.length < 10) {
      setStatus("Добавьте описание не короче 10 символов.", true);
      return;
    }
    if (payload.reference_asset_ids.length > 8) {
      setStatus("Можно выбрать не более 8 референсов.", true);
      return;
    }
    if (payload.reference_asset_ids.length && !payload.character_id) {
      setStatus("Для референсов сначала выберите персонажа.", true);
      return;
    }
    if (!payload.rights_confirmed || (payload.uses_real_person && !payload.likeness_consent_confirmed)) {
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
  window.addEventListener("pwa-auth-ready", event => {
    currentUserId = event.detail?.userId || window.PWAStudioCurrentUserId || null;
    if (event.detail?.authenticated) { loadCharacters(); setStatus("Аккаунт подключён. Можно подготовить видеозадание без запуска генерации."); }
    else { characterSelect.replaceChildren(new Option("Войдите, чтобы выбрать персонажа", "")); referencesSelect.replaceChildren(new Option("Сначала выберите персонажа", "")); referencesSelect.disabled = true; setStatus("Войдите в аккаунт, чтобы подготовить видеозадание."); }
  });
  const timer = window.setInterval(() => {
    if (window.PWAStudioApi?.isAuthenticated()) {
      window.clearInterval(timer);
      loadCharacters();
      setStatus("Аккаунт подключён. Можно подготовить видеозадание без запуска генерации.");
    }
  }, 700);
  window.setTimeout(() => window.clearInterval(timer), 15000);
})();