(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const form = $("#videoPrepareForm");
  if (!form) return;
  const characterSelect = $("#videoPrepareCharacter");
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
      character_id: characterSelect.value || null,
      rights_confirmed: $("#videoRightsConfirmed").checked,
      uses_real_person: realPerson.checked,
      likeness_consent_confirmed: $("#videoLikenessConsent").checked
    };
    if (payload.prompt.length < 10) {
      setStatus("Добавьте описание не короче 10 символов.", true);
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
  window.addEventListener("pwa-auth-ready", event => {\n    if (event.detail?.authenticated) { loadCharacters(); setStatus("Аккаунт подключён. Можно подготовить видеозадание без запуска генерации."); }\n    else { characterSelect.replaceChildren(new Option("Войдите, чтобы выбрать персонажа", "")); setStatus("Войдите в аккаунт, чтобы подготовить видеозадание."); }\n  });
  const timer = window.setInterval(() => {
    if (window.PWAStudioApi?.isAuthenticated()) {
      window.clearInterval(timer);
      loadCharacters();
      setStatus("Аккаунт подключён. Можно подготовить видеозадание без запуска генерации.");
    }
  }, 700);
  window.setTimeout(() => window.clearInterval(timer), 15000);
})();