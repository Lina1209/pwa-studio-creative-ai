(() => {
  const form = document.querySelector("#assistantForm");
  const input = document.querySelector("#assistantInput");
  if (!form || !input || form.dataset.serverSpeechReady === "true") return;
  form.dataset.serverSpeechReady = "true";

  const MAX_BYTES = 1024 * 1024;
  const MAX_SECONDS = 30;
  const style = document.createElement("style");
  style.textContent = `
    .kati-speech-panel{display:grid;gap:8px;margin:12px 0;padding:12px;border:1px solid rgba(174,146,230,.24);border-radius:14px;background:rgba(35,28,55,.55)}
    .kati-speech-actions{display:flex;flex-wrap:wrap;gap:8px}
    .kati-speech-actions button{padding:9px 12px;border:1px solid rgba(190,165,240,.32);border-radius:10px;background:#29233d;color:#f5efff;font-size:13px}
    .kati-speech-actions button:disabled{opacity:.45}
    .kati-speech-status{margin:0;color:#c8bfd9;font-size:12px;line-height:1.45}
    .kati-speech-panel audio{width:100%;max-width:420px}
  `;
  document.head.append(style);

  const panel = document.createElement("section");
  panel.className = "kati-speech-panel";
  panel.setAttribute("aria-label", "Голосовой ввод Кати");
  panel.innerHTML = `
    <div class="kati-speech-actions">
      <button type="button" data-speech-start>🎙 Записать голос</button>
      <button type="button" data-speech-stop disabled>Остановить</button>
      <button type="button" data-speech-cancel disabled>Удалить запись</button>
      <button type="button" data-speech-send disabled>Проверить распознавание</button>
    </div>
    <audio data-speech-player controls hidden></audio>
    <p class="kati-speech-status" data-speech-status role="status" aria-live="polite">Запись запускается только после нажатия. Аудио останется на устройстве, пока вы отдельно не подтвердите отправку.</p>
  `;
  form.before(panel);

  const startButton = panel.querySelector("[data-speech-start]");
  const stopButton = panel.querySelector("[data-speech-stop]");
  const cancelButton = panel.querySelector("[data-speech-cancel]");
  const sendButton = panel.querySelector("[data-speech-send]");
  const status = panel.querySelector("[data-speech-status]");
  const player = panel.querySelector("[data-speech-player]");
  let recorder = null;
  let stream = null;
  let chunks = [];
  let recordingStartedAt = 0;
  let timer = null;
  let audioBlob = null;
  let audioDurationMs = null;
  let audioUrl = null;
  let busy = false;

  const setStatus = message => { status.textContent = message; };
  const releaseStream = () => {
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null;
  };
  const clearBlob = () => {
    audioBlob = null;
    audioDurationMs = null;
    chunks = [];
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    audioUrl = null;
    player.pause();
    player.removeAttribute("src");
    player.load();
    player.hidden = true;
    sendButton.disabled = true;
    cancelButton.disabled = true;
  };
  const resetControls = () => {
    startButton.disabled = busy;
    stopButton.disabled = true;
  };
  const discardRecording = () => {
    if (timer) clearTimeout(timer);
    timer = null;
    if (recorder && recorder.state !== "inactive") {
      recorder.ondataavailable = null;
      recorder.onstop = null;
      try { recorder.stop(); } catch {}
    }
    recorder = null;
    releaseStream();
    clearBlob();
    resetControls();
    setStatus("Запись удалена. Ничего не отправлено.");
  };
  const chooseMimeType = () => {
    if (!window.MediaRecorder) return "";
    const candidates = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4", "audio/webm", "audio/ogg"];
    return candidates.find(type => MediaRecorder.isTypeSupported?.(type)) || "";
  };

  startButton.addEventListener("click", async () => {
    if (busy || recorder) return;
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setStatus("Запись недоступна в этом браузере или соединение не защищено. Можно продолжить вводить текст.");
      return;
    }
    try {
      const mimeType = chooseMimeType();
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      chunks = [];
      recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      recordingStartedAt = Date.now();
      recorder.addEventListener("dataavailable", event => {
        if (event.data?.size) chunks.push(event.data);
      });
      recorder.addEventListener("stop", () => {
        const duration = Math.max(0, Date.now() - recordingStartedAt);
        const blob = new Blob(chunks, { type: recorder?.mimeType || mimeType || "application/octet-stream" });
        releaseStream();
        stopButton.disabled = true;
        startButton.disabled = false;
        if (!blob.size) {
          clearBlob();
          setStatus("Не удалось получить аудиоданные. Попробуйте ещё раз или напишите текст.");
        } else if (blob.size > MAX_BYTES) {
          clearBlob();
          setStatus("Запись больше 1 MiB. Сократите фразу и попробуйте снова.");
        } else if (duration > MAX_SECONDS * 1000 + 1500) {
          clearBlob();
          setStatus("Запись превысила 30 секунд и удалена.");
        } else {
          audioBlob = blob;
          audioDurationMs = duration;
          audioUrl = URL.createObjectURL(blob);
          player.src = audioUrl;
          player.hidden = false;
          cancelButton.disabled = false;
          sendButton.disabled = false;
          setStatus("Запись готова. Прослушайте её. Для отправки на сервер потребуется отдельное подтверждение.");
        }
        recorder = null;
        if (timer) clearTimeout(timer);
        timer = null;
      });
      recorder.start(250);
      startButton.disabled = true;
      stopButton.disabled = false;
      cancelButton.disabled = false;
      setStatus("Идёт запись. Максимум 30 секунд. Нажмите «Остановить», когда закончите.");
      timer = setTimeout(() => {
        if (recorder?.state === "recording") recorder.stop();
      }, MAX_SECONDS * 1000);
    } catch (error) {
      releaseStream();
      recorder = null;
      resetControls();
      setStatus(error?.name === "NotAllowedError"
        ? "Доступ к микрофону запрещён. Проверьте разрешение браузера."
        : "Не удалось начать запись. Проверьте микрофон и разрешения браузера.");
    }
  });

  stopButton.addEventListener("click", () => {
    if (recorder?.state === "recording") recorder.stop();
  });
  cancelButton.addEventListener("click", discardRecording);

  sendButton.addEventListener("click", async () => {
    if (!audioBlob || busy) return;
    const accepted = window.confirm(
      "Отправить эту аудиозапись на backend PWA Studio для расшифровки?\n\n" +
      "Сейчас включён только тестовый режим: реальное распознавание отключено. " +
      "Запись не отправится без вашего подтверждения."
    );
    if (!accepted) return;
    if (!window.PWAStudioSpeechBridge?.transcribe) {
      setStatus("Связь с API Кати не готова. Запись осталась на устройстве.");
      return;
    }
    busy = true;
    sendButton.disabled = true;
    startButton.disabled = true;
    setStatus("Отправляем тестовую запись после вашего согласия…");
    try {
      const result = await window.PWAStudioSpeechBridge.transcribe(audioBlob, audioDurationMs);
      if (result?.mode === "mock") {
        setStatus("✓ Тестовый backend получил аудио (" + result.bytes_received + " байт). Настоящая расшифровка не выполнялась; текст чата не изменён.");
      } else if (typeof result?.transcript === "string" && result.transcript.trim()) {
        input.value = [input.value.trim(), result.transcript.trim()].filter(Boolean).join(" ");
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.focus();
        setStatus("Текст получен. Проверьте и исправьте его, затем самостоятельно нажмите «Отправить».");
      } else {
        setStatus("Сервис не вернул текст. Запись не отправлена в чат.");
      }
    } catch (error) {
      setStatus("Не удалось выполнить тест: " + (error?.message || "ошибка API") + ". Запись не отправлена в чат.");
    } finally {
      busy = false;
      startButton.disabled = false;
      sendButton.disabled = !audioBlob;
    }
  });

  const cancelOnExit = () => {
    if (recorder || audioBlob) discardRecording();
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) cancelOnExit();
  });
  window.addEventListener("pagehide", cancelOnExit);
  window.addEventListener("pwa-auth-context-changed", cancelOnExit);
})();
