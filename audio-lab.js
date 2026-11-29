(() => {
  "use strict";
  const $ = (selector) => document.querySelector(selector);
  const tabs = [...document.querySelectorAll("[data-audio-tab]")];
  const panels = [...document.querySelectorAll("[data-audio-panel]")];
  const activateTab = (name) => {
    tabs.forEach((tab) => {
      const active = tab.dataset.audioTab === name;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
    });
    panels.forEach((panel) => {
      const active = panel.dataset.audioPanel === name;
      panel.hidden = !active;
      panel.classList.toggle("active", active);
    });
  };
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => activateTab(tab.dataset.audioTab));
    tab.addEventListener("keydown", (event) => {
      if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 :
        (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      tabs[next].focus();
      activateTab(tabs[next].dataset.audioTab);
    });
  });
  document.querySelectorAll("[data-audio-tab-go]").forEach((button) => {
    button.addEventListener("click", () => {
      activateTab(button.dataset.audioTabGo);
      $("#audio-tab-" + button.dataset.audioTabGo)?.scrollIntoView({behavior:"smooth",block:"nearest"});
    });
  });
  document.querySelectorAll(".audio-chip").forEach((chip) => {
    chip.addEventListener("click", () => chip.classList.toggle("active"));
  });
  const speechText = $("#audioSpeechText");
  const speechCount = $("#audioSpeechCount");
  if (speechText && speechCount) {
    speechCount.textContent = speechText.value.length + " / 5000";
  }
  speechText?.addEventListener("input", () => {
    speechCount.textContent = speechText.value.length + " / 5000";
  });

  // Quote-first Gemini TTS flow. No provider request is sent until the user
  // explicitly confirms the displayed estimate and presses Generate.
  const speechVoice = $("#audioSpeechVoice");
  const speechLanguage = $("#audioSpeechLanguage");
  const speechStyle = $("#audioSpeechStyle");
  const estimateSpeechButton = $("#estimateSpeechCost");
  const generateSpeechButton = $("#generateSpeechNow");
  const speechConsent = $("#confirmSpeechCharge");
  const speechQuoteBox = $("#speechQuote");
  const speechStatus = $("#speechGenerationStatus");
  const speechResultCard = $("#speechResultCard");
  const speechResultPlayer = $("#speechResultPlayer");
  const speechResultMeta = $("#speechResultMeta");
  const speechDownloadLink = $("#speechDownloadLink");
  let activeSpeechQuote = null;

  const speechPayload = () => ({
    text: speechText?.value.trim() || "",
    voice: speechVoice?.value || "Kore",
    language_code: speechLanguage?.value || "ru-RU",
    style: speechStyle?.value || "friendly, warm, clear Russian female narration"
  });
  const updateSpeechGenerateState = () => {
    if (generateSpeechButton) {
      generateSpeechButton.disabled = !activeSpeechQuote?.can_generate || !speechConsent?.checked;
    }
  };
  const invalidateSpeechQuote = () => {
    activeSpeechQuote = null;
    if (speechConsent) speechConsent.checked = false;
    updateSpeechGenerateState();
    if (speechQuoteBox) speechQuoteBox.textContent = "Параметры изменились. Рассчитайте стоимость заново.";
  };
  [speechText, speechVoice, speechLanguage, speechStyle].forEach((field) => {
    field?.addEventListener("input", invalidateSpeechQuote);
    field?.addEventListener("change", invalidateSpeechQuote);
  });
  speechConsent?.addEventListener("change", updateSpeechGenerateState);

  estimateSpeechButton?.addEventListener("click", async () => {
    const payload = speechPayload();
    if (!payload.text) {
      if (speechQuoteBox) speechQuoteBox.textContent = "Введите текст, который нужно озвучить.";
      return;
    }
    if (payload.text.length > 5000) {
      if (speechQuoteBox) speechQuoteBox.textContent = "Максимальная длина текста — 5000 символов.";
      return;
    }
    estimateSpeechButton.disabled = true;
    activeSpeechQuote = null;
    if (speechConsent) speechConsent.checked = false;
    updateSpeechGenerateState();
    if (speechQuoteBox) speechQuoteBox.textContent = "Рассчитываем примерную стоимость…";
    try {
      if (!window.PWAStudioAudioBridge?.estimateSpeech) {
        throw new Error("Связь с API озвучки пока не готова. Обновите страницу позже.");
      }
      const quote = await window.PWAStudioAudioBridge.estimateSpeech(payload);
      activeSpeechQuote = { ...quote, payload };
      const minCost = Number(quote.estimated_cost_min_usd || 0).toFixed(6);
      const maxCost = Number(quote.estimated_cost_max_usd || 0).toFixed(6);
      const minSeconds = Number(quote.estimated_duration_min_seconds || 0);
      const maxSeconds = Number(quote.estimated_duration_max_seconds || 0);
      const blockers = [];
      if (!quote.provider_configured) blockers.push("не задан серверный ключ Gemini");
      if (!quote.storage_configured) blockers.push("не настроено личное хранилище Supabase");
      if (!quote.provider_tier_configured) blockers.push("уровень проекта Google не выбран в настройках сервера");
      const readiness = quote.can_generate
        ? "Сервер готов. Для запуска отметьте согласие ниже."
        : "Пока нельзя запускать: " + blockers.join("; ") + ".";
      const isFreeTier = quote.pricing_tier === "Standard free tier";
      const isPaidTier = quote.pricing_tier === "Standard paid tier";
      const consentText = speechConsent?.closest("label")?.querySelector("span");
      if (consentText) {
        consentText.textContent = isFreeTier
          ? "Я подтверждаю отправку текста в Gemini. Бесплатный режим действует только в пределах квоты Free Tier; Google может использовать отправленные данные для улучшения продуктов."
          : isPaidTier
            ? "Я ознакомилась с оценкой и подтверждаю отправку текста в Gemini с возможной оплатой по тарифам моего API-проекта Google."
            : "Сначала необходимо проверить тариф проекта Google. До этого отправка текста и генерация отключены.";
      }
      if (speechQuoteBox) {
        if (isFreeTier) {
          speechQuoteBox.textContent = "Gemini Free Tier: $0.00 · бесплатная квота Google · длительность примерно " +
            minSeconds + "–" + maxSeconds + " сек. · " + quote.model + ". " + readiness +
            " Проверьте, что сам проект API в AI Studio действительно помечен Free Tier.";
        } else if (isPaidTier) {
          speechQuoteBox.textContent = "Оценка Gemini Standard Paid: $" + minCost + "–$" + maxCost +
            " · длительность примерно " + minSeconds + "–" + maxSeconds + " сек. · " +
            quote.model + ". " + readiness + " Фактическая сумма определяется Google и может отличаться.";
        } else {
          speechQuoteBox.textContent = quote.notice || ("Тариф Google не подтверждён. " + readiness);
        }
      }
      if (speechStatus) speechStatus.textContent = quote.can_generate
        ? (isFreeTier
          ? "Бесплатная оценка готова. После вашего согласия текст будет отправлен в Gemini."
          : "Оценка готова. Генерация начнётся только после вашего отдельного подтверждения.")
        : "Генерация пока выключена настройками сервера.";
      updateSpeechGenerateState();
    } catch (error) {
      activeSpeechQuote = null;
      if (speechQuoteBox) speechQuoteBox.textContent = error.message;
      updateSpeechGenerateState();
    } finally {
      estimateSpeechButton.disabled = false;
    }
  });

  generateSpeechButton?.addEventListener("click", async () => {
    if (!activeSpeechQuote?.can_generate || !speechConsent?.checked) return;
    const quote = activeSpeechQuote;
    generateSpeechButton.disabled = true;
    estimateSpeechButton.disabled = true;
    if (speechStatus) speechStatus.textContent = "Отправляем подтверждённый запрос Gemini и сохраняем WAV в личную медиатеку…";
    if (speechResultCard) speechResultCard.hidden = true;
    try {
      if (!window.PWAStudioAudioBridge?.generateSpeech) {
        throw new Error("Связь с API озвучки пока не готова. Обновите страницу позже.");
      }
      const result = await window.PWAStudioAudioBridge.generateSpeech({
        ...quote.payload,
        quote_id: quote.quote_id,
        confirm_provider_charge: true
      });
      if (!result.audio_url) throw new Error("Сервер не вернул ссылку на готовую озвучку.");
      if (speechResultPlayer) {
        speechResultPlayer.pause();
        speechResultPlayer.src = result.audio_url;
        speechResultPlayer.load();
      }
      if (speechDownloadLink) {
        speechDownloadLink.href = result.audio_url;
        speechDownloadLink.hidden = false;
      }
      if (speechResultMeta) {
        speechResultMeta.textContent = quote.payload.voice + " · " + quote.payload.language_code +
          " · " + quote.model + " · WAV";
      }
      if (speechResultCard) speechResultCard.hidden = false;
      if (speechStatus) speechStatus.textContent = "✓ Озвучка готова. Ссылка на прослушивание действует один час; файл сохранён в личной медиатеке.";
      if (speechQuoteBox) speechQuoteBox.textContent = "Этот расчёт использован. Для следующего варианта получите новую оценку.";
      activeSpeechQuote = null;
      if (speechConsent) speechConsent.checked = false;
    } catch (error) {
      if (speechStatus) speechStatus.textContent = "Не удалось завершить озвучку: " + error.message +
        " Получите новую оценку перед следующей попыткой.";
      activeSpeechQuote = null;
      if (speechConsent) speechConsent.checked = false;
    } finally {
      estimateSpeechButton.disabled = false;
      updateSpeechGenerateState();
    }
  });


  const recordStart = $("#audioRecordStart");
  const recordStop = $("#audioRecordStop");
  const recordStatus = $("#audioRecordStatus");
  const fileInput = $("#audioVoiceFile");
  const fileStatus = $("#audioFileStatus");
  const preview = $("#audioVoicePreview");
  const previewName = $("#audioPreviewName");
  const clearPreview = $("#audioClearPreview");
  let mediaRecorder = null;
  let mediaStream = null;
  let chunks = [];
  let previewUrl = null;

  const showPreview = (blob, name) => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    if (mixPreviewUrl) URL.revokeObjectURL(mixPreviewUrl);
    previewUrl = URL.createObjectURL(blob);
    preview.src = previewUrl;
    preview.hidden = false;
    previewName.textContent = name;
    clearPreview.disabled = false;
  };
  const clearAudio = () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    preview.pause();
    preview.removeAttribute("src");
    preview.load();
    preview.hidden = true;
    previewName.textContent = "Пока нет аудиозаписи";
    clearPreview.disabled = true;
    if (fileInput) fileInput.value = "";
    if (fileStatus) fileStatus.textContent = "Файл не выбран.";
  };
  clearPreview?.addEventListener("click", clearAudio);
  fileInput?.addEventListener("change", () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    if (!file.type.startsWith("audio/")) {
      fileStatus.textContent = "Выберите аудиофайл.";
      fileInput.value = "";
      return;
    }
    showPreview(file, file.name);
    fileStatus.textContent = "Файл выбран. Он не загружается на сервер.";
  });
  recordStart?.addEventListener("click", async () => {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      recordStatus.textContent = "Запись микрофона не поддерживается этим браузером. Можно загрузить аудиофайл.";
      return;
    }
    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({audio:true});
      chunks = [];
      mediaRecorder = new MediaRecorder(mediaStream);
      mediaRecorder.addEventListener("dataavailable", (event) => {
        if (event.data?.size) chunks.push(event.data);
      });
      mediaRecorder.addEventListener("stop", () => {
        const blob = new Blob(chunks, {type:mediaRecorder.mimeType || "audio/webm"});
        if (blob.size) showPreview(blob, "Запись с микрофона · локальный образец");
        recordStatus.textContent = blob.size ? "Запись готова для локального прослушивания. Она не отправлена на сервер." : "Не удалось получить аудиоданные. Попробуйте ещё раз.";
        mediaStream?.getTracks().forEach((track) => track.stop());
        mediaStream = null;
        recordStart.disabled = false;
        recordStop.disabled = true;
      });
      mediaRecorder.start();
      recordStart.disabled = true;
      recordStop.disabled = false;
      recordStatus.textContent = "Идёт запись. Нажмите «Остановить», когда закончите.";
    } catch (error) {
      recordStatus.textContent = error?.name === "NotAllowedError"
        ? "Доступ к микрофону не разрешён. Проверьте разрешения браузера."
        : "Не удалось начать запись. Проверьте подключение микрофона.";
      mediaStream?.getTracks().forEach((track) => track.stop());
      mediaStream = null;
    }
  });
  recordStop?.addEventListener("click", () => {
    if (mediaRecorder?.state === "recording") mediaRecorder.stop();
  });

  // Audio → Story: local audio preview + browser speech dictation + AI transformation of supplied transcript.
  const audioTabBar = document.querySelector(".audio-lab-tabs");
  const audioWorkspace = document.querySelector(".audio-lab-workspace");
  if (audioTabBar && audioWorkspace && !document.querySelector('[data-audio-tab="audio-story"]')) {
    const tab = document.createElement("button");
    tab.className = "audio-tab"; tab.type = "button"; tab.role = "tab";
    tab.id = "audio-tab-audio-story"; tab.setAttribute("aria-selected","false");
    tab.setAttribute("aria-controls","audio-panel-audio-story"); tab.dataset.audioTab = "audio-story";
    tab.innerHTML = "<span>✦</span> Аудио → История";
    audioTabBar.append(tab);
    const panel = document.createElement("div");
    panel.className = "audio-panel"; panel.id = "audio-panel-audio-story";
    panel.role = "tabpanel"; panel.setAttribute("aria-labelledby",tab.id);
    panel.dataset.audioPanel = "audio-story"; panel.hidden = true;
    panel.innerHTML = `
      <div class="audio-panel-intro"><div><div class="eyebrow">AUDIO TO CREATIVE</div><h3>Превратите звук в историю</h3><p>Загрузите запись, добавьте её расшифровку или надиктуйте текст — Studio AI поможет создать сценарий, рассказ или песню.</p></div><span class="audio-coming">Новый инструмент</span></div>
      <div class="audio-story-grid">
        <section class="audio-card-inner">
          <div class="audio-card-icon">🎧</div><h4>1. Добавьте аудио</h4>
          <label class="audio-upload-zone" for="audioStoryFile"><span>＋</span><b>Выбрать аудиофайл</b><small>MP3, WAV, M4A, OGG, WebM · до 25 МБ</small></label>
          <input class="audio-file-input" id="audioStoryFile" type="file" accept="audio/*">
          <p class="audio-live-status" id="audioStoryFileStatus" role="status">Файл остаётся на устройстве и пока используется только для прослушивания.</p>
          <audio id="audioStoryPreview" controls hidden></audio>
        </section>
        <section class="audio-card-inner">
          <div class="audio-card-icon">🗣</div><h4>2. Получите текст записи</h4>
          <p>Можно вставить уже распознанный текст или надиктовать речь с помощью распознавания браузера.</p>
          <div class="audio-record-controls"><button class="audio-record-button" id="audioStoryDictate" type="button">🎙 Начать диктовку</button><button class="audio-stop-button" id="audioStoryDictateStop" type="button" disabled>Остановить</button></div>
          <p class="audio-live-status" id="audioStoryDictateStatus" role="status">Распознавание речи работает через браузер, если он поддерживает эту функцию.</p>
        </section>
      </div>
      <div class="audio-form-card audio-story-form">
        <label for="audioStoryTranscript">Текст или описание аудио</label>
        <textarea id="audioStoryTranscript" rows="7" maxlength="12000" placeholder="Вставьте расшифровку речи, опишите мелодию и её настроение или напишите, о чём аудиозапись..."></textarea>
        <div class="audio-form-meta"><span id="audioStoryCount">0 / 12000</span><span>Текст отправится в Studio AI только после нажатия кнопки ниже.</span></div>
        <div class="audio-form-row">
          <label>Что создаём<select id="audioStoryOutput"><option value="movie">Сценарий фильма</option><option value="story">Рассказ</option><option value="lyrics">Текст песни</option></select></label>
          <label>Язык результата<select id="audioStoryLanguage"><option value="русский">Русский</option><option value="казахский">Казахский</option><option value="английский">Английский</option></select></label>
          <label>Тип исходника<select id="audioStorySource"><option value="речь / голосовая запись">Речь или голосовая запись</option><option value="песня / вокал">Песня или вокал</option><option value="инструментальная музыка">Инструментальная музыка</option><option value="свободная творческая идея">Другое / идея</option></select></label>
        </div>
        <div class="audio-record-controls"><button class="audio-record-button" id="audioStoryGenerate" type="button">✦ Создать с Studio AI</button><button class="audio-clear-button" id="audioStoryClear" type="button">Очистить текст</button></div>
        <p class="audio-live-status" id="audioStoryStatus" role="status" aria-live="polite">Важно: автоматическая расшифровка загруженного файла и анализ самой музыки пока не подключены. Для работы AI используйте распознанный текст или диктовку.</p>
      </div>
      <div class="audio-story-result" id="audioStoryResult" hidden>
        <div class="audio-panel-intro"><div><div class="eyebrow">STUDIO AI RESULT</div><h3>Ваш творческий материал</h3></div></div>
        <textarea id="audioStoryResultText" rows="12" readonly aria-label="Результат Studio AI"></textarea>
        <div class="audio-record-controls"><button class="audio-record-button" id="audioStoryCopy" type="button">⧉ Копировать</button><button class="audio-record-button" id="audioStoryToMovie" type="button">🎬 Отправить в Миникиностудию</button></div>
        <p class="audio-live-status" id="audioStoryResultStatus" role="status"></p>
      </div>`;
    audioWorkspace.append(panel);
    tab.addEventListener("click", () => {
      document.querySelectorAll("[data-audio-tab]").forEach(item => {
        const active = item.dataset.audioTab === "audio-story";
        item.classList.toggle("active", item === tab);
        item.setAttribute("aria-selected", String(item === tab));
      });
      document.querySelectorAll("[data-audio-panel]").forEach(item => {
        const active = item.dataset.audioPanel === "audio-story";
        item.hidden = !active; item.classList.toggle("active", active);
      });
    });
    const audioStoryStyle = document.createElement("style");
    audioStoryStyle.textContent = ".audio-story-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px;margin-bottom:14px}.audio-story-form{margin-top:14px}.audio-story-result{margin-top:16px;padding:18px;border:1px solid var(--line);border-radius:12px;background:#111020}.audio-story-result textarea{width:100%;padding:12px;border:1px solid var(--line);border-radius:9px;background:#0c0b18;color:#eee9fa;font:inherit;font-size:11px;line-height:1.6;resize:vertical}.audio-story-result[hidden]{display:none}.audio-story-grid audio{width:100%;margin-top:10px}@media(max-width:600px){.audio-story-grid{grid-template-columns:1fr}}";
    document.head.append(audioStoryStyle);
    const input = document.querySelector("#audioStoryFile");
    const fileStatus = document.querySelector("#audioStoryFileStatus");
    const preview = document.querySelector("#audioStoryPreview");
    const transcript = document.querySelector("#audioStoryTranscript");
    const count = document.querySelector("#audioStoryCount");
    const status = document.querySelector("#audioStoryStatus");
    const generate = document.querySelector("#audioStoryGenerate");
    const resultBox = document.querySelector("#audioStoryResult");
    const resultText = document.querySelector("#audioStoryResultText");
    let selectedFile = null, previewUrl = null, recognition = null, latestResult = "";
    input.addEventListener("change", () => {
      const file = input.files?.[0]; if (!file) return;
      if (!file.type.startsWith("audio/") || file.size > 25*1024*1024) {
        fileStatus.textContent = "Выберите аудиофайл размером до 25 МБ."; input.value = ""; selectedFile = null; return;
      }
      selectedFile = file;
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = URL.createObjectURL(file); preview.src = previewUrl; preview.hidden = false;
      fileStatus.textContent = "Выбран файл: " + file.name + ". Он не загружается на сервер.";
    });
    transcript.addEventListener("input",()=>count.textContent=transcript.value.length+" / 12000");
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const dictate = document.querySelector("#audioStoryDictate");
    const stop = document.querySelector("#audioStoryDictateStop");
    const dictateStatus = document.querySelector("#audioStoryDictateStatus");
    if (!SpeechRecognition) {
      dictate.disabled = true;
      dictateStatus.textContent = "В этом браузере нет встроенного распознавания речи. Можно вставить готовую расшифровку вручную.";
    } else {
      dictate.addEventListener("click",()=>{
        recognition = new SpeechRecognition(); recognition.lang = document.querySelector("#audioStoryLanguage").value==="казахский"?"kk-KZ":document.querySelector("#audioStoryLanguage").value==="английский"?"en-US":"ru-RU";
        recognition.continuous = true; recognition.interimResults = true;
        const base = transcript.value.trim(); let finalText = "";
        recognition.onresult = event => {
          let interim = "";
          for(let i=event.resultIndex;i<event.results.length;i++){const part=event.results[i][0].transcript;if(event.results[i].isFinal)finalText += part+" ";else interim += part;}
          transcript.value = [base,finalText,interim].filter(Boolean).join(base?" ":"");
          count.textContent=transcript.value.length+" / 12000";
        };
        recognition.onerror = event => dictateStatus.textContent = "Распознавание остановлено: "+event.error+".";
        recognition.onend = () => {dictate.disabled=false;stop.disabled=true;dictateStatus.textContent="Диктовка завершена. Проверьте распознанный текст и исправьте ошибки."};
        try{recognition.start();dictate.disabled=true;stop.disabled=false;dictateStatus.textContent="Слушаю речь… Говорите в микрофон."}catch(error){dictateStatus.textContent="Не удалось запустить микрофон: "+error.message}
      });
      stop.addEventListener("click",()=>{if(recognition)recognition.stop()});
    }
    document.querySelector("#audioStoryClear").addEventListener("click",()=>{transcript.value="";count.textContent="0 / 12000";resultBox.hidden=true;latestResult="";});
    generate.addEventListener("click",async()=>{
      if(!transcript.value.trim()){status.textContent="Сначала добавьте расшифровку или описание аудио.";transcript.focus();return;}
      if(!window.PWAStudioAudioBridge){status.textContent="Модуль студии ещё загружается. Обновите страницу через минуту.";return;}
      generate.disabled=true;status.textContent="Studio AI создаёт материал…";
      try{
        latestResult=await window.PWAStudioAudioBridge.generate({transcript:transcript.value,outputType:document.querySelector("#audioStoryOutput").value,language:document.querySelector("#audioStoryLanguage").value,sourceKind:document.querySelector("#audioStorySource").value,fileName:selectedFile?.name||""});
        resultText.value=latestResult;resultBox.hidden=false;status.textContent="✓ Материал создан. Проверьте его перед сохранением.";
        resultBox.scrollIntoView({behavior:"smooth",block:"start"});
      }catch(error){status.textContent="Не удалось создать материал: "+error.message}
      finally{generate.disabled=false;}
    });
    document.querySelector("#audioStoryCopy").addEventListener("click",async()=>{
      try{await navigator.clipboard.writeText(latestResult);document.querySelector("#audioStoryResultStatus").textContent="Скопировано ✓";}
      catch{resultText.focus();resultText.select();document.querySelector("#audioStoryResultStatus").textContent="Выделите текст и скопируйте вручную."}
    });
    document.querySelector("#audioStoryToMovie").addEventListener("click",()=>{
      try{
        const heading=latestResult.match(/^\s*[#*]*\s*[«"]?([^\n»"]{3,90})[»"]?/m);
        const title=(heading?.[1]||"История из аудио").replace(/[#*]/g,"").trim();
        const created=window.PWAStudioAudioBridge.createMovie({title,story:latestResult,sourceLabel:selectedFile?.name||"Аудио → История"});
        document.querySelector("#audioStoryResultStatus").textContent="✓ Проект «"+created.name+"» создан и открыт в Миникиностудии.";
      }catch(error){document.querySelector("#audioStoryResultStatus").textContent="Не удалось перенести проект: "+error.message}
    });
  }

  // Local multitrack mixer: decode, gain-stage, render and export PCM WAV without uploading source files.
  let mixPreviewUrl = null;
  const mixStatus = $("#mixStatus");
  const mixRenderButton = $("#mixRenderButton");
  const mixTracks = [
    {key:"Voice", file:"#mixVoiceFile", volume:"#mixVoiceVolume", mute:"#mixVoiceMute", output:"#mixVoiceVolumeValue"},
    {key:"Music", file:"#mixMusicFile", volume:"#mixMusicVolume", mute:"#mixMusicMute", output:"#mixMusicVolumeValue"},
    {key:"Effects", file:"#mixEffectsFile", volume:"#mixEffectsVolume", mute:"#mixEffectsMute", output:"#mixEffectsVolumeValue"}
  ];
  mixTracks.forEach(track => {
    $(track.volume)?.addEventListener("input", () => {
      const output = $(track.output);
      if (output) output.textContent = $(track.volume).value + "%";
    });
  });
  const encodeWav = (audioBuffer) => {
    const channels = Math.min(2, audioBuffer.numberOfChannels);
    const frames = audioBuffer.length;
    const bytesPerSample = 2;
    const dataSize = frames * channels * bytesPerSample;
    const buffer = new ArrayBuffer(44 + dataSize);
    const view = new DataView(buffer);
    const writeText = (offset, value) => {
      for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
    };
    writeText(0, "RIFF"); view.setUint32(4, 36 + dataSize, true);
    writeText(8, "WAVE"); writeText(12, "fmt "); view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); view.setUint16(22, channels, true);
    view.setUint32(24, audioBuffer.sampleRate, true);
    view.setUint32(28, audioBuffer.sampleRate * channels * bytesPerSample, true);
    view.setUint16(32, channels * bytesPerSample, true); view.setUint16(34, 16, true);
    writeText(36, "data"); view.setUint32(40, dataSize, true);
    const channelData = Array.from({length:channels}, (_, i) => audioBuffer.getChannelData(i));
    let offset = 44;
    for (let frame = 0; frame < frames; frame++) {
      for (let channel = 0; channel < channels; channel++) {
        const sample = Math.max(-1, Math.min(1, channelData[channel][frame]));
        view.setInt16(offset, sample < 0 ? sample * 32768 : sample * 32767, true);
        offset += 2;
      }
    }
    return new Blob([buffer], {type:"audio/wav"});
  };
  mixRenderButton?.addEventListener("click", async () => {
    const selected = mixTracks.map(track => ({...track, file:$(track.file)?.files?.[0]})).filter(track => track.file);
    if (!selected.length) { if (mixStatus) mixStatus.textContent = "Сначала добавьте хотя бы одну аудиодорожку."; return; }
    if (selected.some(item => item.file.size > 30 * 1024 * 1024) ||
        selected.reduce((sum, item) => sum + item.file.size, 0) > 50 * 1024 * 1024) {
      if (mixStatus) mixStatus.textContent = "Для защиты памяти телефона выберите файлы до 30 МБ каждый и не более 50 МБ суммарно.";
      return;
    }
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    const OfflineContextClass = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    if (!AudioContextClass || !OfflineContextClass) {
      if (mixStatus) mixStatus.textContent = "Этот браузер не поддерживает локальное микширование. Попробуйте Chrome или другой современный браузер.";
      return;
    }
    mixRenderButton.disabled = true;
    if (mixStatus) mixStatus.textContent = "Читаем и подготавливаем аудиодорожки…";
    let decodeContext;
    try {
      decodeContext = new AudioContextClass();
      const decoded = [];
      for (const track of selected) {
        const bytes = await track.file.arrayBuffer();
        const audio = await decodeContext.decodeAudioData(bytes.slice(0));
        decoded.push({track, audio});
      }
      const duration = Math.max(...decoded.map(item => item.audio.duration));
      if (duration > 180) throw new Error("Audio mix duration exceeds three minutes.");
      const sampleRate = Number($("#mixSampleRate")?.value || 44100);
      const frameCount = Math.ceil(duration * sampleRate);
      const offline = new OfflineContextClass(2, frameCount, sampleRate);
      const compressor = offline.createDynamicsCompressor();
      compressor.threshold.value = -1;
      compressor.knee.value = 0;
      compressor.ratio.value = 12;
      compressor.attack.value = 0.003;
      compressor.release.value = 0.22;
      compressor.connect(offline.destination);
      decoded.forEach(({track, audio}) => {
        const source = offline.createBufferSource();
        source.buffer = audio;
        const gain = offline.createGain();
        gain.gain.value = $(track.mute)?.checked ? 0 : Number($(track.volume)?.value || 100) / 100;
        source.connect(gain);
        gain.connect(compressor);
        source.start(0);
      });
      if (mixStatus) mixStatus.textContent = "Сводим " + decoded.length + " дорожки…";
      const rendered = await offline.startRendering();
      const wav = encodeWav(rendered);
      if (mixPreviewUrl) URL.revokeObjectURL(mixPreviewUrl);
      mixPreviewUrl = URL.createObjectURL(wav);
      const player = $("#mixResultPlayer");
      const download = $("#mixDownloadLink");
      const card = $("#mixResultCard");
      if (player) { player.src = mixPreviewUrl; player.load(); }
      if (download) download.href = mixPreviewUrl;
      if (card) card.hidden = false;
      const meta = $("#mixResultMeta");
      if (meta) meta.textContent = "WAV · 16-bit PCM · " + sampleRate / 1000 + " кГц · " + Math.round(wav.size / 1024) + " КБ · " + Math.floor(duration / 60) + ":" + String(Math.floor(duration % 60)).padStart(2,"0");
      if (mixStatus) mixStatus.textContent = "✓ Микс готов. Исходные файлы остались на устройстве; экспорт создан локально.";
    } catch (error) {
      if (mixStatus) mixStatus.textContent = "Не удалось собрать микс. Проверьте формат файлов и свободную память устройства.";
    } finally {
      if (decodeContext) decodeContext.close().catch(() => {});
      mixRenderButton.disabled = false;
    }
  });
  $("#mixClearButton")?.addEventListener("click", () => {
    mixTracks.forEach(track => {
      const file = $(track.file);
      if (file) file.value = "";
    });
    if (mixPreviewUrl) URL.revokeObjectURL(mixPreviewUrl);
    mixPreviewUrl = null;
    const player = $("#mixResultPlayer");
    if (player) { player.pause(); player.removeAttribute("src"); player.load(); }
    if ($("#mixResultCard")) $("#mixResultCard").hidden = true;
    if (mixStatus) mixStatus.textContent = "Дорожки очищены. Выберите новые аудиофайлы.";
  });

  window.addEventListener("beforeunload", () => {
    mediaStream?.getTracks().forEach((track) => track.stop());
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    if (mixPreviewUrl) URL.revokeObjectURL(mixPreviewUrl);
  });
})();