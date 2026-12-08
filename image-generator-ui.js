(() => {
  const $ = (id) => document.getElementById(id);
  const form = $("imageGenerationForm");
  if (!form) return;

  const feedback = $("imageGenerationFeedback");
  const submit = $("imageGenerationSubmit");
  const preview = $("imageGenerationPreview");
  const prompt = $("imageGenerationPrompt");
  let session = null;
  let quote = null;
  let previewUrl = null;
  const apiBase = () => (localStorage.getItem("pwa-studio-api-url") || "https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/, "");
  const say = (message, error = false) => {
    feedback.textContent = message;
    feedback.dataset.state = error ? "error" : "info";
  };
  const request = async (path, body) => {
    if (!session?.access_token) throw new Error("Войдите в аккаунт, чтобы создавать изображения.");
    const response = await fetch(apiBase() + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + session.access_token },
      body: JSON.stringify(body)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Ошибка API (" + response.status + ").");
    return data;
  };
  const updateSession = next => {
    session = next || null;
    submit.disabled = !session;
    if (!session) say("Войдите в аккаунт. Генерация доступна только авторизованным пользователям.");
    else say("Опишите изображение и получите предварительную оценку стоимости.");
  };
  const cfg = window.PWA_SUPABASE_CONFIG || {};
  const client = window.supabase && cfg.url && cfg.publishableKey
    ? window.supabase.createClient(cfg.url, cfg.publishableKey)
    : null;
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
    quote = null;
    try {
      say("Считаем предварительную стоимость…");
      const estimate = await request("/api/generation/image/estimate", {
        prompt: text,
        aspect_ratio: $("imageGenerationRatio").value,
        image_size: $("imageGenerationSize").value
      });
      quote = estimate;
      const price = Number(estimate.estimated_cost_usd || 0).toFixed(3);
      if (!estimate.can_generate) {
        say("Оценка: примерно $" + price + ". Генерация пока недоступна: серверный тариф Gemini не подтверждён или ключ не настроен. Никакого списания не было.");
        return;
      }
      const confirmed = window.confirm("Предварительная стоимость: около $" + price + ". Запустить генерацию? Возможна оплата провайдеру Gemini.");
      if (!confirmed) {
        say("Оценка сохранена на 10 минут. Генерация не запускалась и оплата не производилась.");
        return;
      }
      say("Генерируем изображение и сохраняем его в вашу приватную медиатеку…");
      const result = await request("/api/generation/image", {
        prompt: text,
        aspect_ratio: $("imageGenerationRatio").value,
        image_size: $("imageGenerationSize").value,
        quote_id: estimate.quote_id,
        confirm_provider_charge: true
      });
      const base = apiBase();
      const imageResponse = await fetch(base + "/api/media/" + encodeURIComponent(result.asset_id) + "/preview", {
        headers: { Authorization: "Bearer " + session.access_token }
      });
      if (!imageResponse.ok) throw new Error("Изображение сохранено, но предпросмотр пока недоступен. Откройте медиатеку.");
      const blob = await imageResponse.blob();
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = URL.createObjectURL(blob);
      preview.src = previewUrl;
      preview.hidden = false;
      say("Готово! Изображение сохранено в приватной медиатеке. Задание: " + result.generation_job_id);
    } catch (error) {
      say(error.message || "Не удалось выполнить генерацию.", true);
    } finally {
      submit.disabled = !session;
    }
  });
  window.addEventListener("beforeunload", () => { if (previewUrl) URL.revokeObjectURL(previewUrl); });
})();