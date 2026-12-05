(() => {
  "use strict";

  const init = () => {
    const form = document.getElementById("assistantForm");
    const input = document.getElementById("assistantInput");
    if (!form || !input || document.getElementById("katiSpeechControls")) return;

    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const style = document.createElement("style");
    style.textContent = ".kati-speech-controls{display:grid;gap:9px;margin:10px 0;padding:12px;border:1px solid rgba(170,140,255,.22);border-radius:12px;background:rgba(120,90,170,.07)}.kati-speech-disclosure,.kati-speech-preview{margin:0;color:var(--muted);font-size:12px;line-height:1.5}.kati-speech-actions{display:flex;gap:8px;flex-wrap:wrap}.kati-speech-actions button[hidden]{display:none}";
    document.head.appendChild(style);
    const controls = document.createElement("section");
    controls.id = "katiSpeechControls";
    controls.className = "kati-speech-controls";
    controls.setAttribute("aria-label", "Голосовой ввод для Кати");

    const disclosure = document.createElement("p");
    disclosure.className = "kati-speech-disclosure";
    disclosure.textContent = "Распознавание речи выполняет браузер. В зависимости от устройства и браузера аудио может обрабатываться внешним сервисом, не PWA Studio. Не произносите пароли и конфиденциальные данные.";

    const actions = document.createElement("div");
    actions.className = "kati-speech-actions";
    const start = document.createElement("button");
    start.type = "button";
    start.className = "secondary-button";
    start.textContent = "🎙 Говорить";
    start.disabled = !Recognition;
    const stop = document.createElement("button");
    stop.type = "button";
    stop.className = "secondary-button";
    stop.textContent = "■ Остановить";
    stop.hidden = true;
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "secondary-button";
    cancel.textContent = "✕ Отменить";
    cancel.hidden = true;
    actions.append(start, stop, cancel);

    const preview = document.createElement("p");
    preview.className = "kati-speech-preview";
    preview.setAttribute("aria-live", "polite");
    preview.textContent = Recognition ? "Микрофон выключен." : "Голосовой ввод не поддерживается этим браузером. Можно продолжать печатать.";
    controls.append(disclosure, actions, preview);
    form.insertAdjacentElement("beforebegin", controls);

    let recognition = null;
    let active = false;
    let discard = false;
    let finalText = "";
    let interimText = "";
    let stopWatchdog = null;
    let receivedResult = false;
    let speechEvents = [];
    let lastSpeechError = "";

    const setStatus = (message) => { preview.textContent = message; };
    const resetControls = () => {
      active = false;
      start.disabled = !Recognition || !!recognition;
      stop.hidden = true;
      cancel.hidden = true;
      start.textContent = "🎙 Говорить";
    };
    const stopAndDiscard = () => {
      if (!active || !recognition) return;
      discard = true;
      try { recognition.abort(); } catch (_) {}
      active = false;
      start.disabled = true;
      stop.hidden = true;
      cancel.hidden = true;
      start.textContent = "🎙 Говорить";
      finalText = "";
      interimText = "";
      setStatus("Голосовой ввод отменён. Текст не добавлен.");
    };
    const appendTranscript = (text) => {
      const clean = String(text || "").slice(0, 5000).trim();
      if (!clean) {
        setStatus("Речь не распознана. Попробуйте ещё раз или напечатайте сообщение.");
        return;
      }
      const existing = input.value.trim();
      input.value = (existing ? existing + " " : "") + clean;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
      setStatus("Текст добавлен в поле сообщения. Проверьте и отредактируйте его, затем нажмите «Отправить».");
    };

    start.addEventListener("click", () => {
      if (!Recognition || active || recognition) return;
      if (!window.isSecureContext && location.hostname !== "localhost") {
        setStatus("Для доступа к микрофону откройте студию через защищённое HTTPS-соединение.");
        return;
      }
      const accepted = window.confirm("Разрешить голосовой ввод? Браузерная служба распознавания может передавать аудио для обработки вне PWA Studio. Запись не сохраняется студией. Продолжить?");
      if (!accepted) {
        setStatus("Голосовой ввод не запущен.");
        return;
      }
      try {
        if ("speechSynthesis" in window) window.speechSynthesis.cancel();
        const session = new Recognition();
        recognition = session;
        session.lang = "ru-RU";
        session.continuous = false;
        session.interimResults = true;
        session.maxAlternatives = 1;
        finalText = "";
        interimText = "";
        discard = false;
        receivedResult = false;
        speechEvents = ["start() вызван"];
        lastSpeechError = "";
        active = true;
        start.disabled = true;
        start.textContent = "● Идёт распознавание";
        stop.hidden = false;
        cancel.hidden = false;
        setStatus("● Микрофон активен. Говорите; нажмите «Остановить», когда закончите.");
        session.onstart = () => { if (recognition === session) speechEvents.push("onstart"); };
        session.onaudiostart = () => { if (recognition === session) speechEvents.push("onaudiostart"); };
        session.onsoundstart = () => { if (recognition === session) speechEvents.push("onsoundstart"); };
        session.onspeechstart = () => { if (recognition === session) speechEvents.push("onspeechstart"); };
        session.onspeechend = () => { if (recognition === session) speechEvents.push("onspeechend"); };
        session.onaudioend = () => { if (recognition === session) speechEvents.push("onaudioend"); };
        session.onnomatch = () => { if (recognition === session) speechEvents.push("onnomatch"); };
        session.onresult = (event) => {
          speechEvents.push("onresult");
          if (recognition !== session || !active || discard) return;
          receivedResult = true;
          interimText = "";
          for (let i = event.resultIndex; i < event.results.length; i += 1) {
            const part = event.results[i][0]?.transcript || "";
            if (event.results[i].isFinal) finalText += part + " ";
            else interimText += part;
          }
          const visible = (finalText + interimText).trim().slice(0, 5000);
          setStatus("● Распознавание: " + (visible || "слушаю…"));
        };
        session.onerror = (event) => {
          if (recognition !== session) return;
          lastSpeechError = event.error || "unknown";
          speechEvents.push("onerror:" + lastSpeechError);
          if (stopWatchdog) { clearTimeout(stopWatchdog); stopWatchdog = null; }
          discard = true;
          finalText = "";
          interimText = "";
          const messages = {
            "not-allowed": "Доступ к микрофону запрещён. Разрешите его в настройках браузера или продолжайте печатать.",
            "service-not-allowed": "Служба распознавания недоступна или запрещена браузером.",
            "no-speech": "Речь не обнаружена. Попробуйте ещё раз.",
            "network": "Служба распознавания недоступна из-за ошибки сети.",
            "audio-capture": "Браузер не смог получить звук с микрофона.",
            "aborted": "Распознавание остановлено."
          };
          setStatus(messages[event.error] || "Не удалось распознать речь. Можно продолжать печатать.");
          // Keep the start control locked until this session's onend fires.
        };
        session.onend = () => {
          if (recognition !== session) return;
          speechEvents.push("onend");
          if (stopWatchdog) { clearTimeout(stopWatchdog); stopWatchdog = null; }
          const shouldDiscard = discard;
          const transcript = finalText.trim().slice(0, 5000);
          recognition = null;
          resetControls();
          finalText = "";
          interimText = "";
          if (!shouldDiscard && transcript) appendTranscript(transcript);
          else if (!shouldDiscard) setStatus("Речь не распознана. Попробуйте ещё раз или напечатайте сообщение.");
        };
        session.start();
      } catch (_) {
        recognition = null;
        resetControls();
        setStatus("Не удалось запустить микрофон. Проверьте разрешение браузера или напечатайте сообщение.");
      }
    });

    stop.addEventListener("click", () => {
      if (!active || !recognition) return;
      const session = recognition;
      setStatus("Останавливаю распознавание… Жду финальный результат браузера.");
      if (stopWatchdog) clearTimeout(stopWatchdog);
      stopWatchdog = setTimeout(() => {
        if (recognition !== session) return;
        try { session.abort(); } catch (_) {}
        recognition = null;
        active = false;
        resetControls();
        const diagnostic = receivedResult
          ? "Браузер передал результат, но не завершил сессию."
          : "Браузер не передал распознанный текст. Последовательность событий: " + (speechEvents.join(" → ") || "нет данных") + (lastSpeechError ? ". Ошибка службы: " + lastSpeechError : ". Ошибка службы не сообщена.");
        finalText = "";
        interimText = "";
        setStatus(diagnostic + " Попробуйте ещё раз в Google Chrome с включённым интернетом и разрешением микрофона.");
      }, 8000);
      try { recognition.stop(); } catch (_) {
        discard = true;
        try { recognition.abort(); } catch (_) {}
        setStatus("Не удалось корректно остановить распознавание. Отменяю текущую сессию.");
      }
    });
    cancel.addEventListener("click", stopAndDiscard);
    window.addEventListener("pwa-kati-stop-speech-input", stopAndDiscard);

    const stopForLeaving = () => stopAndDiscard();
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) stopForLeaving();
    });
    window.addEventListener("pagehide", stopForLeaving);
    window.addEventListener("pwa-auth-context-changed", stopForLeaving);
    document.addEventListener("click", (event) => {
      if (!(event.target instanceof Element)) return;
      const nav = event.target.closest("[data-view]");
      if (nav && nav.getAttribute("data-view") !== "assistant") stopForLeaving();
    });
    window.addEventListener("storage", (event) => {
      if (event.key && /supabase|auth-token/i.test(event.key)) stopForLeaving();
    });
    window.addEventListener("beforeunload", stopForLeaving);
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
