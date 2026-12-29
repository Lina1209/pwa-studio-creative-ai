(() => {
  const $ = id => document.getElementById(id);
  const form = $("imageGenerationForm");
  if (!form) return;
  const feedback = $("imageGenerationFeedback");
  const wallet = $("imageCreditWallet");
  const submit = $("imageGenerationSubmit");
  const preview = $("imageGenerationPreview");
  const prompt = $("imageGenerationPrompt");
  const characterSelect = $("imageGenerationCharacter");
  const characterHint = $("imageGenerationCharacterHint");
  let session = null, previewUrl = null, characterOptions = [], characterLoadToken = 0, ownerCreditExempt = false;
  const apiBase = () => (localStorage.getItem("pwa-studio-api-url") || "https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/, "");
  const say = (message, error = false) => { feedback.textContent = message; feedback.dataset.state = error ? "error" : "info"; };
  const authHeaders = () => session?.access_token ? { Authorization: "Bearer " + session.access_token } : {};
  const request = async (path, body) => {
    if (!session?.access_token) throw new Error("Войдите в аккаунт, чтобы создавать изображения.");
    const response = await fetch(apiBase() + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(body)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Ошибка API (" + response.status + ").");
    return data;
  };
  const get = async path => {
    if (!session?.access_token) throw new Error("Войдите в аккаунт.");
    const response = await fetch(apiBase() + path, { headers: authHeaders() });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Ошибка API (" + response.status + ").");
    return data;
  };
  const loadWallet = async () => {
    if (!wallet) return;
    if (!session?.access_token) { wallet.textContent = "Баланс кредитов: войдите в аккаунт."; return; }
    try {
      if (ownerCreditExempt) {
        wallet.textContent = "Для владельца внутренние кредиты не применяются. Расходы Gemini оплачиваются по тарифу провайдера.";
        return;
      }
      const balance = await get("/api/credits/balance");
      wallet.textContent = "Ваш баланс: " + Number(balance.available_credits || 0) +
        " кредитов доступно · " + Number(balance.reserved_credits || 0) + " зарезервировано.";
    } catch (error) {
      wallet.textContent = "Не удалось загрузить баланс кредитов: " + error.message;
    }
  };
  const loadCharacters = async () => {
    const token = ++characterLoadToken;
    characterOptions = [];
    characterSelect.replaceChildren(new Option("Без референса персонажа", ""));
    characterSelect.disabled = true;
    if (!session?.access_token) { characterHint.textContent = "Войдите в аккаунт, чтобы использовать сохранённых персонажей."; return; }
    try {
      const characters = await get("/api/characters?limit=100");
      const active = (Array.isArray(characters) ? characters : []).filter(item => !item.is_archived);
      for (const character of active) {
        const refs = await get("/api/characters/" + encodeURIComponent(character.id) + "/references");
        const images = (Array.isArray(refs) ? refs : []).filter(ref => /^image\/(png|jpeg|webp)$/i.test(ref.file_type || ""));
        if (images.length) characterOptions.push({ character, reference: images[0] });
      }
      if (token !== characterLoadToken) return;
      for (const item of characterOptions) {
        const option = new Option(item.character.name + " · " + (item.reference.file_name || "референс"), item.character.id);
        characterSelect.add(option);
      }
      characterSelect.disabled = false;
      characterHint.textContent = characterOptions.length
        ? "Используется первый прикреплённый референс выбранного персонажа. Файл останется приватным."
        : "Пока нет персонажей с изображениями-референсами. Добавьте изображение в Библиотеке персонажей.";
      const handoff = window.PWAMovieGeneratorHandoff?.read(session?.user?.id);
      if (handoff && characterOptions.some(item => item.character.id === handoff.characterId && handoff.referenceAssetIds.includes(item.reference.asset_id))) {
        characterSelect.value = handoff.characterId;
        characterHint.textContent = "✓ Персонаж из Миникиностудии выбран. Его приватный референс будет использован после подтверждения стоимости.";
      }
    } catch (error) {
      if (token === characterLoadToken) characterHint.textContent = "Не удалось загрузить персонажей: " + error.message;
    }
  };
  const readReference = async item => {
    const response = await fetch(apiBase() + "/api/media/" + encodeURIComponent(item.reference.asset_id) + "/preview", { headers: authHeaders() });
    if (!response.ok) throw new Error("Не удалось прочитать приватный референс выбранного персонажа.");
    const blob = await response.blob();
    const mime = (item.reference.file_type || blob.type || "").toLowerCase();
    if (!["image/png", "image/jpeg", "image/webp"].includes(mime)) throw new Error("Референс должен быть PNG, JPEG или WebP.");
    if (blob.size > 5 * 1024 * 1024) throw new Error("Референс выбранного персонажа больше 5 МиБ.");
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("Не удалось прочитать изображение-референс."));
      reader.readAsDataURL(blob);
    });
    return { reference_image_base64: dataUrl.split(",")[1], reference_image_mime: mime };
  };
  const updateSession = next => {
    session = next || null;
    ownerCreditExempt = false;
    submit.disabled = !session;
    if (!session) say("Войдите в аккаунт. Генерация доступна только авторизованным пользователям.");
    else say("Опишите изображение и получите предварительную оценку стоимости.");
    loadCharacters();
    loadWallet();
  };
  const cfg = window.PWA_SUPABASE_CONFIG || {};
  const client = window.supabase && cfg.url && cfg.publishableKey ? window.supabase.createClient(cfg.url, cfg.publishableKey) : null;
  if (client) {
    client.auth.getSession().then(({ data }) => updateSession(data?.session));
    client.auth.onAuthStateChange((_event, next) => updateSession(next));
  } else {
    updateSession(null);
    say("Не удалось подключить авторизацию Supabase.", true);
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const text = prompt.value.trim();
    if (text.length < 10) return say("Добавьте описание минимум из 10 символов.", true);
    submit.disabled = true;
    try {
      const selected = characterOptions.find(item => item.character.id === characterSelect.value);
      const reference = selected ? await readReference(selected) : {};
      say(selected ? "Подготавливаем приватный референс персонажа и оцениваем стоимость…" : "Считаем предварительную стоимость…");
      const payload = {
        prompt: text,
        aspect_ratio: $("imageGenerationRatio").value,
        image_size: $("imageGenerationSize").value,
        ...reference
      };
      const estimate = await request("/api/generation/image/estimate", payload);
      const price = Number(estimate.estimated_cost_usd || 0).toFixed(3);
      const credits = Number(estimate.estimated_credits || 0);
      const available = Number(estimate.available_credits || 0);
      ownerCreditExempt = estimate.owner_credit_exempt === true;
      if (ownerCreditExempt && wallet) loadWallet();
      const costLabel = ownerCreditExempt
        ? "без внутренних кредитов · расход Gemini примерно $" + price
        : credits + " кредитов · примерно $" + price;
      if (!ownerCreditExempt && !estimate.credits_sufficient) {
        say("Стоимость: " + costLabel + ". На балансе " + available + " кредитов — не хватает " +
          Math.max(0, credits - available) + ". Генерация не запускалась, списания нет.", true);
        return;
      }
      if (!estimate.can_generate) {
        say("Стоимость: " + costLabel + ". Генерация пока недоступна: проверьте серверный тариф Gemini и настройки подключения. Никакого списания не было.", true);
        return;
      }
      const who = selected ? " с референсом персонажа «" + selected.character.name + "»" : "";
      const confirmationCost = ownerCreditExempt
        ? "Внутренние кредиты владельца не списываются. Расходы провайдера Gemini сохраняются. " + costLabel
        : costLabel;
      if (!window.confirm("Предварительная стоимость: " + confirmationCost + who + ". Запустить генерацию? Возможна оплата провайдеру Gemini.")) {
        say("Оценка сохранена на 10 минут. Генерация не запускалась и оплата не производилась.");
        return;
      }
      say("Генерируем изображение и сохраняем его в вашу приватную медиатеку…");
      const handoff = window.PWAMovieGeneratorHandoff?.read(session?.user?.id);
      const projectLink = handoff && selected?.character?.id === handoff.characterId
        ? { project_id: handoff.projectId } : {};
      const result = await request("/api/generation/image", {
        ...payload, ...projectLink, quote_id: estimate.quote_id, confirm_provider_charge: true
      });
      // The backend has completed and charged the generation. Refresh the
      // wallet before attempting preview so a preview/network failure cannot
      // leave the displayed balance stale or imply that generation failed.
      await loadWallet();
      const charged = Number(result.credits_charged ?? credits);
      const chargeLabel = result.owner_credit_exempt === true
        ? "Внутренние кредиты не списывались."
        : "Списано " + charged + " кредитов.";
      try {
        const imageResponse = await fetch(apiBase() + "/api/media/" + encodeURIComponent(result.asset_id) + "/preview", { headers: authHeaders() });
        if (!imageResponse.ok) throw new Error("preview_unavailable");
        const blob = await imageResponse.blob();
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = URL.createObjectURL(blob);
        preview.src = previewUrl;
        preview.hidden = false;
        say("Готово! " + chargeLabel +
          " Изображение сохранено в приватной медиатеке. Задание: " + result.job_id);
      } catch (previewError) {
        say("Генерация завершена! " + chargeLabel +
          " Изображение сохранено в приватной медиатеке, но предпросмотр не загрузился. Откройте раздел «Медиатека». Задание: " + result.job_id, true);
      }
    } catch (error) {
      say(error.message || "Не удалось выполнить генерацию.", true);
    } finally {
      submit.disabled = !session;
    }
  });
  window.addEventListener("beforeunload", () => { if (previewUrl) URL.revokeObjectURL(previewUrl); });
})();