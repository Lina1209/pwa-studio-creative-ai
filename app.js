(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const API_URL_KEY = "pwa-studio-api-url";
  // Supabase Auth: only the public publishable key is used in the browser.
  const authGate = $("#authGate");
  const authFeedback = $("#authFeedback");
  const supabaseConfig = window.PWA_SUPABASE_CONFIG || {};
  const supabaseClient = window.supabase && supabaseConfig.url && supabaseConfig.publishableKey
    ? window.supabase.createClient(supabaseConfig.url, supabaseConfig.publishableKey)
    : null;
  let authSession = null;
  let authContextVersion = 0;
  let resetMediaLibraryForAuthChange = () => {};
  let activeAssistantConversationId = null;
  let assistantHistoryBusy = false;
  let assistantUserId = null;
  let activeMessageThreadId = null;
  let activeMessagePartnerId = null;
  let conversationsCache = [];
  const setAuthMessage = (message, isError = false) => {
    if (authFeedback) { authFeedback.textContent = message; authFeedback.style.color = isError ? "#ff9b9b" : "#b9e6c8"; }
  };
  const setAuthMode = mode => {
    authGate.hidden = false;
    $("#loginForm").hidden = mode !== "login";
    $("#signupForm").hidden = mode !== "signup";
    $("#resetForm").hidden = mode !== "reset";
    $("#showLogin").classList.toggle("active", mode === "login");
    $("#showSignup").classList.toggle("active", mode === "signup");
    $("#authTitle").textContent = mode === "signup" ? "Создайте аккаунт" : mode === "reset" ? "Восстановление пароля" : "Добро пожаловать!";
    $("#authDescription").textContent = mode === "signup" ? "Ваше личное пространство для творчества." : mode === "reset" ? "Отправим письмо со ссылкой для восстановления доступа." : "Войдите в своё творческое пространство.";
    setAuthMessage("");
  };
  const refreshAuthUI = session => {
    const nextUserId = session?.user?.id || null;
    if (nextUserId !== assistantUserId) {
      const adminPanel = $("#adminPanel"); if (adminPanel) adminPanel.hidden = true;
      const notificationPanel = $("#notificationPanel"); if (notificationPanel) notificationPanel.hidden = true;
      const notificationList = $("#notificationList"); if (notificationList) notificationList.replaceChildren();
      const notificationBadge = $("#notificationUnread"); if (notificationBadge) notificationBadge.hidden = true;
      const messagesPanel = $("#messagesPanel"); if (messagesPanel) messagesPanel.hidden = true;
      const communityPanel = $("#communityPanel"); if (communityPanel) communityPanel.hidden = true;
      const communityResults = $("#communityResults"); if (communityResults) communityResults.replaceChildren();
      const communityPublicProfile = $("#communityPublicProfile"); if (communityPublicProfile) { communityPublicProfile.hidden = true; communityPublicProfile.replaceChildren(); }
      const conversationList = $("#conversationList"); if (conversationList) conversationList.replaceChildren();
      conversationsCache = [];
      const directMessageList = $("#directMessageList"); if (directMessageList) directMessageList.replaceChildren();
      const directMessageForm = $("#directMessageForm"); if (directMessageForm) directMessageForm.hidden = true;
      const conversationTitle = $("#conversationTitle"); if (conversationTitle) conversationTitle.textContent = "Выберите диалог";
      activeMessageThreadId = null;
      activeMessagePartnerId = null;
      assistantUserId = nextUserId;
      authContextVersion += 1;
      resetMediaLibraryForAuthChange();
      activeAssistantConversationId = null;
      const history = $("#assistantHistoryList");
      const messages = $("#assistantMessages");
      const status = $("#assistantHistoryStatus");
      if (history) history.replaceChildren();
      if (messages) messages.replaceChildren();
      if (status) status.textContent = nextUserId ? "Загружаем историю нового аккаунта…" : "Войдите в аккаунт, чтобы сохранять историю диалогов.";
    }
    authSession = session;
    const user = session && session.user;
    authGate.hidden = true;
    $("#openLogin").hidden = !!user;
    $("#openSignup").hidden = !!user;
    const statusPill = $(".backend-pill");
    if (statusPill) statusPill.innerHTML = `<i></i> ${user ? "Аккаунт активен" : "Гостевой режим"}`;
    if (user) {
      const label = user.user_metadata?.display_name || user.email || "Creator";
      const profile = $(".profile");
      if (profile) { $("b", profile).textContent = label; $("small", profile).textContent = "Аккаунт активен"; }
      const logout = $("#profileLogout"); if (logout) logout.hidden = false;
      const avatar = $(".profile .avatar");
      if (avatar) avatar.textContent = label.trim().charAt(0).toUpperCase() || "C";
      const accountName = $("#accountName"); if (accountName) accountName.textContent = label;
      const accountEmail = $("#accountEmail"); if (accountEmail) accountEmail.textContent = user.email || "Адрес почты не указан";
      const accountAvatar = $("#accountAvatar"); if (accountAvatar) accountAvatar.textContent = label.trim().charAt(0).toUpperCase() || "C";
      const accountRole = $("#accountRole"); if (accountRole) accountRole.textContent = "Пользователь";
      reportFeedback("Вы вошли в аккаунт. Опишите проблему и отправьте обращение модерации.");
      $("#accountLogin").hidden = true; $("#accountLogout").hidden = false;
      const guestNav = $("#guestSpaceNav"); if (guestNav) guestNav.hidden = true;
      const topAvatar = $(".top-avatar");
      if (topAvatar) topAvatar.textContent = label.trim().charAt(0).toUpperCase() || "C";
    } else {
      const profile = $(".profile");
      if (profile) { $("b", profile).textContent = "Гость"; $("small", profile).textContent = "Гостевой режим"; }
      const sideAvatar = $(".profile .avatar"); if (sideAvatar) sideAvatar.textContent = "✦";
      const logout = $("#profileLogout"); if (logout) logout.hidden = true;
      const accountName = $("#accountName"); if (accountName) accountName.textContent = "Гостевой просмотр";
      const accountEmail = $("#accountEmail"); if (accountEmail) accountEmail.textContent = "Войдите или зарегистрируйтесь, чтобы открыть личное пространство.";
      const accountAvatar = $("#accountAvatar"); if (accountAvatar) accountAvatar.textContent = "✦";
      const accountRole = $("#accountRole"); if (accountRole) accountRole.textContent = "Гость";
      reportFeedback("Для отправки обращения войдите в аккаунт.");
      $("#accountLogin").hidden = false; $("#accountLogout").hidden = true;
      const guestNav = $("#guestSpaceNav"); if (guestNav) guestNav.hidden = false;
      const panel = $("#adminPanel"); if (panel) panel.hidden = true;
      const movieFeedback = $("#movieFeedback");
      if (movieFeedback) movieFeedback.textContent = "✓ Гостевые черновики сохраняются только в этом браузере. Синхронизация с Supabase отключена.";
      const topAvatar = $(".top-avatar");
      if (topAvatar) topAvatar.textContent = "L";
    }
  };
  if (!supabaseClient) {
    authGate.hidden = false;
    setAuthMessage("Не найдена конфигурация Supabase. Проверьте файл supabase-config.js.", true);
  } else {
    supabaseClient.auth.getSession().then(({data,error}) => {
      if (error) setAuthMessage(error.message, true);
      refreshAuthUI(data?.session || null);
      setTimeout(() => { if (typeof renderMovieProjects === "function") renderMovieProjects(); if (typeof loadMovieProjectsFromCloud === "function") loadMovieProjectsFromCloud(); if (typeof loadAccountRole === "function") loadAccountRole(); if (typeof loadNotifications === "function") loadNotifications(); if (typeof loadConversations === "function") loadConversations(); if (typeof loadCommunityProfile === "function") loadCommunityProfile(); if (typeof renderAssistantHistory === "function") renderAssistantHistory(); if (typeof loadMediaLibrary === "function" && document.querySelector("#view-library.active")) loadMediaLibrary(true); }, 0);
    });
    supabaseClient.auth.onAuthStateChange((_event, session) => { refreshAuthUI(session); setTimeout(() => { loadAccountRole(); if (typeof loadNotifications === "function") loadNotifications(); if (typeof loadConversations === "function") loadConversations(); if (typeof loadCommunityProfile === "function") loadCommunityProfile(); if (typeof renderMovieProjects === "function") renderMovieProjects(); if (typeof loadMovieProjectsFromCloud === "function") loadMovieProjectsFromCloud(); if (typeof renderAssistantHistory === "function") renderAssistantHistory(); if (typeof loadMediaLibrary === "function" && document.querySelector("#view-library.active")) loadMediaLibrary(true); }, 0); });
  }
  // Password visibility controls for both sign-in and registration forms.
  const passwordStyle = document.createElement("style");
  passwordStyle.textContent = `
    .password-field-wrap{position:relative;display:block;width:100%}
    .password-field-wrap input{width:100%;padding-right:48px}
    .password-visibility-toggle{position:absolute;right:10px;top:50%;transform:translateY(-50%);border:0;background:transparent;color:inherit;opacity:.8;padding:8px;cursor:pointer;font-size:18px;line-height:1}
    .password-visibility-toggle:focus-visible{outline:2px solid #b9a0ff;border-radius:8px}
  `;
  document.head.appendChild(passwordStyle);
  const movieListStyle = document.createElement("style");
  movieListStyle.textContent = `
    .movie-project-accordion{padding:0!important;overflow:hidden}
    .movie-project-toggle{display:flex;align-items:center;gap:14px;width:100%;padding:18px 20px;text-align:left;color:inherit;background:transparent;border:0;cursor:pointer}
    .movie-project-toggle:hover{background:rgba(160,130,230,.07)}
    .movie-project-number{display:grid;place-items:center;flex:0 0 36px;height:36px;border-radius:11px;background:rgba(157,121,235,.15);color:#c8aaff;font-weight:800;font-size:12px}
    .movie-project-heading{display:grid;gap:5px;min-width:0;flex:1}
    .movie-project-heading b{font-size:15px;overflow-wrap:anywhere}
    .movie-project-heading small,.movie-project-date{color:var(--muted);font-size:12px}
    .movie-project-chevron{font-size:22px;color:#c8aaff;transition:transform .2s}
    .movie-project-details{padding:0 20px 20px 70px}
    .movie-project-details[hidden]{display:none}
    .movie-project-details p{white-space:pre-wrap;line-height:1.65;margin:0 0 12px;color:var(--text)}
    .movie-project-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
    .movie-project-actions button{min-height:40px;flex:0 1 auto}
    @media(max-width:520px){.movie-project-toggle{padding:15px 13px;gap:10px}.movie-project-details{padding:0 13px 16px 59px}.movie-project-heading b{font-size:14px}}
  `;
  document.head.appendChild(movieListStyle);
const movieHistoryStyle = document.createElement("style");
  movieHistoryStyle.textContent = `
    .movie-history-overlay{position:fixed;inset:0;z-index:9998;background:rgba(8,7,18,.82);backdrop-filter:blur(8px);display:grid;place-items:center;padding:16px;overflow:auto}
    .movie-history-dialog{width:min(100%,900px);max-height:90vh;overflow:auto;padding:22px;border:1px solid rgba(170,140,255,.28);border-radius:20px;background:var(--panel,#171426);color:var(--text,#f7f4ff);box-shadow:0 24px 90px #0009}
    .movie-history-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.movie-history-heading h2{margin:0;font-size:22px}
    .movie-history-intro{color:var(--muted);line-height:1.5}.movie-history-layout{display:grid;grid-template-columns:minmax(150px,220px) minmax(0,1fr);gap:16px}
    .movie-history-list{display:grid;align-content:start;gap:7px;max-height:62vh;overflow:auto}
    .movie-history-item{padding:11px;text-align:left;border:1px solid rgba(170,140,255,.2);border-radius:10px;background:transparent;color:inherit;cursor:pointer}
    .movie-history-item[aria-pressed=true]{border-color:#a98aff;background:rgba(157,121,235,.16)}
    .movie-history-preview{min-width:0;max-height:62vh;overflow:auto;padding:14px;border:1px solid rgba(170,140,255,.18);border-radius:12px}
    .movie-history-meta,.movie-history-facts{color:var(--muted);font-size:12px}.movie-history-preview h3{margin:8px 0}
    .movie-history-section{margin:16px 0}.movie-history-section b{display:block;color:#c8aaff;margin-bottom:5px}
    .movie-history-section p{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.55;margin:0}
    .movie-history-restore{margin-top:12px;width:100%;justify-content:center}
    @media(max-width:640px){.movie-history-dialog{padding:16px}.movie-history-layout{grid-template-columns:1fr}.movie-history-list{grid-template-columns:repeat(2,minmax(0,1fr));max-height:180px}.movie-history-item{font-size:12px;padding:9px}.movie-history-preview{max-height:none}}
  `;
  document.head.appendChild(movieHistoryStyle);
  ["#loginPassword", "#signupPassword"].forEach(selector => {
    const input = $(selector);
    if (!input) return;
    const wrapper = document.createElement("span");
    wrapper.className = "password-field-wrap";
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "password-visibility-toggle";
    toggle.textContent = "👁";
    toggle.setAttribute("aria-label", "Показать пароль");
    toggle.setAttribute("aria-pressed", "false");
    toggle.addEventListener("click", () => {
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      toggle.textContent = visible ? "🙈" : "👁";
      toggle.setAttribute("aria-label", visible ? "Скрыть пароль" : "Показать пароль");
      toggle.setAttribute("aria-pressed", String(visible));
    });
    wrapper.appendChild(toggle);
  });

  $("#openLogin").addEventListener("click", () => setAuthMode("login"));
  $("#openSignup").addEventListener("click", () => setAuthMode("signup"));
  $("#closeAuth").addEventListener("click", () => { authGate.hidden = true; });
  authGate.addEventListener("click", event => { if (event.target === authGate) authGate.hidden = true; });
  $("#showLogin").addEventListener("click", () => setAuthMode("login"));
  $("#showSignup").addEventListener("click", () => setAuthMode("signup"));
  $("#showReset").addEventListener("click", () => setAuthMode("reset"));
  $("#backToLogin").addEventListener("click", () => setAuthMode("login"));
  $("#loginForm").addEventListener("submit", async event => {
    event.preventDefault();
    if (!supabaseClient) return;
    const button = $("#loginForm button[type=submit]"); button.disabled = true; setAuthMessage("Выполняем вход…");
    try {
      const {data,error} = await supabaseClient.auth.signInWithPassword({email:$("#loginEmail").value.trim(),password:$("#loginPassword").value});
      if (error) throw error;
      refreshAuthUI(data.session);
    } catch(error) { setAuthMessage(error.message || "Не удалось войти.", true); }
    finally { button.disabled = false; }
  });
  $("#signupForm").addEventListener("submit", async event => {
    event.preventDefault();
    if (!supabaseClient) return;
    const button = $("#signupForm button[type=submit]"); button.disabled = true; setAuthMessage("Создаём аккаунт…");
    try {
      const {data,error} = await supabaseClient.auth.signUp({
        email:$("#signupEmail").value.trim(), password:$("#signupPassword").value,
        options:{data:{display_name:$("#signupName").value.trim()},emailRedirectTo:location.origin + location.pathname}
      });
      if (error) throw error;
      if (data.session) refreshAuthUI(data.session);
      else setAuthMessage("Аккаунт создан. Проверьте почту и подтвердите адрес, затем войдите.");
    } catch(error) { setAuthMessage(error.message || "Не удалось создать аккаунт.", true); }
    finally { button.disabled = false; }
  });
  $("#resetForm").addEventListener("submit", async event => {
    event.preventDefault();
    if (!supabaseClient) return;
    const button = $("#resetForm button[type=submit]"); button.disabled = true; setAuthMessage("Отправляем письмо…");
    try {
      const {error} = await supabaseClient.auth.resetPasswordForEmail($("#resetEmail").value.trim(),{redirectTo:location.origin + location.pathname});
      if (error) throw error;
      setAuthMessage("Если адрес зарегистрирован, на него придёт письмо со ссылкой для восстановления.");
    } catch(error) { setAuthMessage(error.message || "Не удалось отправить письмо.", true); }
    finally { button.disabled = false; }
  });
  const authLogoutButton = document.createElement("button");
  authLogoutButton.type = "button"; authLogoutButton.id = "profileLogout"; authLogoutButton.className = "auth-link"; authLogoutButton.textContent = "Выйти из аккаунта"; authLogoutButton.hidden = true;
  authLogoutButton.addEventListener("click", async () => {
    if (!supabaseClient) return;
    const {error} = await supabaseClient.auth.signOut();
    if (error) setAuthMessage(error.message, true);
    else { authGate.hidden = true; setAuthMessage(""); refreshAuthUI(null); }
  });
  const profileBlock = $(".profile");
  if (profileBlock) profileBlock.appendChild(authLogoutButton);


  const getApiBase = () => (localStorage.getItem(API_URL_KEY) || "https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/, "");
  const loadAccountRole = async () => {
    const panel = $("#adminPanel");
    if (!authSession?.user || !panel) { if (panel) panel.hidden = true; return; }
    const userId = authSession.user.id;
    const version = authContextVersion;
    try {
      const data = await apiRequest("/api/auth/me");
      if (version !== authContextVersion || authSession?.user?.id !== userId) return;
      $("#accountRole").textContent = data.role === "admin" ? "Владелец студии" : "Автор";
      panel.hidden = data.role !== "admin";
      if (data.role === "admin") loadAdminWorkspace();
    } catch {
      if (version === authContextVersion && authSession?.user?.id === userId) panel.hidden = true;
    }
  };
  const apiRequest = async (path, options = {}) => {
    const base = getApiBase();
    if (!base) throw new Error("Сначала укажите адрес развёрнутого backend API в разделе «Настройки».");
    const token = authSession?.access_token;
    const response = await fetch(base + path, { ...options, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}), ...(options.headers || {}) } });
    let data = {};
    try { data = await response.json(); } catch {}
    if (!response.ok) {
      const error = new Error(data.detail || "Ошибка API (" + response.status + ").");
      error.status = response.status;
      throw error;
    }
    return data;
  };
  // Private media library UI. All file metadata is rendered with textContent; storage paths stay server-side.
  const mediaLibraryState = { items: [], offset: 0, limit: 30, loading: false, archivedOnly: false };
  const mediaGrid = $("#mediaLibraryGrid");
  resetMediaLibraryForAuthChange = () => {
    mediaLibraryState.items = [];
    mediaLibraryState.offset = 0;
    mediaLibraryState.loading = false;
    if (mediaGrid) mediaGrid.replaceChildren();
    mediaSetStatus("Аккаунт изменился. Загружаем медиатеку отдельно для нового пользователя…");
  };
  const mediaStatus = $("#mediaLibraryStatus");
  const mediaUploadInput = $("#mediaUploadInput");
  const mediaTypeFor = item => {
    const type = String(item.file_type || item.metadata?.mime_type || "").toLowerCase();
    return type.startsWith("image/") ? "image" : type.startsWith("video/") ? "video" : type.startsWith("audio/") ? "audio" : "other";
  };
  const mediaSetStatus = (message, error = false) => {
    if (!mediaStatus) return;
    mediaStatus.textContent = message;
    mediaStatus.dataset.state = error ? "error" : "normal";
  };
  const mediaRender = () => {
    if (!mediaGrid) return;
    const query = ($("#mediaSearch")?.value || "").trim().toLocaleLowerCase();
    const type = $("#mediaTypeFilter")?.value || "all";
    const visible = mediaLibraryState.items.filter(item => {
      const matchesQuery = String(item.file_name || "").toLocaleLowerCase().includes(query);
      return matchesQuery && (type === "all" || mediaTypeFor(item) === type);
    });
    mediaGrid.replaceChildren();
    if (!visible.length) {
      const empty = document.createElement("div");
      empty.className = "media-empty panel";
      empty.textContent = mediaLibraryState.items.length ? "По вашему запросу ничего не найдено." : "Пока здесь нет файлов. Загрузите первый материал.";
      mediaGrid.appendChild(empty);
    }
    visible.forEach(item => {
      const card = document.createElement("article");
      card.className = "media-card panel";
      const icon = document.createElement("div");
      icon.className = "media-card-icon";
      icon.textContent = mediaTypeFor(item) === "image" ? "▧" : mediaTypeFor(item) === "video" ? "▶" : mediaTypeFor(item) === "audio" ? "♫" : "▤";
      const details = document.createElement("div");
      details.className = "media-card-details";
      const name = document.createElement("b");
      name.textContent = item.file_name || "Без названия";
      name.title = item.file_name || "";
      const meta = document.createElement("small");
      const bytes = Number(item.metadata?.file_size_bytes || 0);
      const size = bytes ? (bytes < 1024 * 1024 ? Math.max(1, Math.round(bytes / 1024)) + " КБ" : (bytes / (1024 * 1024)).toFixed(1) + " МБ") : "";
      const date = item.created_at ? new Date(item.created_at).toLocaleDateString("ru-RU") : "";
      meta.textContent = [item.file_type || item.metadata?.mime_type || "Файл", size, date].filter(Boolean).join(" · ");
      details.append(name, meta);
      const actions = document.createElement("div");
      actions.className = "media-card-actions";
      const download = document.createElement("button");
      download.type = "button"; download.className = "secondary-button"; download.textContent = "Скачать";
      download.addEventListener("click", async () => {
        download.disabled = true;
        try {
          const result = await apiRequest("/api/media/assets/" + encodeURIComponent(item.id) + "/download");
          const link = document.createElement("a");
          link.href = result.signed_url; link.target = "_blank"; link.rel = "noopener noreferrer";
          link.download = item.file_name || "";
          document.body.appendChild(link); link.click(); link.remove();
          mediaSetStatus("Ссылка на скачивание подготовлена. Она действует ограниченное время.");
        } catch (error) { mediaSetStatus(error.message || "Не удалось подготовить скачивание.", true); }
        finally { download.disabled = false; }
      });
      const duplicates = document.createElement("button");
      duplicates.type = "button"; duplicates.className = "secondary-button"; duplicates.textContent = "Проверить дубли";
      duplicates.addEventListener("click", async () => {
        duplicates.disabled = true;
        try {
          const rows = await apiRequest("/api/media/assets/" + encodeURIComponent(item.id) + "/duplicates");
          mediaSetStatus(rows.length ? "Найдено точных совпадений: " + rows.length + ". Файлы не объединялись и не удалялись." : "Точных совпадений не найдено. Поиск выполняется по проверенной SHA-256.");
        } catch (error) { mediaSetStatus(error.message || "Не удалось проверить дубли.", true); }
        finally { duplicates.disabled = false; }
      });
      const archiveAction = document.createElement("button");
      archiveAction.type = "button"; archiveAction.className = "secondary-button";
      archiveAction.textContent = mediaLibraryState.archivedOnly ? "Восстановить" : "В архив";
      archiveAction.addEventListener("click", async () => {
        archiveAction.disabled = true;
        const action = mediaLibraryState.archivedOnly ? "restore" : "archive";
        try {
          await apiRequest("/api/media/assets/" + encodeURIComponent(item.id) + "/" + action, { method: "POST" });
          mediaSetStatus(mediaLibraryState.archivedOnly ? "Материал восстановлен." : "Материал перемещён в архив. Файл и его связи сохранены.");
          await loadMediaLibrary(true);
        } catch (error) { mediaSetStatus(error.message || "Не удалось изменить состояние материала.", true); }
        finally { archiveAction.disabled = false; }
      });
      actions.append(download, duplicates, archiveAction);
      card.append(icon, details, actions);
      mediaGrid.appendChild(card);
    });
    const more = $("#mediaLoadMore");
    if (more) more.hidden = mediaLibraryState.items.length < mediaLibraryState.offset + mediaLibraryState.limit;
  };
  const loadMediaLibrary = async (reset = true) => {
    if (!mediaGrid) return;
    const requestVersion = authContextVersion;
    const requestUserId = authSession?.user?.id || null;
    const isCurrentRequest = () => requestVersion === authContextVersion
      && requestUserId === (authSession?.user?.id || null);
    if (!authSession?.access_token) {
      mediaLibraryState.items = []; mediaGrid.replaceChildren();
      mediaSetStatus("Войдите в аккаунт, чтобы открыть личную медиатеку.");
      if (mediaUploadInput) mediaUploadInput.disabled = true;
      if ($("#mediaLoadMore")) $("#mediaLoadMore").hidden = true;
      return;
    }
    if (mediaLibraryState.loading) return;
    mediaLibraryState.loading = true;
    if (mediaUploadInput) mediaUploadInput.disabled = false;
    if (reset) { mediaLibraryState.items = []; mediaLibraryState.offset = 0; }
    mediaSetStatus("Загружаем ваши материалы…");
    try {
      const rows = await apiRequest("/api/media/assets?limit=" + mediaLibraryState.limit + "&offset=" + mediaLibraryState.offset + "&archived_only=" + String(mediaLibraryState.archivedOnly));
      if (!isCurrentRequest()) return;
      mediaLibraryState.items = reset ? rows : mediaLibraryState.items.concat(rows);
      mediaLibraryState.offset += rows.length;
      mediaRender();
      mediaSetStatus(mediaLibraryState.items.length ? (mediaLibraryState.archivedOnly ? "В архиве: " : "Активных материалов: ") + mediaLibraryState.items.length + "." : (mediaLibraryState.archivedOnly ? "Архив пуст." : "Медиатека пока пуста. Загрузите первый материал."));
    } catch (error) {
      if (!isCurrentRequest()) return;
      mediaSetStatus(error.message || "Не удалось загрузить медиатеку. Проверьте вход и доступ backend к таблицам.", true);
      if (mediaUploadInput) mediaUploadInput.disabled = true;
    } finally {
      if (isCurrentRequest()) mediaLibraryState.loading = false;
    }
  };
  $("#mediaSearch")?.addEventListener("input", mediaRender);
  $("#mediaTypeFilter")?.addEventListener("change", mediaRender);
  $("#mediaArchiveFilter")?.addEventListener("change", event => {
    mediaLibraryState.archivedOnly = event.target.value === "archived";
    loadMediaLibrary(true);
  });
  $("#mediaRefresh")?.addEventListener("click", () => loadMediaLibrary(true));
  $("#mediaLoadMore")?.addEventListener("click", () => loadMediaLibrary(false));
  const completeMediaUploadWithRetry = async payload => {
    try {
      return await apiRequest("/api/media/uploads/complete", { method: "POST", body: JSON.stringify(payload) });
    } catch (error) {
      // A lost response may hide a successful DB insert. Repeating complete with
      // the same server-issued asset UUID is safe because registration is idempotent.
      if (Number.isInteger(error.status) && error.status < 500) throw error;
      await new Promise(resolve => setTimeout(resolve, 700));
      return apiRequest("/api/media/uploads/complete", { method: "POST", body: JSON.stringify(payload) });
    }
  };

  mediaUploadInput?.addEventListener("change", async () => {
    const file = mediaUploadInput.files?.[0];
    if (!file) return;
    if (!authSession?.access_token) { setAuthMode("login"); mediaSetStatus("Сначала войдите в аккаунт.", true); mediaUploadInput.value = ""; return; }
    if (file.size < 1 || file.size > 100 * 1024 * 1024) { mediaSetStatus("Размер файла должен быть не более 100 МБ.", true); mediaUploadInput.value = ""; return; }
    const button = document.querySelector(".media-upload-button");
    if (button) { button.textContent = "Загружаем…"; button.setAttribute("aria-disabled", "true"); }
    mediaUploadInput.disabled = true;
    const uploadVersion = authContextVersion;
    const uploadUserId = authSession?.user?.id || null;
    const uploadContextIsCurrent = () => uploadVersion === authContextVersion
      && uploadUserId === (authSession?.user?.id || null);
    try {
      mediaSetStatus("Подготавливаем безопасную загрузку…");
      const payload = { file_name: file.name, mime_type: file.type, file_size_bytes: file.size };
      const prepared = await apiRequest("/api/media/uploads/prepare", { method: "POST", body: JSON.stringify(payload) });
      if (!uploadContextIsCurrent()) return;
      const uploaded = await fetch(prepared.upload_url, { method: "PUT", headers: { "Content-Type": prepared.mime_type, "x-upsert": "false" }, body: file });
      if (!uploaded.ok) throw new Error("Хранилище не приняло файл (HTTP " + uploaded.status + ").");
      if (!uploadContextIsCurrent()) return;
      mediaSetStatus("Проверяем содержимое файла и регистрируем его в медиатеке…");
      await completeMediaUploadWithRetry({ ...payload, asset_id: prepared.asset_id });
      if (!uploadContextIsCurrent()) return;
      mediaSetStatus("Файл загружен и проверен. Обновляем медиатеку…");
      await loadMediaLibrary(true);
    } catch (error) {
      if (uploadContextIsCurrent()) mediaSetStatus(error.message || "Не удалось загрузить файл. Сам объект автоматически не удаляется.", true);
    } finally {
      mediaUploadInput.value = ""; mediaUploadInput.disabled = !authSession?.access_token;
      if (button) { button.textContent = "＋ Загрузить файл"; button.removeAttribute("aria-disabled"); }
    }
  });


  // Shared bridge for Audio → Story. Uses the existing authenticated AI endpoint and movie storage.
  window.PWAStudioAudioBridge = {
    async generate({ transcript, outputType, language, sourceKind, fileName }) {
      const clean = String(transcript || "").trim();
      if (!clean) throw new Error("Добавьте распознанный текст или описание аудио.");
      const labels = { movie:"сценарий короткометражного фильма с названием, персонажами, сценами, диалогами и финалом", story:"цельный художественный рассказ с названием, развитием и завершённой концовкой", lyrics:"оригинальный текст песни: куплеты, припев и при необходимости бридж" };
      const prompt = [
        "Создай творческий материал для PWA Studio на основе материала пользователя.",
        "Тип исходника: " + (sourceKind || "аудиозапись") + ".",
        "Имя аудиофайла (только справочно, содержимое файла не передавалось): " + (fileName || "не указано") + ".",
        "Язык результата: " + (language || "русский") + ".",
        "Нужный результат: " + (labels[outputType] || labels.movie) + ".",
        "Если исходник — распознанная речь, бережно сохрани основные мысли и факты, исправь очевидные ошибки распознавания, не выдумывай факты от имени говорящего.",
        "Если исходник — музыкальная идея или описание песни, используй её настроение и образы, но не воспроизводи защищённые авторские тексты.",
        "Если исходник короткий или неясный, развей его творчески и отметь придуманные детали как художественные.",
        "\nМатериал пользователя:\n" + clean
      ].join("\n");
      const result = await apiRequest("/api/chat", { method:"POST", body:JSON.stringify({message:prompt,history:[]}) });
      return result.reply;
    },
    createMovie({ title, story, sourceLabel }) {
      const name = String(title || "История из аудио").trim().slice(0,90) || "История из аудио";
      const text = String(story || "").trim();
      if (!text) throw new Error("Сценарий пуст.");
      const now = new Date().toISOString();
      const project = {
        id: movieId(), name, idea: text.slice(0,12000), genre:"Приключения",
        duration:5, frame:"16:9", createdAt:now, updatedAt:now,
        ...(!authSession?.user ? {guestExpiresAt:new Date(Date.now()+24*60*60*1000).toISOString()} : {}),
        workflowStep:0, completedSteps:[], story:text, storyboard:"", characters:"",
        voices: sourceLabel ? "Источник идеи: " + String(sourceLabel).slice(0,180) : "", edit:"", versions:[]
      };
      const projects = movieRead();
      projects.unshift(project);
      if (!movieWrite(projects)) throw new Error("Не удалось сохранить проект фильма.");
      activeMovieId = project.id; editingMovieId = project.id;
      renderMovieProjects();
      if (!authSession?.user) renderGuestSpace();
      navigate("movie");
      setTimeout(() => openMovieStage(project.id,0), 80);
      return { id:project.id, name };
    }
  };


  const communityFeedback = message => { const el=$("#communityProfileFeedback"); if(el)el.textContent=message; };
  const loadCommunityProfile = async () => {
    const version=authContextVersion,userId=authSession?.user?.id;
    const panel=$("#communityPanel");
    if(!panel)return;
    panel.hidden=!userId;
    if(!userId)return;
    try{
      const profile=await apiRequest("/api/community/profile");
      if(version!==authContextVersion||authSession?.user?.id!==userId)return;
      $("#communityDisplayName").value=profile.display_name||"";
      $("#communityUsername").value=profile.username||"";
      $("#communityBio").value=profile.bio||"";
      $("#communityPublic").checked=profile.visibility==="public";
      $("#communityListed").checked=!!profile.show_in_directory;
      communityFeedback("Профиль загружен. Управляйте публичностью в настройках ниже.");
    }catch(error){if(version===authContextVersion)communityFeedback("Не удалось загрузить профиль: "+error.message);}
  };
  $("#communityProfileForm")?.addEventListener("submit",async event=>{
    event.preventDefault();
    if(!authSession?.user)return;
    const form=event.currentTarget,button=form.querySelector('button[type="submit"]');
    const version=authContextVersion;
    const payload={
      display_name:$("#communityDisplayName").value.trim(),
      username:$("#communityUsername").value.trim().toLowerCase(),
      bio:$("#communityBio").value.trim(),
      visibility:$("#communityPublic").checked?"public":"private",
      show_in_directory:$("#communityListed").checked
    };
    button.disabled=true;communityFeedback("Сохраняем настройки профиля…");
    try{
      const saved=await apiRequest("/api/community/profile",{method:"PATCH",body:JSON.stringify(payload)});
      if(version!==authContextVersion||authSession?.user?.id!==saved.user_id)return;
      $("#communityUsername").value=saved.username;
      communityFeedback("✓ Карточка сохранена. "+(saved.visibility==="public"&&saved.show_in_directory?"Она доступна в каталоге.":"Профиль не показывается в каталоге."));
    }catch(error){if(version===authContextVersion)communityFeedback("Не удалось сохранить профиль: "+error.message);}
    finally{button.disabled=false;}
  });
  const renderCommunityResults = profiles => {
    const list=$("#communityResults");if(!list)return;
    list.replaceChildren();
    if(!profiles.length){list.append(adminNode("div","admin-empty","По этому запросу авторы не найдены."));return;}
    profiles.forEach(profile=>{
      const card=adminNode("article","community-user-card");
      const avatar=adminNode("div","community-user-avatar",(profile.display_name||"?").trim().charAt(0).toUpperCase());
      const details=adminNode("div","community-user-details");
      details.append(adminNode("b","",profile.display_name||"Автор"));
      details.append(adminNode("small","","@"+profile.username));
      if(profile.bio)details.append(adminNode("p","",profile.bio));
      const actions=adminNode("div","community-user-actions");
      const view=adminNode("button","secondary-button","Профиль");view.type="button";
      view.addEventListener("click",()=>openCommunityProfile(profile.user_id));
      const message=adminNode("button","primary-button","Написать");message.type="button";
      message.addEventListener("click",()=>{
        $("#messageRecipientId").value=profile.user_id;
        $("#messageFirstText").focus();
        $("#messagesPanel").hidden=false;
        $("#messagesPanel").scrollIntoView({behavior:"smooth",block:"start"});
        messagesFeedback("Получатель выбран: @"+profile.username+". Напишите первое сообщение.");
      });
      actions.append(view,message);card.append(avatar,details,actions);list.append(card);
    });
  };
  const searchCommunity = async () => {
    if(!authSession?.user)return;
    const q=$("#communitySearchInput").value.trim();
    if(q.length<2){$("#communityResults").replaceChildren(adminNode("div","admin-empty","Введите не менее 2 символов."));return;}
    const version=authContextVersion,userId=authSession.user.id;
    $("#communityResults").replaceChildren(adminNode("div","admin-empty","Ищем авторов…"));
    try{
      const profiles=await apiRequest("/api/community/users?q="+encodeURIComponent(q));
      if(version!==authContextVersion||authSession?.user?.id!==userId)return;
      renderCommunityResults(profiles);
    }catch(error){if(version===authContextVersion)$("#communityResults").replaceChildren(adminNode("div","admin-empty","Поиск недоступен: "+error.message));}
  };
  const openCommunityProfile = async profileUserId => {
    const version=authContextVersion,userId=authSession?.user?.id;
    if(!userId)return;
    const box=$("#communityPublicProfile");
    box.hidden=false;box.replaceChildren(adminNode("div","admin-empty","Загружаем карточку автора…"));
    try{
      const profile=await apiRequest("/api/community/profiles/"+encodeURIComponent(profileUserId));
      if(version!==authContextVersion||authSession?.user?.id!==userId)return;
      box.replaceChildren();
      const head=adminNode("div","community-profile-card");
      head.append(adminNode("div","community-user-avatar community-user-avatar-large",(profile.display_name||"?").trim().charAt(0).toUpperCase()));
      const info=adminNode("div","community-user-details");
      info.append(adminNode("b","",profile.display_name||"Автор"));
      info.append(adminNode("small","","@"+profile.username));
      info.append(adminNode("p","",profile.bio||"Автор пока не добавил описание."));
      head.append(info);box.append(head);
      const actions=adminNode("div","community-user-actions");
      const message=adminNode("button","primary-button","Начать диалог");message.type="button";
      message.addEventListener("click",()=>{
        $("#messageRecipientId").value=profile.user_id;
        $("#messageFirstText").focus();
        $("#messagesPanel").hidden=false;
        $("#messagesPanel").scrollIntoView({behavior:"smooth",block:"start"});
        messagesFeedback("Карточка @"+profile.username+" открыта. Напишите первое сообщение.");
      });
      const report=adminNode("button","secondary-button","Пожаловаться");report.type="button";
      report.addEventListener("click",()=>{
        $("#reportUserId").value=profile.user_id;
        $("#reportPanel").scrollIntoView({behavior:"smooth",block:"start"});
        $("#reportDescription").focus();
      });
      actions.append(message,report);box.append(actions);
    }catch(error){if(version===authContextVersion)box.replaceChildren(adminNode("div","admin-empty","Карточка недоступна: "+error.message));}
  };
  $("#communitySearchButton")?.addEventListener("click",searchCommunity);
  $("#communitySearchInput")?.addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();searchCommunity();}});
  $("#communityRefresh")?.addEventListener("click",()=>{loadCommunityProfile();searchCommunity();});

  const notificationFeedback = message => { const el = $("#notificationFeedback"); if (el) el.textContent = message; };
  const renderNotifications = notifications => {
    const list = $("#notificationList");
    if (!list) return;
    const items = Array.isArray(notifications) ? notifications : [];
    const unread = items.filter(item => !item.read_at).length;
    const badge = $("#notificationUnread");
    if (badge) { badge.textContent = String(unread); badge.hidden = unread === 0; }
    const readAll = $("#notificationReadAll");
    if (readAll) readAll.disabled = unread === 0;
    list.replaceChildren();
    if (!items.length) { list.append(adminNode("div","admin-empty","Пока нет уведомлений. Здесь появятся важные обновления.")); return; }
    items.forEach(item => {
      const card = adminNode("article","notification-item" + (item.read_at ? "" : " is-unread"));
      const heading = adminNode("div","notification-item-heading");
      heading.append(adminNode("b","",item.title || "Уведомление"),adminNode("time","",formatAdminDate(item.created_at)));
      card.append(heading,adminNode("p","notification-item-body",item.body || ""));
      if (!item.read_at) {
        const button = adminNode("button","notification-read-button","Отметить прочитанным");
        button.type = "button";
        button.addEventListener("click", () => markOneNotificationRead(item.id, button));
        card.append(button);
      } else {
        card.append(adminNode("span","notification-read-label","Прочитано"));
      }
      list.append(card);
    });
  };
  const loadNotifications = async () => {
    const panel = $("#notificationPanel");
    if (!panel) return;
    if (!authSession?.user) { panel.hidden = true; return; }
    panel.hidden = false;
    const version = authContextVersion, userId = authSession.user.id;
    notificationFeedback("Проверяем новые сообщения…");
    const list = $("#notificationList");
    if (list) list.replaceChildren(adminNode("div","admin-empty","Загружаем уведомления…"));
    try {
      const items = await apiRequest("/api/notifications");
      if (version !== authContextVersion || authSession?.user?.id !== userId) return;
      renderNotifications(items);
      notificationFeedback(items.length ? "Уведомления синхронизированы с вашим аккаунтом." : "Новых сообщений пока нет.");
    } catch (error) {
      if (version !== authContextVersion || authSession?.user?.id !== userId) return;
      notificationFeedback("Не удалось загрузить уведомления: " + error.message);
      if (list) list.replaceChildren(adminNode("div","admin-empty","Центр уведомлений временно недоступен."));
    }
  };
  const markOneNotificationRead = async (id, button) => {
    const version = authContextVersion, userId = authSession?.user?.id;
    if (!userId) return;
    button.disabled = true;
    try {
      await apiRequest("/api/notifications/" + encodeURIComponent(id) + "/read", {method:"POST"});
      if (version === authContextVersion && authSession?.user?.id === userId) loadNotifications();
    } catch (error) {
      if (version === authContextVersion) notificationFeedback("Не удалось отметить уведомление: " + error.message);
      button.disabled = false;
    }
  };
  $("#notificationRefresh")?.addEventListener("click", loadNotifications);
  $("#notificationReadAll")?.addEventListener("click", async event => {
    const button = event.currentTarget, version = authContextVersion, userId = authSession?.user?.id;
    if (!userId) return;
    button.disabled = true;
    try {
      await apiRequest("/api/notifications/read-all", {method:"POST"});
      if (version === authContextVersion && authSession?.user?.id === userId) loadNotifications();
    } catch (error) {
      if (version === authContextVersion) notificationFeedback("Не удалось обновить уведомления: " + error.message);
      button.disabled = false;
    }
  });

  const messagesFeedback = message => { const el = $("#messagesFeedback"); if (el) el.textContent = message; };
  const messageProfileCache = new Map();
  const messageProfilePending = new Map();
  const messageDisplayName = userId => {
    const profile = messageProfileCache.get(userId);
    return profile?.display_name || profile?.username || ("Пользователь · " + String(userId || "").slice(0, 8) + "…");
  };
  const loadMessageProfile = async userId => {
    if (!userId || messageProfileCache.has(userId)) return messageProfileCache.get(userId);
    if (messageProfilePending.has(userId)) return messageProfilePending.get(userId);
    const pending = apiRequest("/api/community/profiles/" + encodeURIComponent(userId))
      .then(profile => { messageProfileCache.set(userId, profile || {}); return profile; })
      .catch(() => { messageProfileCache.set(userId, {}); return null; })
      .finally(() => messageProfilePending.delete(userId));
    messageProfilePending.set(userId, pending);
    return pending;
  };
  const messagePartnerId = thread => thread.user_a_id === authSession?.user?.id ? thread.user_b_id : thread.user_a_id;
  const renderConversations = threads => {
    conversationsCache = Array.isArray(threads) ? threads : [];
    const list = $("#conversationList"); if (!list) return;
    list.replaceChildren();
    if (!threads.length) { list.append(adminNode("div","admin-empty","Пока нет диалогов. Начните переписку с первого сообщения.")); return; }
    threads.forEach(thread => {
      const partnerId = messagePartnerId(thread);
      const button = adminNode("button","conversation-button");
      button.type = "button";
      button.setAttribute("aria-current",String(thread.id === activeMessageThreadId));
      button.append(adminNode("b","", messageDisplayName(partnerId)));
      button.append(adminNode("small","",thread.last_message_at ? "Последнее сообщение · "+formatAdminDate(thread.last_message_at) : "Диалог создан"));
      button.addEventListener("click",()=>openConversation(thread.id,partnerId));
      loadMessageProfile(partnerId).then(()=>{const title=button.querySelector("b");if(title)title.textContent=messageDisplayName(partnerId);if(thread.id===activeMessageThreadId)$( "#conversationTitle" ).textContent="Диалог с "+messageDisplayName(partnerId);});
      list.append(button);
    });
  };
  const loadConversations = async () => {
    const panel=$("#messagesPanel");
    if(!panel)return;
    if(!authSession?.user){panel.hidden=true;return;}
    panel.hidden=false;
    const version=authContextVersion,userId=authSession.user.id;
    const list=$("#conversationList");
    if(list)list.replaceChildren(adminNode("div","admin-empty","Загружаем диалоги…"));
    loadBlockedUsers();
    try{
      const threads=await apiRequest("/api/conversations");
      if(version!==authContextVersion||authSession?.user?.id!==userId)return;
      renderConversations(Array.isArray(threads)?threads:[]);
      if(activeMessageThreadId && !(threads||[]).some(item=>item.id===activeMessageThreadId)){
        activeMessageThreadId=null;activeMessagePartnerId=null;
        $("#directMessageForm").hidden=true;
        $("#conversationTitle").textContent="Выберите диалог";
        $("#directMessageList").replaceChildren(adminNode("div","admin-empty","Выберите диалог из списка."));
      }
      messagesFeedback(threads.length ? "Диалоги загружены. Переписка доступна только её участникам." : "Создайте первый диалог.");
    }catch(error){
      if(version!==authContextVersion||authSession?.user?.id!==userId)return;
      messagesFeedback("Не удалось загрузить диалоги: "+error.message);
      if(list)list.replaceChildren(adminNode("div","admin-empty","Список диалогов временно недоступен."));
    }
  };
  const loadConversationMessages = async (threadId) => {
    const version=authContextVersion,userId=authSession?.user?.id;
    if(!userId||!threadId)return;
    const list=$("#directMessageList");
    if(list)list.replaceChildren(adminNode("div","admin-empty","Загружаем сообщения…"));
    try{
      const messages=await apiRequest("/api/conversations/"+encodeURIComponent(threadId)+"/messages");
      if(version!==authContextVersion||authSession?.user?.id!==userId||activeMessageThreadId!==threadId)return;
      list.replaceChildren();
      if(!messages.length)list.append(adminNode("div","admin-empty","Пока нет сообщений. Напишите первым."));
      messages.forEach(message=>{
        const own=message.sender_id===userId;
        const item=adminNode("article","direct-message"+(own?" is-own":""));
        item.append(adminNode("p","",message.body||""));
        item.append(adminNode("time","",formatAdminDate(message.created_at)+(message.edited_at?" · Изменено":"")+(message.read_at&&own?" · Прочитано":"")));
        if(own){
          const actions=adminNode("div","direct-message-actions");
          const edit=adminNode("button","message-action","Изменить");edit.type="button";
          edit.addEventListener("click",async()=>{
            const next=window.prompt("Изменить сообщение:",message.body||"");
            if(next===null||!next.trim()||next.trim()===message.body)return;
            try{await apiRequest("/api/messages/"+encodeURIComponent(message.id),{method:"PATCH",body:JSON.stringify({body:next.trim()})});loadConversationMessages(threadId);}
            catch(error){messagesFeedback("Не удалось изменить сообщение: "+error.message);}
          });
          const remove=adminNode("button","message-action is-danger","Удалить у себя");remove.type="button";
          remove.addEventListener("click",async()=>{
            if(!window.confirm("Скрыть это сообщение только в вашей переписке? У собеседника оно останется."))return;
            try{await apiRequest("/api/messages/"+encodeURIComponent(message.id),{method:"DELETE"});loadConversationMessages(threadId);}
            catch(error){messagesFeedback("Не удалось удалить сообщение: "+error.message);}
          });
          actions.append(edit,remove);item.append(actions);
        }
        list.append(item);
      });
      list.scrollTop=list.scrollHeight;
      await apiRequest("/api/conversations/"+encodeURIComponent(threadId)+"/read",{method:"POST"});
      if(version===authContextVersion&&authSession?.user?.id===userId)loadConversations();
    }catch(error){
      if(version===authContextVersion&&authSession?.user?.id===userId)messagesFeedback("Не удалось загрузить переписку: "+error.message);
    }
  };
  const openConversation = (threadId,partnerId) => {
    activeMessageThreadId=threadId;activeMessagePartnerId=partnerId;
    $("#conversationTitle").textContent="Диалог с "+messageDisplayName(partnerId);
    $("#directMessageForm").hidden=false;
    const blockButton=$("#blockConversationUser");if(blockButton){blockButton.hidden=false;blockButton.textContent="Заблокировать";blockButton.disabled=false;}
    renderConversations(conversationsCache);
    loadConversationMessages(threadId);
  };
  $("#blockConversationUser")?.addEventListener("click",async()=>{
    if(!activeMessagePartnerId||!authSession?.user)return;
    if(!window.confirm("Заблокировать пользователя? Он не сможет отправлять вам сообщения, и вы не сможете писать ему."))return;
    const button=$("#blockConversationUser"),version=authContextVersion;
    button.disabled=true;
    try{
      await apiRequest("/api/blocks",{method:"POST",body:JSON.stringify({user_id:activeMessagePartnerId})});
      if(version!==authContextVersion)return;
      $("#directMessageForm").hidden=true;
      messagesFeedback("Пользователь заблокирован. Переписка сохранена, новые сообщения между вами недоступны.");
      button.textContent="Заблокирован";
      loadBlockedUsers();
    }catch(error){messagesFeedback("Не удалось заблокировать пользователя: "+error.message);button.disabled=false;}
  });

  const blockedUsersStyle=document.createElement("style");
  blockedUsersStyle.textContent=".blocked-users-toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:12px;margin:12px 0 16px;padding:12px;border:1px solid var(--border);border-radius:12px}.blocked-users-select-all{display:flex;align-items:center;gap:8px;cursor:pointer}.blocked-users-selected-count{color:var(--muted);font-size:13px}.blocked-user-item{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:12px 0;border-bottom:1px solid var(--border)}.blocked-user-item span{flex:1;min-width:130px}.blocked-user-item input[type=checkbox]{width:18px;height:18px;accent-color:#a98aff}";
  document.head.appendChild(blockedUsersStyle);
  const loadBlockedUsers = async () => {
    const list=$("#blockedUsersList"); if(!list||!authSession?.user)return;
    list.replaceChildren(adminNode("div","admin-empty","Загружаем список блокировок…"));
    const version=authContextVersion,userId=authSession.user.id;
    try{
      const rows=await apiRequest("/api/blocks");
      if(version!==authContextVersion||authSession?.user?.id!==userId)return;
      list.replaceChildren();
      if(!Array.isArray(rows)||!rows.length){list.append(adminNode("div","admin-empty","Вы никого не заблокировали."));return;}
      const selectedIds=new Set();
      const toolbar=adminNode("div","blocked-users-toolbar");
      const selectAllLabel=adminNode("label","blocked-users-select-all");
      const selectAll=document.createElement("input");selectAll.type="checkbox";
      const selectAllText=adminNode("span","","Выбрать всех");
      selectAllLabel.append(selectAll,selectAllText);
      const selectedCount=adminNode("span","blocked-users-selected-count","Выбрано: 0");
      const bulkButton=adminNode("button","primary-button","Разблокировать выбранных");
      bulkButton.type="button";bulkButton.disabled=true;
      toolbar.append(selectAllLabel,selectedCount,bulkButton);list.append(toolbar);
      const updateSelection=()=>{
        selectedCount.textContent="Выбрано: "+selectedIds.size;
        bulkButton.disabled=selectedIds.size===0;
        selectAll.checked=selectedIds.size===rows.length;
        selectAll.indeterminate=selectedIds.size>0&&selectedIds.size<rows.length;
      };
      const unblockOne=async(row,item,button)=>{
        button.disabled=true;
        try{
          await apiRequest("/api/blocks",{method:"DELETE",body:JSON.stringify({user_id:row.blocked_id})});
          item.remove();selectedIds.delete(row.blocked_id);
          if(activeMessagePartnerId===row.blocked_id){
            const blockButton=$("#blockConversationUser");
            if(blockButton){blockButton.textContent="Заблокировать";blockButton.disabled=false;}
            $("#directMessageForm").hidden=false;
          }
          return true;
        }catch(error){button.disabled=false;throw error;}
      };
      const items=new Map();
      rows.forEach(row=>{
        const item=adminNode("div","blocked-user-item");
        const choice=document.createElement("input");choice.type="checkbox";choice.setAttribute("aria-label","Выбрать пользователя "+String(row.blocked_id||"").slice(0,8));
        const label=adminNode("span","",messageDisplayName(row.blocked_id));
        loadMessageProfile(row.blocked_id).then(()=>{if(item.isConnected)label.textContent=messageDisplayName(row.blocked_id);});
        const button=adminNode("button","secondary-button","Разблокировать");button.type="button";
        choice.addEventListener("change",()=>{if(choice.checked)selectedIds.add(row.blocked_id);else selectedIds.delete(row.blocked_id);updateSelection();});
        button.addEventListener("click",async()=>{
          if(!window.confirm("Разблокировать этого пользователя? Возможность переписки будет восстановлена."))return;
          try{
            await unblockOne(row,item,button);
            if(!list.querySelector(".blocked-user-item")){list.replaceChildren(adminNode("div","admin-empty","Вы никого не заблокировали."));}
            else updateSelection();
            messagesFeedback("Пользователь разблокирован. Теперь вы снова можете обмениваться сообщениями.");
          }catch(error){messagesFeedback("Не удалось разблокировать пользователя: "+error.message);}
        });
        item.append(choice,label,button);list.append(item);items.set(row.blocked_id,{row,item,button});
      });
      selectAll.addEventListener("change",()=>{
        rows.forEach(row=>{const entry=items.get(row.blocked_id);if(!entry)return;entry.item.querySelector('input[type="checkbox"]').checked=selectAll.checked;if(selectAll.checked)selectedIds.add(row.blocked_id);else selectedIds.delete(row.blocked_id);});
        updateSelection();
      });
      bulkButton.addEventListener("click",async()=>{
        const targets=rows.filter(row=>selectedIds.has(row.blocked_id));
        if(!targets.length)return;
        if(!window.confirm("Разблокировать выбранных пользователей: "+targets.length+"?"))return;
        bulkButton.disabled=true;selectAll.disabled=true;
        let success=0;const failures=[];
        for(const row of targets){
          const entry=items.get(row.blocked_id);if(!entry)continue;
          try{await unblockOne(row,entry.item,entry.button);success++;}
          catch(error){failures.push(String(row.blocked_id).slice(0,8)+": "+error.message);}
        }
        if(!list.querySelector(".blocked-user-item"))list.replaceChildren(adminNode("div","admin-empty","Вы никого не заблокировали."));
        else{selectAll.disabled=false;updateSelection();}
        if(failures.length)messagesFeedback("Разблокировано: "+success+". Не удалось: "+failures.length+". "+failures.join("; "));
        else messagesFeedback("Успешно разблокировано пользователей: "+success+".");
      });
      updateSelection();
    }catch(error){if(version===authContextVersion)list.replaceChildren(adminNode("div","admin-empty","Не удалось загрузить блокировки: "+error.message));}
  };
  $("#messagesRefresh")?.addEventListener("click",()=>{loadConversations();loadBlockedUsers();if(activeMessageThreadId)loadConversationMessages(activeMessageThreadId);});
  $("#newConversationForm")?.addEventListener("submit",async event=>{
    event.preventDefault();
    if(!authSession?.user)return;
    const form=event.currentTarget,button=form.querySelector('button[type="submit"]');
    const recipient=$("#messageRecipientId").value.trim(),body=$("#messageFirstText").value.trim();
    if(!recipient||!body)return;
    const version=authContextVersion,userId=authSession.user.id;
    button.disabled=true;messagesFeedback("Открываем защищённый диалог…");
    try{
      const sent=await apiRequest("/api/conversations/"+encodeURIComponent(recipient)+"/messages",{method:"POST",body:JSON.stringify({body})});
      if(version!==authContextVersion||authSession?.user?.id!==userId)return;
      form.reset();activeMessageThreadId=sent.thread_id;activeMessagePartnerId=recipient;
      await loadMessageProfile(recipient);
      $("#conversationTitle").textContent="Диалог с "+messageDisplayName(recipient);
      $("#directMessageForm").hidden=false;
      await loadConversations();await loadConversationMessages(activeMessageThreadId);
      messagesFeedback("Первое сообщение отправлено.");
    }catch(error){if(version===authContextVersion)messagesFeedback("Не удалось начать диалог: "+error.message);}
    finally{button.disabled=false;}
  });
  $("#directMessageForm")?.addEventListener("submit",async event=>{
    event.preventDefault();
    if(!authSession?.user||!activeMessagePartnerId)return;
    const form=event.currentTarget,button=form.querySelector('button[type="submit"]');
    const body=$("#directMessageText").value.trim();if(!body)return;
    const version=authContextVersion,userId=authSession.user.id,threadId=activeMessageThreadId;
    button.disabled=true;
    try{
      await apiRequest("/api/conversations/"+encodeURIComponent(activeMessagePartnerId)+"/messages",{method:"POST",body:JSON.stringify({body})});
      if(version!==authContextVersion||authSession?.user?.id!==userId||activeMessageThreadId!==threadId)return;
      $("#directMessageText").value="";
      await loadConversationMessages(threadId);
    }catch(error){if(version===authContextVersion)messagesFeedback("Не удалось отправить сообщение: "+error.message);}
    finally{button.disabled=false;}
  });

  const reportFeedback = message => { const el = $("#reportFeedback"); if (el) el.textContent = message; };
  $("#userReportForm")?.addEventListener("submit", async event => {
    event.preventDefault();
    if (!authSession?.user) { setAuthMode("login"); authGate.hidden = false; reportFeedback("Сначала войдите в аккаунт, чтобы отправить обращение."); return; }
    const form = event.currentTarget;
    const button = form.querySelector('button[type="submit"]');
    const version = authContextVersion;
    const description = $("#reportDescription").value.trim();
    if (description.length < 10) { reportFeedback("Добавьте немного больше подробностей (не менее 10 символов)."); return; }
    const payload = {
      category: $("#reportCategory").value,
      description,
      reported_user_id: $("#reportUserId").value.trim() || null,
      content_reference: $("#reportReference").value.trim() || null
    };
    button.disabled = true;
    reportFeedback("Отправляем обращение защищённым соединением…");
    try {
      const result = await apiRequest("/api/reports", { method: "POST", body: JSON.stringify(payload) });
      if (version !== authContextVersion) return;
      form.reset();
      reportFeedback("✓ Обращение принято. Номер: " + result.id + ". Статус: " + (result.status || "new") + ". Спасибо, что помогаете поддерживать безопасную среду.");
    } catch (error) {
      if (version === authContextVersion) reportFeedback("Не удалось отправить обращение: " + error.message);
    } finally {
      button.disabled = false;
    }
  });

  const adminFeedback = message => { const el = $("#adminFeedback"); if (el) el.textContent = message; };
  const adminNode = (tag, className, value) => { const el = document.createElement(tag); if (className) el.className = className; if (value !== undefined) el.textContent = value; return el; };
  const formatAdminDate = value => { if (!value) return "Без срока"; const date = new Date(value); return Number.isNaN(date.getTime()) ? value : date.toLocaleString("ru-RU"); };
  const loadAdminWorkspace = async () => {
    const reportsList = $("#adminReportsList"), suspensionsList = $("#adminSuspensionsList");
    if (!authSession?.user || !$("#adminPanel") || $("#adminPanel").hidden) return;
    adminFeedback("Обновляем данные модерации…");
    if (reportsList) reportsList.replaceChildren(adminNode("div","admin-empty","Загружаем жалобы…"));
    if (suspensionsList) suspensionsList.replaceChildren(adminNode("div","admin-empty","Загружаем ограничения…"));
    const version = authContextVersion;
    try {
      const [reports, suspensions] = await Promise.all([
        apiRequest("/api/admin/reports"),
        apiRequest("/api/admin/suspensions")
      ]);
      if (version !== authContextVersion || !authSession?.user) return;
      renderAdminReports(Array.isArray(reports) ? reports : []);
      renderAdminSuspensions(Array.isArray(suspensions) ? suspensions : []);
      adminFeedback("Данные обновлены. Действия модерации записываются в журнал.");
    } catch (error) {
      if (version !== authContextVersion) return;
      adminFeedback("Не удалось загрузить данные: " + error.message);
      if (reportsList) reportsList.replaceChildren(adminNode("div","admin-empty","Список жалоб временно недоступен."));
      if (suspensionsList) suspensionsList.replaceChildren(adminNode("div","admin-empty","Список ограничений временно недоступен."));
    }
  };
  const renderAdminReports = reports => {
    const list = $("#adminReportsList"); if (!list) return;
    $("#adminReportCount").textContent = String(reports.length);
    list.replaceChildren();
    if (!reports.length) { list.append(adminNode("div","admin-empty","Новых обращений нет.")); return; }
    reports.forEach(report => {
      const card = adminNode("article","admin-item");
      const head = adminNode("div","admin-item-head");
      head.append(adminNode("b","","Жалоба · " + (report.category || "Без категории")),adminNode("span","admin-status",report.status || "new"));
      card.append(head);
      card.append(adminNode("p","admin-item-meta","Создана: "+formatAdminDate(report.created_at)+" · Автор: "+(report.reporter_user_id || "не указан")));
      if (report.reported_user_id) card.append(adminNode("p","admin-item-meta","Указанный пользователь: "+report.reported_user_id));
      card.append(adminNode("p","admin-item-text",report.description || "Описание не указано."));
      if (report.content_reference) card.append(adminNode("p","admin-item-meta","Ссылка/идентификатор материала: "+report.content_reference));
      const note = document.createElement("textarea"); note.rows=2; note.maxLength=2000; note.placeholder="Заметка модератора (необязательно)"; note.value=report.moderator_note || ""; note.className="admin-note";
      const actions = adminNode("div","admin-item-actions");
      const status = document.createElement("select"); status.className="admin-status-select"; status.setAttribute("aria-label","Статус жалобы");
      [["reviewing","На рассмотрении"],["resolved","Решена"],["rejected","Отклонена"]].forEach(([value,label])=>{const option=document.createElement("option");option.value=value;option.textContent=label;status.append(option);});
      status.value=["reviewing","resolved","rejected"].includes(report.status)?report.status:"reviewing";
      const save=adminNode("button","secondary-button","Сохранить решение");save.type="button";
      save.addEventListener("click",async()=>{
        save.disabled=true;
        try { await apiRequest("/api/admin/reports/"+encodeURIComponent(report.id),{method:"PATCH",body:JSON.stringify({status:status.value,moderator_note:note.value.trim()||null})}); adminFeedback("Решение по жалобе сохранено."); await loadAdminWorkspace(); }
        catch(error){adminFeedback("Не удалось сохранить решение: "+error.message);save.disabled=false;}
      });
      actions.append(status,save); card.append(note,actions); list.append(card);
    });
  };
  const renderAdminSuspensions = suspensions => {
    const list=$("#adminSuspensionsList");if(!list)return;
    $("#adminSuspensionCount").textContent=String(suspensions.length);
    list.replaceChildren();
    if(!suspensions.length){list.append(adminNode("div","admin-empty","Ограничений пока нет."));return;}
    suspensions.forEach(item=>{
      const card=adminNode("article","admin-item");
      const head=adminNode("div","admin-item-head");
      const scopeLabel={platform:"Вся платформа",assistant:"Кати",community:"Сообщество"}[item.scope]||item.scope;
      head.append(adminNode("b","",scopeLabel),adminNode("span","admin-status",item.revoked_at?"Отменено":item.expires_at && new Date(item.expires_at)<=new Date()?"Истекло":"Активно"));
      card.append(head,adminNode("p","admin-item-meta","Пользователь: "+item.user_id),adminNode("p","admin-item-text",item.reason||"Причина не указана"),adminNode("p","admin-item-meta","Создано: "+formatAdminDate(item.created_at)+" · До: "+formatAdminDate(item.expires_at)));
      if(!item.revoked_at && (!item.expires_at || new Date(item.expires_at)>new Date())){
        const revoke=adminNode("button","secondary-button","Отменить ограничение");revoke.type="button";
        revoke.addEventListener("click",async()=>{if(!confirm("Отменить это ограничение доступа?"))return;revoke.disabled=true;try{await apiRequest("/api/admin/suspensions/revoke",{method:"POST",body:JSON.stringify({suspension_id:item.id})});adminFeedback("Ограничение отменено.");await loadAdminWorkspace();}catch(error){adminFeedback("Не удалось отменить: "+error.message);revoke.disabled=false;}});
        card.append(revoke);
      }
      list.append(card);
    });
  };
  $("#adminRefresh")?.addEventListener("click",loadAdminWorkspace);
  $("#adminSuspensionForm")?.addEventListener("submit",async event=>{
    event.preventDefault();
    const button=$("#adminSuspensionForm button[type=submit]");
    const userId=$("#suspensionUserId").value.trim(), reason=$("#suspensionReason").value.trim(), expiry=$("#suspensionExpiry").value;
    if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(userId)){adminFeedback("Проверьте UUID пользователя — нужен полный идентификатор Supabase Auth.");return;}
    if(authSession?.user?.id===userId){adminFeedback("Нельзя ограничить собственный аккаунт.");return;}
    const payload={user_id:userId,reason,scope:$("#suspensionScope").value,expires_at:expiry?new Date(expiry).toISOString():null};
    button.disabled=true;
    try{await apiRequest("/api/admin/suspensions",{method:"POST",body:JSON.stringify(payload)});$("#adminSuspensionForm").reset();adminFeedback("Ограничение создано и записано в журнал.");await loadAdminWorkspace();}
    catch(error){adminFeedback("Не удалось создать ограничение: "+error.message);}
    finally{button.disabled=false;}
  });
  if (authSession?.user) setTimeout(loadAccountRole, 0);
  const labels = {guestspace:"Гостевое пространство",account:"Личный кабинет",rules:"Правила и безопасность",home:"Главная",create:"Создать видео",movie:"Миникиностудия",editor:"Видеоредактор",prompts:"Prompt Studio",library:"Медиатека",voice:"Голос и музыка",scenes:"Сценарий и сцены",assistant:"Кати",guide:"Путеводитель",about:"О студии",settings:"Настройки"};

  function navigate(view) {
    if (!labels[view]) return;
    $$(".view").forEach(el => el.classList.toggle("active", el.id === "view-" + view));
    $$(".nav-item[data-view]").forEach(el => el.classList.toggle("active", el.dataset.view === view));
    $("#crumbCurrent").textContent = labels[view];
    $("#sidebar").classList.remove("open");
    window.location.hash = view === "home" ? "" : view;
    if(view==="guestspace" && typeof renderGuestSpace==="function")renderGuestSpace();
    if (view === "library" && typeof loadMediaLibrary === "function") loadMediaLibrary(true);
    window.scrollTo({top:0,behavior:"smooth"});
  }

  $$(".nav-item[data-view]").forEach(btn => btn.addEventListener("click", () => navigate(btn.dataset.view)));
  $$("[data-go]").forEach(btn => btn.addEventListener("click", () => navigate(btn.dataset.go)));
  $(".profile").addEventListener("click", () => navigate("account"));
  $("#topAvatar")?.addEventListener("click", () => navigate("account"));
  $("#accountLogin").addEventListener("click", () => setAuthMode("login"));
  $("#accountLogout").addEventListener("click", async () => { if (supabaseClient) await supabaseClient.auth.signOut(); });
  $("#mobileMenu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
  document.addEventListener("click", event => {
    if (window.innerWidth <= 720 && !event.target.closest("#sidebar") && !event.target.closest("#mobileMenu")) $("#sidebar").classList.remove("open");
  });

  const initial = location.hash.replace("#","");
  if (labels[initial]) navigate(initial);

  $("#themeToggle").addEventListener("click", () => {
    document.body.classList.toggle("light");
    const light = document.body.classList.contains("light");
    localStorage.setItem("pwa-studio-theme", light ? "light" : "dark");
    $("#themeToggle").textContent = light ? "☾" : "☼";
  });
  if (localStorage.getItem("pwa-studio-theme") === "light") {
    document.body.classList.add("light");
    $("#themeToggle").textContent = "☾";
  }
  const videoTitlesKey = "pwa-studio-video-show-titles";
  const videoTitleControls = [$("#showVideoTitles"), $("#editorShowVideoTitles")].filter(Boolean);
  const savedVideoTitles = localStorage.getItem(videoTitlesKey);
  videoTitleControls.forEach(control => {
    control.checked = savedVideoTitles === null ? true : savedVideoTitles === "true";
    control.addEventListener("change", () => {
      localStorage.setItem(videoTitlesKey, String(control.checked));
      videoTitleControls.forEach(other => { if (other !== control) other.checked = control.checked; });
    });
  });

  $("#quickCreate").addEventListener("submit", event => {
    event.preventDefault();
    $("#topic").value = $("#quickTopic").value.trim();
    navigate("create");
  });

  $("#prepareIdea").addEventListener("click", () => {
    if (!authSession?.user) { setAuthMode("signup"); setAuthMessage("Войдите, чтобы создавать и сохранять материалы."); return; }
    const topic = $("#topic").value.trim();
    $("#createFeedback").textContent = topic
      ? "Идея сохранена в форме. Следующий этап — подключение AI-сценариста и генерации сцен."
      : "Сначала напишите тему или идею будущего видео.";
  });

  let promptMediaAssets = [];
  let promptMediaLinks = [];
  const promptMediaPanel = $("#promptMediaPanel");
  const promptMediaStatus = $("#promptMediaStatus");
  const loadPromptMediaPages = async path => {
    const rows = [];
    for (let offset = 0; ; offset += 100) {
      const page = await apiRequest(path + (path.includes("?") ? "&" : "?") + "limit=100&offset=" + offset);
      if (!Array.isArray(page)) throw new Error("Сервер вернул неверный формат медиатеки.");
      rows.push(...page);
      if (page.length < 100) return rows;
    }
  };
  const renderPromptMediaPicker = () => {
    if (!promptMediaPanel) return;
    promptMediaPanel.replaceChildren();
    const search = document.createElement("input");
    search.type = "search"; search.className = "prompt-media-search";
    search.placeholder = "Найти материал по названию…";
    search.setAttribute("aria-label", "Поиск материалов для Prompt Studio");
    const list = document.createElement("div"); list.className = "prompt-media-list";
    const renderRows = () => {
      list.replaceChildren();
      const query = search.value.trim().toLocaleLowerCase();
      const filtered = promptMediaAssets.filter(asset => String(asset.file_name || "").toLocaleLowerCase().includes(query));
      if (!filtered.length) {
        const empty = document.createElement("p"); empty.className = "helper-text";
        empty.textContent = query ? "Ничего не найдено." : "В активной медиатеке пока нет материалов.";
        list.append(empty); return;
      }
      filtered.forEach(asset => {
        const link = promptMediaLinks.find(item => item.asset_id === asset.id);
        const row = document.createElement("label"); row.className = "prompt-media-row";
        const checkbox = document.createElement("input"); checkbox.type = "checkbox"; checkbox.checked = !!link;
        checkbox.setAttribute("aria-label", "Использовать " + (asset.file_name || "материал"));
        const info = document.createElement("span"); info.className = "prompt-media-info";
        const name = document.createElement("b"); name.textContent = asset.file_name || "Материал без названия";
        const meta = document.createElement("small"); meta.textContent = (asset.mime_type || asset.file_type || "Файл") + (asset.file_size_bytes ? " · " + Math.round(asset.file_size_bytes / 1024) + " КБ" : "");
        info.append(name, meta); row.append(checkbox, info); list.append(row);
        checkbox.addEventListener("change", async () => {
          checkbox.disabled = true;
          try {
            if (checkbox.checked) {
              const created = await apiRequest("/api/media/links", {method:"POST",body:JSON.stringify({
                asset_id:asset.id, workspace_key:"prompt_studio", relation_type:"reference",
                metadata:{label:asset.file_name || "Prompt Studio reference"}
              })});
              if (!promptMediaLinks.some(item => item.id === created.id)) promptMediaLinks.push(created);
            } else if (link) {
              await apiRequest("/api/media/links/" + encodeURIComponent(link.id), {method:"DELETE"});
              promptMediaLinks = promptMediaLinks.filter(item => item.id !== link.id);
            }
            promptMediaStatus.textContent = "Прикреплено материалов: " + promptMediaLinks.length + ".";
            renderRows();
          } catch (error) {
            checkbox.checked = !checkbox.checked;
            promptMediaStatus.textContent = error.message || "Не удалось изменить список материалов.";
          } finally { checkbox.disabled = false; }
        });
      });
    };
    search.addEventListener("input", renderRows);
    promptMediaPanel.append(search, list); renderRows();
  };
  $("#openPromptMediaPicker")?.addEventListener("click", async () => {
    if (!authSession?.access_token) {
      setAuthMode("signup"); setAuthMessage("Войдите в аккаунт, чтобы использовать личную медиатеку.");
      return;
    }
    const button = $("#openPromptMediaPicker");
    button.disabled = true; promptMediaStatus.textContent = "Загружаем вашу медиатеку…";
    try {
      const [assets, links] = await Promise.all([
        loadPromptMediaPages("/api/media/assets?archived_only=false"),
        loadPromptMediaPages("/api/media/links?workspace_key=prompt_studio")
      ]);
      promptMediaAssets = assets; promptMediaLinks = links;
      renderPromptMediaPicker();
      promptMediaStatus.textContent = "Загружено материалов: " + assets.length + ". Выберите нужные файлы.";
    } catch (error) { promptMediaStatus.textContent = error.message || "Не удалось загрузить медиатеку."; }
    finally { button.disabled = false; }
  });

  let editorMediaAssets = [];
  let editorMediaLinks = [];
  const editorMediaPanel = $("#editorMediaPanel");
  const editorMediaStatus = $("#editorMediaStatus");
  $("#openEditorMediaPicker")?.addEventListener("click", async () => {
    if (!authSession?.access_token) {
      setAuthMode("signup"); setAuthMessage("Войдите в аккаунт, чтобы использовать личную медиатеку.");
      return;
    }
    const button = $("#openEditorMediaPicker");
    button.disabled = true; editorMediaStatus.textContent = "Загружаем материалы…";
    try {
      const loadPages = async path => {
        const rows = [];
        for (let offset = 0; ; offset += 100) {
          const page = await apiRequest(path + (path.includes("?") ? "&" : "?") + "limit=100&offset=" + offset);
          if (!Array.isArray(page)) throw new Error("Сервер вернул неверный формат медиатеки.");
          rows.push(...page); if (page.length < 100) return rows;
        }
      };
      const [assets, links] = await Promise.all([
        loadPages("/api/media/assets?archived_only=false"),
        loadPages("/api/media/links?workspace_key=editor")
      ]);
      editorMediaAssets = assets; editorMediaLinks = links;
      editorMediaPanel.replaceChildren();
      const search = document.createElement("input"); search.type = "search";
      search.className = "prompt-media-search"; search.placeholder = "Найти материал по названию…";
      search.setAttribute("aria-label", "Поиск материалов для видеоредактора");
      const list = document.createElement("div"); list.className = "prompt-media-list";
      const render = () => {
        list.replaceChildren();
        const query = search.value.trim().toLocaleLowerCase();
        const rows = editorMediaAssets.filter(asset => String(asset.file_name || "").toLocaleLowerCase().includes(query));
        if (!rows.length) { const empty=document.createElement("p");empty.className="helper-text";empty.textContent="Материалы не найдены.";list.append(empty);return; }
        rows.forEach(asset => {
          const existing = editorMediaLinks.find(link => link.asset_id === asset.id);
          const row=document.createElement("div");row.className="prompt-media-row";
          const checkbox=document.createElement("input");checkbox.type="checkbox";checkbox.checked=!!existing;
          checkbox.setAttribute("aria-label","Добавить в монтажный проект: "+(asset.file_name||"материал"));
          const info=document.createElement("span");info.className="prompt-media-info";
          const name=document.createElement("b");name.textContent=asset.file_name||"Материал без названия";
          const meta=document.createElement("small");meta.textContent=(asset.mime_type||asset.file_type||"Файл")+(existing?" · прикреплён как "+existing.relation_type:"");
          const relation=document.createElement("select");relation.setAttribute("aria-label","Роль материала");
          [["input","Исходник"],["reference","Референс"],["soundtrack","Звуковая дорожка"],["cover","Обложка"]].forEach(([value,label])=>{const option=document.createElement("option");option.value=value;option.textContent=label;relation.append(option);});
          if(existing){relation.value=existing.relation_type;relation.disabled=true;}
          info.append(name,meta);row.append(checkbox,info,relation);list.append(row);
          checkbox.addEventListener("change",async()=>{
            checkbox.disabled=true;relation.disabled=true;
            try{
              if(checkbox.checked){
                const created=await apiRequest("/api/media/links",{method:"POST",body:JSON.stringify({asset_id:asset.id,workspace_key:"editor",relation_type:relation.value,metadata:{label:asset.file_name||"Editor media"}})});
                if(!editorMediaLinks.some(link=>link.id===created.id))editorMediaLinks.push(created);
              }else if(existing){
                await apiRequest("/api/media/links/"+encodeURIComponent(existing.id),{method:"DELETE"});
                editorMediaLinks=editorMediaLinks.filter(link=>link.id!==existing.id);
              }
              editorMediaStatus.textContent="Материалов в монтажном проекте: "+editorMediaLinks.length+".";
              render();
            }catch(error){checkbox.checked=!checkbox.checked;relation.disabled=!!existing;editorMediaStatus.textContent=error.message||"Не удалось изменить связь.";}
            finally{checkbox.disabled=false;}
          });
        });
      };
      search.addEventListener("input",render);editorMediaPanel.append(search,list);render();
      editorMediaStatus.textContent="Загружено материалов: "+assets.length+". Прикреплено: "+links.length+".";
    }catch(error){editorMediaStatus.textContent=error.message||"Не удалось загрузить медиатеку.";}
    finally{button.disabled=false;}
  });

  // Shared, owner-scoped media picker used by the video and audio workspaces.
  const bindWorkspaceMediaPicker = ({buttonId,panelId,statusId,workspaceKey,workspaceSelectId=null,relations}) => {
    const button=$("#"+buttonId), panel=$("#"+panelId), status=$("#"+statusId);
    if(!button||!panel||!status)return;
    let assets=[], links=[];
    const loadPages=async path=>{
      const rows=[];
      for(let offset=0;;offset+=100){
        const page=await apiRequest(path+(path.includes("?")?"&":"?")+"limit=100&offset="+offset);
        if(!Array.isArray(page))throw new Error("Сервер вернул неверный формат медиатеки.");
        rows.push(...page);if(page.length<100)return rows;
      }
    };
    button.addEventListener("click",async()=>{
      if(!authSession?.access_token){setAuthMode("signup");setAuthMessage("Войдите в аккаунт, чтобы использовать личную медиатеку.");return;}
      button.disabled=true;status.textContent="Загружаем материалы…";
      try{
        const key=workspaceSelectId?$("#"+workspaceSelectId).value:workspaceKey;
        const [loadedAssets,loadedLinks]=await Promise.all([
          loadPages("/api/media/assets?archived_only=false"),
          loadPages("/api/media/links?workspace_key="+encodeURIComponent(key))
        ]);
        assets=loadedAssets;links=loadedLinks;panel.replaceChildren();
        const controls=document.createElement("div");controls.className="media-library-controls";
        const search=document.createElement("input");search.type="search";search.className="prompt-media-search";
        search.placeholder="Найти материал по названию…";search.setAttribute("aria-label","Поиск материалов");
        const relation=document.createElement("select");relation.className="prompt-media-search";relation.setAttribute("aria-label","Тип связи");
        relations.forEach(([value,label])=>{const option=document.createElement("option");option.value=value;option.textContent=label;relation.append(option);});
        controls.append(search,relation);
        const list=document.createElement("div");list.className="prompt-media-list";
        const render=()=>{
          list.replaceChildren();const query=search.value.trim().toLocaleLowerCase();
          const filtered=assets.filter(asset=>String(asset.file_name||"").toLocaleLowerCase().includes(query));
          if(!filtered.length){const empty=document.createElement("p");empty.className="helper-text";empty.textContent="Материалы не найдены.";list.append(empty);return;}
          filtered.forEach(asset=>{
            const existing=links.find(link=>link.asset_id===asset.id&&!link.project_id&&link.relation_type===relation.value);
            const anyExisting=links.filter(link=>link.asset_id===asset.id&&!link.project_id);
            const row=document.createElement("label");row.className="prompt-media-row";
            const checkbox=document.createElement("input");checkbox.type="checkbox";checkbox.checked=!!existing;
            const info=document.createElement("span");info.className="prompt-media-info";
            const name=document.createElement("b");name.textContent=asset.file_name||"Материал без названия";
            const meta=document.createElement("small");meta.textContent=(asset.mime_type||asset.file_type||"Файл")+(anyExisting.length?" · связей: "+anyExisting.map(link=>link.relation_type).join(", "):"");
            info.append(name,meta);row.append(checkbox,info);list.append(row);
            checkbox.addEventListener("change",async()=>{
              checkbox.disabled=true;
              try{
                if(checkbox.checked){
                  const created=await apiRequest("/api/media/links",{method:"POST",body:JSON.stringify({asset_id:asset.id,workspace_key:key,relation_type:relation.value,metadata:{label:asset.file_name||"Workspace media"}})});
                  if(!links.some(link=>link.id===created.id))links.push(created);
                }else if(existing){
                  await apiRequest("/api/media/links/"+encodeURIComponent(existing.id),{method:"DELETE"});
                  links=links.filter(link=>link.id!==existing.id);
                }
                status.textContent="Материалов: "+assets.length+" · связей в мастерской: "+links.length+".";
                render();
              }catch(error){checkbox.checked=!checkbox.checked;status.textContent=error.message||"Не удалось изменить связь.";}
              finally{checkbox.disabled=false;}
            });
          });
        };
        search.addEventListener("input",render);relation.addEventListener("change",render);
        panel.append(controls,list);render();
        status.textContent="Загружено материалов: "+assets.length+". Выберите файлы и тип связи.";
      }catch(error){status.textContent=error.message||"Не удалось загрузить медиатеку.";}
      finally{button.disabled=false;}
    });
    if(workspaceSelectId)$("#"+workspaceSelectId)?.addEventListener("change",()=>{panel.replaceChildren();status.textContent="Нажмите «Выбрать материалы», чтобы загрузить выбранную мастерскую.";});
  };
  bindWorkspaceMediaPicker({
    buttonId:"openVideoStudioMediaPicker",panelId:"videoStudioMediaPanel",statusId:"videoStudioMediaStatus",workspaceKey:"video_studio",workspaceSelectId:"createVideoMediaWorkspace",
    relations:[["input","Исходник"],["reference","Референс"],["cover","Обложка"],["soundtrack","Звуковая дорожка"],["output","Результат"]]
  });
  bindWorkspaceMediaPicker({
    buttonId:"openAudioStudioMediaPicker",panelId:"audioStudioMediaPanel",statusId:"audioStudioMediaStatus",workspaceKey:"audio_studio",workspaceSelectId:"audioMediaWorkspace",
    relations:[["input","Аудиоисточник"],["reference","Референс"],["attachment","Вложение"],["soundtrack","Музыка"],["output","Результат"]]
  });
  const storyboardSelect = $("#storyboardProjectSelect");
  const storyboardList = $("#storyboardSceneList");
  const storyboardStatus = $("#storyboardStatus");
  const storyboardCharacterList = $("#storyboardCharacterList");
  let storyboardAssets = null;
  const storyboardSave = project => {
    const projects = movieRead();
    const index = projects.findIndex(item => item.id === project.id);
    if (index < 0) projects.unshift(project); else projects[index] = project;
    project.updatedAt = new Date().toISOString();
    if (movieWrite(projects)) { renderMovieProjects(); storyboardStatus.textContent = "✓ Изменения раскадровки сохранены."; }
    else storyboardStatus.textContent = "Не удалось сохранить изменения. Проверьте память устройства.";
  };
  const storyboardCurrent = () => movieRead().find(item => item.id === storyboardSelect.value) || null;
  const storyboardLoadPages = async path => {
    const rows=[];
    for(let offset=0;;offset+=100){const page=await apiRequest(path+(path.includes("?")?"&":"?")+"limit=100&offset="+offset);if(!Array.isArray(page))throw new Error("Сервер вернул неверный формат медиатеки.");rows.push(...page);if(page.length<100)return rows;}
  };
  const renderStoryboardCharacters = project => {
    if (!storyboardCharacterList) return;
    storyboardCharacterList.replaceChildren();
    if (!Array.isArray(project.charactersData)) project.charactersData = [];
    project.charactersData.forEach((character, index) => {
      const card = document.createElement("article");
      card.className = "storyboard-character-card";
      const heading = document.createElement("h3");
      heading.textContent = character.name || "Новый персонаж";
      const remove = document.createElement("button");
      remove.type = "button"; remove.className = "secondary-button"; remove.textContent = "Удалить";
      remove.addEventListener("click", async () => {
        if (!window.confirm("Удалить карточку персонажа и снять её связи с референсными изображениями? Сами изображения останутся в Медиатеке. Сцены сохранятся.")) return;
        remove.disabled = true;
        try {
          if (authSession?.access_token && isUuid(project.id)) {
            const links = await storyboardLoadPages("/api/media/links?workspace_key=character_studio&project_id=" + encodeURIComponent(project.id) + "&include_archived=true");
            const characterLinks = links.filter(link => String(link.metadata?.note || "") === "character:" + character.id);
            for (const link of characterLinks) {
              await apiRequest("/api/media/links/" + encodeURIComponent(link.id), {method:"DELETE"});
            }
          }
          project.charactersData.splice(index, 1);
          const remaining = new Set(project.charactersData.map(item => item.id));
          (project.scenes || []).forEach(scene => { scene.character_ids = (Array.isArray(scene.character_ids) ? scene.character_ids : []).filter(id => remaining.has(id)); });
          storyboardSave(project); renderStoryboard();
        } catch (error) {
          remove.disabled = false;
          storyboardStatus.textContent = error.message || "Не удалось снять связи персонажа. Карточка оставлена без изменений.";
        }
      });
      const top = document.createElement("div"); top.className = "storyboard-character-head"; top.append(heading, remove); card.append(top);
      const fields = [
        ["name","Имя персонажа","Например, Астра","input",120],
        ["role","Роль в истории","Главная героиня, наставник…","input",300],
        ["appearance","Постоянная внешность","Лицо, возрастной образ, волосы, глаза, телосложение, отличительные черты…","textarea",1800],
        ["wardrobe","Одежда и постоянные детали","Основной костюм, цвета, украшения, предметы, которые не меняются…","textarea",1200],
        ["personality","Характер и поведение","Манера двигаться, привычки, темперамент…","textarea",1000],
        ["voice","Голос и речь","Язык, тембр, темп, акцент, манера речи. Не является подключённым голосовым профилем.","textarea",1000],
        ["continuity_notes","Правила непрерывности образа","Что должно оставаться неизменным между сценами и фильмами…","textarea",1200]
      ];
      fields.forEach(([key,label,placeholder,type,max]) => {
        const wrap=document.createElement("label"); wrap.className="storyboard-field";
        wrap.append(document.createTextNode(label));
        const input=document.createElement(type==="textarea"?"textarea":"input");
        if(type==="textarea") input.rows=2;
        input.maxLength=max; input.value=String(character[key]||""); input.placeholder=placeholder;
        input.addEventListener("change",()=>{character[key]=input.value.trim(); storyboardSave(project); if(key==="name") heading.textContent=character.name||"Новый персонаж";});
        wrap.append(input); card.append(wrap);
      });
      const referenceTools=document.createElement("div");referenceTools.className="storyboard-character-references";
      const referenceButton=document.createElement("button");referenceButton.type="button";referenceButton.className="secondary-button";referenceButton.textContent="＋ Референсы внешности из Медиатеки";
      const referenceStatus=document.createElement("p");referenceStatus.className="helper-text";referenceStatus.textContent=Array.isArray(character.reference_asset_ids)&&character.reference_asset_ids.length?"Сохранено референсов: "+character.reference_asset_ids.length+".":"Референсные изображения ещё не выбраны.";
      const referencePanel=document.createElement("div");referencePanel.className="storyboard-character-reference-list";
      referenceButton.addEventListener("click",async()=>{
        if(!authSession?.access_token){referenceStatus.textContent="Войдите в аккаунт, чтобы прикреплять облачные референсы.";return;}
        if(!isUuid(project.id)){referenceStatus.textContent="Сначала сохраните проект в облаке, затем прикрепляйте референсы.";return;}
        referenceButton.disabled=true;referenceStatus.textContent="Загружаем изображения из Медиатеки…";
        try{
          const [assets,links]=await Promise.all([
            storyboardLoadPages("/api/media/assets?archived_only=false"),
            storyboardLoadPages("/api/media/links?workspace_key=character_studio&project_id="+encodeURIComponent(project.id))
          ]);
          storyboardAssets=assets;
          const refs=links.filter(link=>String(link.metadata?.note||"")==="character:"+character.id&&link.relation_type==="reference");
          const currentReferenceIds=Array.isArray(character.reference_asset_ids)?character.reference_asset_ids:[];
          const latestReferenceIds=refs.map(link=>link.asset_id);
          if(currentReferenceIds.length!==latestReferenceIds.length||currentReferenceIds.some((id,i)=>id!==latestReferenceIds[i])){
            character.reference_asset_ids=latestReferenceIds;
            storyboardSave(project);
          }
          referencePanel.replaceChildren();
          const images=assets.filter(asset=>String(asset.mime_type||asset.file_type||"").toLowerCase().startsWith("image/"));
          if(!images.length){referencePanel.textContent="В Медиатеке пока нет изображений. Сначала загрузите портрет или референс героя.";referenceStatus.textContent="Изображений для выбора нет.";return;}
          images.forEach(asset=>{
            const existing=refs.find(link=>link.asset_id===asset.id);
            const row=document.createElement("label");row.className="storyboard-character-reference-row";
            const check=document.createElement("input");check.type="checkbox";check.checked=!!existing;
            const info=document.createElement("span");info.textContent=asset.file_name||"Изображение без названия";
            row.append(check,info);referencePanel.append(row);
            check.addEventListener("change",async()=>{
              check.disabled=true;
              try{
                if(check.checked){
                  await apiRequest("/api/media/links",{method:"POST",body:JSON.stringify({asset_id:asset.id,project_id:project.id,workspace_key:"character_studio",relation_type:"reference",metadata:{label:asset.file_name||"Character appearance reference",note:"character:"+character.id}})});
                }else if(existing){
                  await apiRequest("/api/media/links/"+encodeURIComponent(existing.id),{method:"DELETE"});
                }
                referenceButton.disabled=false;referenceButton.click();
              }catch(error){check.checked=!check.checked;referenceStatus.textContent=error.message||"Не удалось изменить референсы.";}
              finally{check.disabled=false;}
            });
          });
          referenceStatus.textContent="Выберите одно или несколько изображений. Файлы остаются в вашей Медиатеке; связь хранит только ID и подпись.";
        }catch(error){referenceStatus.textContent=error.message||"Не удалось загрузить референсы.";}
        finally{referenceButton.disabled=false;}
      });
      referenceTools.append(referenceButton,referenceStatus,referencePanel);card.append(referenceTools);
      storyboardCharacterList.append(card);
    });
    if (!project.charactersData.length) {
      const empty=document.createElement("p"); empty.className="helper-text";
      empty.textContent="Добавьте карточки героев: здесь хранится их постоянная внешность, одежда, характер и голос для сохранения единого образа.";
      storyboardCharacterList.append(empty);
    }
  };
  const renderStoryboard = () => {
    const projects=movieRead(), selected=storyboardSelect.value;
    storyboardSelect.replaceChildren();
    const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent="Выберите проект…";storyboardSelect.append(placeholder);
    projects.forEach(project=>{const option=document.createElement("option");option.value=project.id;option.textContent=project.name||"Без названия";storyboardSelect.append(option);});
    storyboardSelect.value=projects.some(project=>project.id===selected)?selected:(projects[0]?.id||"");
    const project=storyboardCurrent();storyboardList.replaceChildren();$("#addStoryboardScene").disabled=!project;$("#addStoryboardCharacter").disabled=!project;
    if(!project){const empty=document.createElement("p");empty.className="helper-text";empty.textContent="Пока нет проектов. Нажмите «Новый проект», чтобы начать раскадровку.";storyboardList.append(empty);return;}
    if(!Array.isArray(project.scenes))project.scenes=[];
    if(!Array.isArray(project.charactersData))project.charactersData=[];
    renderStoryboardCharacters(project);
    project.scenes.forEach((scene,index)=>{
      if(!Array.isArray(scene.character_ids))scene.character_ids=[];
      const card=document.createElement("article");card.className="storyboard-scene-card";
      const head=document.createElement("div");head.className="storyboard-scene-head";
      const heading=document.createElement("h3");heading.textContent="Сцена "+(index+1);
      const actions=document.createElement("div");actions.className="storyboard-scene-actions";
      const up=document.createElement("button");up.type="button";up.className="secondary-button";up.textContent="↑";up.disabled=index===0;up.setAttribute("aria-label","Переместить сцену вверх");
      const down=document.createElement("button");down.type="button";down.className="secondary-button";down.textContent="↓";down.disabled=index===project.scenes.length-1;down.setAttribute("aria-label","Переместить сцену вниз");
      const remove=document.createElement("button");remove.type="button";remove.className="secondary-button";remove.textContent="Удалить";
      up.addEventListener("click",()=>{[project.scenes[index-1],project.scenes[index]]=[project.scenes[index],project.scenes[index-1]];storyboardSave(project);renderStoryboard();});
      down.addEventListener("click",()=>{[project.scenes[index+1],project.scenes[index]]=[project.scenes[index],project.scenes[index+1]];storyboardSave(project);renderStoryboard();});
      remove.addEventListener("click",async()=>{
        if(!window.confirm("Удалить эту сцену и снять только её связи с материалами? Сами файлы останутся в Медиатеке."))return;
        remove.disabled=true;
        try{
          if(authSession?.access_token&&isUuid(project.id)&&scene.id){
            const links=await storyboardLoadPages("/api/media/links?workspace_key=script_scenes&project_id="+encodeURIComponent(project.id)+"&include_archived=true");
            const sceneLinks=links.filter(link=>String(link.metadata?.note||"")==="scene:"+scene.id);
            for(const link of sceneLinks){
              await apiRequest("/api/media/links/"+encodeURIComponent(link.id),{method:"DELETE"});
            }
          }
          project.scenes.splice(index,1);
          storyboardSave(project);
          renderStoryboard();
        }catch(error){
          remove.disabled=false;
          storyboardStatus.textContent=error.message||"Не удалось снять связи сцены. Сцена оставлена без изменений.";
        }
      });
      actions.append(up,down,remove);head.append(heading,actions);card.append(head);
      const fields=[["title","Название сцены","Например, Встреча у старого маяка","input"],["description","Действие и диалоги","Что происходит? Что говорят персонажи?","textarea"],["visual_prompt","Визуальный образ / промт","Внешность, окружение, свет, атмосфера…","textarea"],["camera","Кадр и движение камеры","Крупный план, общий план, движение…","input"],["characters","Персонажи","Кто участвует в этой сцене?","input"],["voice","Голос и реплики","Голос персонажа, язык, манера речи, текст…","textarea"],["soundtrack","Музыка и звуки","Музыкальная тема, шумы, эффекты…","input"]];
      fields.forEach(([key,label,placeholder,type])=>{const wrap=document.createElement("label");wrap.className="storyboard-field";wrap.append(document.createTextNode(label));const field=document.createElement(type==="textarea"?"textarea":"input");if(type==="textarea")field.rows=2;field.value=String(scene[key]||"");field.placeholder=placeholder;field.maxLength=key==="description"||key==="visual_prompt"||key==="voice"?3000:500;field.addEventListener("change",()=>{scene[key]=field.value;storyboardSave(project);});wrap.append(field);card.append(wrap);});
      const characterWrap=document.createElement("fieldset");characterWrap.className="storyboard-character-assignment";
      const characterLegend=document.createElement("legend");characterLegend.textContent="Герои этой сцены";characterWrap.append(characterLegend);
      if(project.charactersData.length){
        project.charactersData.forEach(character=>{
          const label=document.createElement("label");label.className="storyboard-character-option";
          const check=document.createElement("input");check.type="checkbox";check.checked=scene.character_ids.includes(character.id);
          const name=document.createElement("span");name.textContent=character.name||"Без имени";
          check.addEventListener("change",()=>{scene.character_ids=scene.character_ids.filter(id=>id!==character.id);if(check.checked)scene.character_ids.push(character.id);storyboardSave(project);});
          label.append(check,name);characterWrap.append(label);
        });
      } else {
        const hint=document.createElement("p");hint.className="helper-text";hint.textContent="Сначала добавьте персонажей в «Библиотеку образов» выше.";characterWrap.append(hint);
      }
      card.append(characterWrap);
      const duration=document.createElement("label");duration.className="storyboard-field";duration.append(document.createTextNode("Длительность (секунды)"));const seconds=document.createElement("input");seconds.type="number";seconds.min="1";seconds.max="3600";seconds.step="1";seconds.value=String(Math.max(1,Number(scene.duration_seconds)||8));seconds.addEventListener("change",()=>{scene.duration_seconds=Math.min(3600,Math.max(1,Number(seconds.value)||8));storyboardSave(project);});duration.append(seconds);card.append(duration);
      const mediaButton=document.createElement("button");mediaButton.type="button";mediaButton.className="secondary-button";mediaButton.textContent="＋ Материалы этой сцены";const mediaPanel=document.createElement("div");mediaPanel.className="storyboard-scene-media";
      mediaButton.addEventListener("click",async()=>{
        if(!authSession?.access_token){storyboardStatus.textContent="Войдите в аккаунт, чтобы прикреплять облачные материалы. Гостевой сценарий сохранится локально.";return;}
        if(!isUuid(project.id)){storyboardStatus.textContent="Сначала сохраните проект в облаке, затем прикрепляйте материалы.";return;}
        mediaButton.disabled=true;mediaPanel.textContent="Загружаем материалы…";
        try{const [assets,links]=await Promise.all([storyboardLoadPages("/api/media/assets?archived_only=false"),storyboardLoadPages("/api/media/links?workspace_key=script_scenes&project_id="+encodeURIComponent(project.id))]);storyboardAssets=assets;mediaPanel.replaceChildren();
          const sceneLinks=links.filter(link=>String(link.metadata?.note||"")==="scene:"+scene.id);
          if(!assets.length){mediaPanel.textContent="В медиатеке пока нет файлов.";return;}
          assets.forEach(asset=>{const existing=sceneLinks.find(link=>link.asset_id===asset.id);const label=document.createElement("label");label.className="storyboard-media-row";const check=document.createElement("input");check.type="checkbox";check.checked=!!existing;const name=document.createElement("span");name.textContent=asset.file_name||"Материал";label.append(check,name);mediaPanel.append(label);
            check.addEventListener("change",async()=>{check.disabled=true;try{if(check.checked){await apiRequest("/api/media/links",{method:"POST",body:JSON.stringify({asset_id:asset.id,project_id:project.id,workspace_key:"script_scenes",relation_type:(String(asset.metadata?.mime_type||asset.file_type||"").toLowerCase().startsWith("audio/"))?"soundtrack":(String(asset.metadata?.mime_type||asset.file_type||"").toLowerCase().startsWith("video/"))?"input":"reference",metadata:{label:asset.file_name||"Материал сцены",note:"scene:"+scene.id}})});}else if(existing){await apiRequest("/api/media/links/"+encodeURIComponent(existing.id),{method:"DELETE"});}mediaButton.disabled=false;mediaButton.click();}catch(error){check.checked=!check.checked;storyboardStatus.textContent=error.message||"Не удалось изменить связь.";}finally{check.disabled=false;}});
          });storyboardStatus.textContent="Материалы сцены загружены. Оригиналы остаются в медиатеке.";
        }catch(error){mediaPanel.textContent=error.message||"Не удалось загрузить материалы.";}finally{mediaButton.disabled=false;}
      });
      card.append(mediaButton,mediaPanel);storyboardList.append(card);
    });
  };
  $("#newStoryboardProject")?.addEventListener("click",()=>{$("#storyboardNewProjectForm").hidden=!$("#storyboardNewProjectForm").hidden;});
  $("#addStoryboardCharacter")?.addEventListener("click",()=>{const project=storyboardCurrent();if(!project)return;if(!Array.isArray(project.charactersData))project.charactersData=[];project.charactersData.push({id:movieId(),name:"Новый персонаж",role:"",appearance:"",wardrobe:"",personality:"",voice:"",continuity_notes:""});storyboardSave(project);renderStoryboard();storyboardStatus.textContent="Карточка персонажа добавлена. Заполните постоянные характеристики образа.";});
  $("#storyboardNewProjectForm")?.addEventListener("submit",event=>{event.preventDefault();const name=$("#storyboardProjectName").value.trim();if(!name)return;const now=new Date().toISOString();const project={id:movieId(),name,idea:$("#storyboardProjectIdea").value.trim(),story:$("#storyboardProjectIdea").value.trim(),scenes:[],createdAt:now,updatedAt:now,completedSteps:[],versions:[],...(!authSession?.user?{guestExpiresAt:new Date(Date.now()+24*60*60*1000).toISOString()}:{})};storyboardSave(project);$("#storyboardNewProjectForm").reset();$("#storyboardNewProjectForm").hidden=true;renderStoryboard();storyboardSelect.value=project.id;renderStoryboard();storyboardStatus.textContent="Проект создан. Добавьте первую сцену.";});
  storyboardSelect?.addEventListener("change",renderStoryboard);
  $("#addStoryboardScene")?.addEventListener("click",()=>{const project=storyboardCurrent();if(!project)return;if(!Array.isArray(project.scenes))project.scenes=[];project.scenes.push({id:movieId(),title:"Новая сцена",description:"",visual_prompt:"",camera:"",characters:"",voice:"",soundtrack:"",duration_seconds:8});storyboardSave(project);renderStoryboard();storyboardStatus.textContent="Сцена добавлена. Заполните её описание и параметры.";});
  renderStoryboard();

  $("#buildPrompt").addEventListener("click", async () => {
    if (!authSession?.user) { setAuthMode("signup"); setAuthMessage("Войдите или зарегистрируйтесь, чтобы пользоваться AI-инструментами."); return; }
    const baseIdea = $("#promptIdea").value.trim();
    const mediaContext = promptMediaLinks.map(link => { const asset = promptMediaAssets.find(item => item.id === link.asset_id); return "- " + (asset?.file_name || link.metadata?.label || "Материал") + " (" + (asset?.mime_type || asset?.file_type || "файл") + ")"; }).join("\n").slice(0, 2200);
    const idea = promptMediaLinks.length
      ? baseIdea.slice(0, 5600) + "\n\nМатериалы, прикреплённые в Prompt Studio (переданы только названия и типы, содержимое файлов не отправлялось):\n" + mediaContext
      : baseIdea;
    if (!baseIdea) {
      $("#promptFeedback").textContent = "Добавьте описание вашей задумки, чтобы сформировать промт.";
      return;
    }
    const button = $("#buildPrompt");
    button.disabled = true;
    button.textContent = "✦ AI готовит промт…";
    $("#promptFeedback").textContent = "Отправляем запрос на backend. Ключ AI-провайдера остаётся на сервере.";
    try {
      const result = await apiRequest("/api/prompts", {
        method: "POST",
        body: JSON.stringify({ idea, purpose: $("#promptType").value, language: $("#promptLanguage").value, style: "Cinematic, coherent, detailed" })
      });
      $("#promptOutput").textContent = result.prompt;
      $("#promptFeedback").textContent = "Готово: ответ получен от " + result.provider + " · " + result.model + ".";
    } catch (error) {
      $("#promptFeedback").textContent = error.message;
    } finally {
      button.disabled = false;
      button.textContent = "✦ Сформировать промт";
    }
  });

  $("#copyPrompt").addEventListener("click", async () => {
    const text = $("#promptOutput").textContent;
    try {
      await navigator.clipboard.writeText(text);
      $("#copyPrompt").textContent = "Скопировано ✓";
      setTimeout(() => $("#copyPrompt").innerHTML = 'Скопировать промт <span>⧉</span>', 1800);
    } catch {
      $("#promptFeedback").textContent = "Не удалось автоматически скопировать. Выделите текст промта и скопируйте вручную.";
    }
  });

  $$("[data-assist]").forEach(btn => btn.addEventListener("click", () => {
    $("#assistantInput").value = btn.dataset.assist;
    $("#assistantInput").focus();
  }));
  // AI Companion cloud history. Supabase RLS restricts every row to its owner.
  const assistantHistoryList = $("#assistantHistoryList");
  const assistantMessages = $("#assistantMessages");
  const assistantStatus = $("#assistantHistoryStatus");
  const setAssistantStatus = message => { if (assistantStatus) assistantStatus.textContent = message || ""; };
  const copyAssistantText = async (content, button) => {
    try {
      if (navigator.clipboard?.writeText && window.isSecureContext) {
        await navigator.clipboard.writeText(content);
      } else {
        const area = document.createElement("textarea");
        area.value = content; area.setAttribute("readonly", "");
        area.style.position = "fixed"; area.style.opacity = "0";
        document.body.appendChild(area); area.select();
        const copied = document.execCommand("copy"); area.remove();
        if (!copied) throw new Error("copy unavailable");
      }
      const previous = button.textContent;
      button.textContent = "Скопировано ✓";
      setTimeout(() => { button.textContent = previous; }, 1800);
    } catch {
      setAssistantStatus("Не удалось скопировать автоматически. Выделите текст ответа и скопируйте вручную.");
    }
  };
  const setKatiPresence = (state, message) => {
    const stage = document.querySelector(".kati-stage");
    const label = $("#katiStateLabel");
    if (stage) stage.dataset.katiState = state;
    if (label) {
      label.classList.toggle("is-busy", state === "thinking");
      const text = label.querySelector("span:last-child");
      if (text) text.textContent = message;
    }
  };
  const renderAssistantMessage = (role, content) => {
    const bubble = document.createElement("div");
    bubble.className = "helper-text assistant-message " + (role === "user" ? "user-message" : "ai-message");
    const text = document.createElement("div");
    text.className = "assistant-message-content";
    text.textContent = (role === "user" ? "Вы: " : "Кати: ") + content;
    bubble.appendChild(text);
    if (role !== "user") {
      const copy = document.createElement("button");
      copy.type = "button"; copy.className = "secondary-button assistant-copy-button";
      copy.textContent = "⧉ Копировать";
      copy.addEventListener("click", () => copyAssistantText(content, copy));
      bubble.appendChild(copy);
    }
    assistantMessages.appendChild(bubble);
    const welcome = document.querySelector(".assistant-welcome");
    if (welcome) welcome.hidden = true;
    const suggestions = document.querySelector(".assistant-panel .suggestion-row");
    if (suggestions) suggestions.hidden = true;
  };
  const clearAssistantMessages = () => {
    if (assistantMessages) assistantMessages.replaceChildren();
    const welcome = document.querySelector(".assistant-welcome");
    if (welcome) welcome.hidden = false;
    setKatiPresence("idle", "Кати рядом · готова общаться");
    const suggestions = document.querySelector(".assistant-panel .suggestion-row");
    if (suggestions) suggestions.hidden = false;
  };
  const loadAssistantMessages = async conversationId => {
    if (!supabaseClient || !authSession?.user || !conversationId) return;
    const requestUserId = authSession.user.id;
    const requestVersion = authContextVersion;
    const { data, error } = await supabaseClient.from("assistant_messages")
      .select("id,role,content,created_at").eq("conversation_id", conversationId)
      .eq("user_id", requestUserId).order("created_at", { ascending: true });
    if (error) throw error;
    if (authSession?.user?.id !== requestUserId || authContextVersion !== requestVersion) return;
    clearAssistantMessages();
    (data || []).forEach(message => renderAssistantMessage(message.role, message.content));
    activeAssistantConversationId = conversationId;
  };
  const renderAssistantHistory = async () => {
    if (!assistantHistoryList) return;
    if (!authSession?.user || !supabaseClient) {
      assistantHistoryList.replaceChildren();
      setAssistantStatus("Войдите в аккаунт, чтобы сохранять историю диалогов.");
      clearAssistantMessages(); activeAssistantConversationId = null; return;
    }
    if (assistantHistoryBusy) return;
    assistantHistoryBusy = true; setAssistantStatus("Загружаем ваши диалоги…");
    const requestUserId = authSession.user.id;
    const requestVersion = authContextVersion;
    try {
      const { data, error } = await supabaseClient.from("assistant_conversations")
        .select("id,title,updated_at").eq("user_id", requestUserId)
        .order("updated_at", { ascending: false });
      if (error) throw error;
      if (authSession?.user?.id !== requestUserId || authContextVersion !== requestVersion) return;
      assistantHistoryList.replaceChildren();
      (data || []).forEach(conversation => {
        const row = document.createElement("div"); row.className = "assistant-history-row";
        const open = document.createElement("button"); open.type = "button";
        open.className = "assistant-history-open"; open.textContent = conversation.title || "Новый диалог";
        open.title = open.textContent; open.setAttribute("aria-current", conversation.id === activeAssistantConversationId ? "true" : "false");
        open.addEventListener("click", async () => {
          try { await loadAssistantMessages(conversation.id); renderAssistantHistory(); setAssistantStatus(""); }
          catch (error) { setAssistantStatus("Не удалось открыть диалог: " + error.message); }
        });
        const rename = document.createElement("button"); rename.type = "button";
        rename.className = "assistant-history-rename"; rename.textContent = "✎";
        rename.title = "Переименовать диалог"; rename.setAttribute("aria-label", "Переименовать диалог");
        rename.addEventListener("click", async () => {
          const title = prompt("Название диалога:", conversation.title || "Новый диалог");
          if (title === null) return;
          const cleanTitle = title.trim().slice(0, 100); if (!cleanTitle) return;
          const { error: updateError } = await supabaseClient.from("assistant_conversations")
            .update({ title: cleanTitle }).eq("id", conversation.id).eq("user_id", authSession.user.id);
          if (updateError) setAssistantStatus("Не удалось переименовать: " + updateError.message);
          else { setAssistantStatus("Название сохранено."); renderAssistantHistory(); }
        });
        row.append(open, rename); assistantHistoryList.appendChild(row);
      });
      if (!activeAssistantConversationId && data?.length) {
        await loadAssistantMessages(data[0].id);
      }
      setAssistantStatus((data || []).length ? "Диалоги сохраняются в вашем аккаунте." : "Пока нет сохранённых диалогов. Начните новый разговор.");
    } catch (error) {
      setAssistantStatus("История пока недоступна. Проверьте, применена ли миграция Supabase. " + error.message);
    } finally { assistantHistoryBusy = false; }
  };
  const startAssistantConversation = async () => {
    if (!authSession?.user || !supabaseClient) throw new Error("Сначала войдите в аккаунт.");
    const { data, error } = await supabaseClient.from("assistant_conversations")
      .insert({ user_id: authSession.user.id, title: "Новый диалог" }).select("id").single();
    if (error) throw error;
    activeAssistantConversationId = data.id; clearAssistantMessages();
    await renderAssistantHistory();
    setAssistantStatus("Создан новый диалог. Предыдущие разговоры сохранены.");
  };
  $("#assistantNewChat")?.addEventListener("click", async () => {
    try { await startAssistantConversation(); $("#assistantInput").focus(); }
    catch (error) { setAssistantStatus("Не удалось создать диалог: " + error.message); }
  });
  $("#assistantForm").addEventListener("submit", async event => {
    event.preventDefault();
    const input = $("#assistantInput"); const value = input.value.trim(); if (!value) return;
    if (!authSession?.user) { setAuthMode("signup"); setAuthMessage("Войдите или зарегистрируйтесь, чтобы общаться с Кати."); return; }
    const button = $("#assistantForm button"); button.disabled = true; input.disabled = true; input.value = "";
    const requestUserId = authSession.user.id;
    const requestVersion = authContextVersion;
    const contextIsCurrent = () => authSession?.user?.id === requestUserId && authContextVersion === requestVersion;
    try {
      if (!activeAssistantConversationId) await startAssistantConversation();
      if (!contextIsCurrent()) return;
      const conversationId = activeAssistantConversationId;
      const { data: previousMessages, error: historyError } = await supabaseClient.from("assistant_messages")
        .select("role,content").eq("conversation_id", conversationId)
        .eq("user_id", requestUserId).order("created_at", { ascending: false }).limit(20);
      if (historyError) throw historyError;
      if (!contextIsCurrent()) return;
      const chatHistory = (previousMessages || []).reverse()
        .filter(message => ["user", "assistant"].includes(message.role) && typeof message.content === "string")
        .map(message => ({ role: message.role, content: message.content.slice(0, 12000) }));
      const { error: userSaveError } = await supabaseClient.from("assistant_messages")
        .insert({ conversation_id: conversationId, user_id: requestUserId, role: "user", content: value });
      if (userSaveError) throw userSaveError;
      if (!contextIsCurrent()) return;
      renderAssistantMessage("user", value);
      setKatiPresence("thinking", "Кати обдумывает ответ…");
      const { data: titleRow } = await supabaseClient.from("assistant_conversations")
        .select("title").eq("id", conversationId).eq("user_id", requestUserId).single();
      if (!contextIsCurrent()) return;
      if (titleRow?.title === "Новый диалог") {
        await supabaseClient.from("assistant_conversations")
          .update({ title: value.slice(0, 72) }).eq("id", conversationId).eq("user_id", requestUserId);
      }
      if (!contextIsCurrent()) return;
      const result = await apiRequest("/api/chat", { method: "POST", body: JSON.stringify({ message: value, history: chatHistory }) });
      if (!contextIsCurrent()) return;
      const { error: assistantSaveError } = await supabaseClient.from("assistant_messages")
        .insert({ conversation_id: conversationId, user_id: requestUserId, role: "assistant", content: result.reply });
      if (assistantSaveError) throw assistantSaveError;
      if (!contextIsCurrent()) return;
      renderAssistantMessage("assistant", result.reply);
      setKatiPresence("answering", "Кати ответила · можно продолжать"); await renderAssistantHistory();
    } catch (error) { setAssistantStatus("Сообщение не удалось полностью обработать: " + error.message); setKatiPresence("idle", "Кати готова попробовать ещё раз"); }
    finally { button.disabled = false; input.disabled = false; input.focus(); }
  });
  setTimeout(() => renderAssistantHistory(), 0);


  // Mini Movie Studio: resilient local drafts with per-project editing and staged workflow.
  const movieStorageKey = () => "pwa-studio-movie-projects:" + (authSession?.user?.id || "guest");
  const guestArchiveKey = () => "pwa-studio-movie-archive:guest";
  const readGuestArchive = () => { try { const value=JSON.parse(localStorage.getItem(guestArchiveKey())||"[]"); return Array.isArray(value)?value.filter(item=>item&&typeof item==="object"&&item.id):[]; } catch { return []; } };
  const writeGuestArchive = items => { try { localStorage.setItem(guestArchiveKey(),JSON.stringify(items)); return true; } catch(error) { console.error("Guest archive write failed:",error); return false; } };
  let activeMovieId = null;
  let editingMovieId = null;
  const movieStages = [
    {key:"story",title:"Сценарий и раскадровка",fields:[["story","Сценарий","Напишите историю, действия и диалоги по сценам."],["storyboard","Раскадровка","Опишите кадры, планы камеры, движение и переходы."]]},
    {key:"characters",title:"Персонажи и аватары",fields:[["characters","Персонажи","Опишите героев: внешность, одежду, характер и особенности образа."]]},
    {key:"voices",title:"Голоса и озвучка",fields:[["voices","Голоса и звук","Назначьте голос каждому персонажу, укажите язык, манеру речи, реплики, музыку и звуковые эффекты."]]},
    {key:"edit",title:"Монтаж и экспорт",fields:[["edit","План монтажа","Опишите порядок сцен, длительность, переходы, музыку, титры и параметры будущего экспорта. Реальный видеорендер пока не подключён."]]}
  ];
  // Cloud persistence for movie projects. Supabase RLS scopes every query to the signed-in owner.
  const movieCloudState = { syncing: false, pending: false, loadingUser: null, timer: null };
  const movieDeletedKey = () => "pwa-studio-movie-deleted:" + (authSession?.user?.id || "guest");
  const readMovieTombstones = () => {
    try { const value = JSON.parse(localStorage.getItem(movieDeletedKey()) || "[]"); return Array.isArray(value) ? value.filter(isUuid) : []; }
    catch { return []; }
  };
  const writeMovieTombstones = ids => {
    try { localStorage.setItem(movieDeletedKey(), JSON.stringify([...new Set(ids.filter(isUuid))])); return true; }
    catch (error) { console.error("Movie deletion queue failed:", error); return false; }
  };
  const isUuid = value => /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(String(value || ""));
  const movieToCloudRow = (project, ownerId = authSession?.user?.id) => {
    if (!ownerId) throw new Error("Облачное сохранение недоступно гостю.");
    if (!isUuid(project.id)) project.id = movieId();
    const snapshot = { ...project, cloudSchemaVersion: 1 };
    return {
      id: project.id,
      owner_id: ownerId,
      title: project.name || "Без названия",
      description: project.idea || "",
      project_type: "movie",
      status: (project.completedSteps || []).length === 4 ? "ready" : "draft",
      settings: snapshot,
      created_at: project.createdAt || new Date().toISOString(),
      updated_at: project.updatedAt || new Date().toISOString()
    };
  };
  const movieFromCloudRow = row => {
    const saved = row.settings && typeof row.settings === "object" ? row.settings : {};
    return {
      ...saved,
      id: row.id,
      name: row.title || saved.name || "Без названия",
      idea: row.description ?? saved.idea ?? "",
      // Legacy films stored the full screenplay in `idea`; restore it into the Story stage.
      story: saved.story || saved.idea || row.description || "",
      createdAt: saved.createdAt || row.created_at,
      updatedAt: row.updated_at || saved.updatedAt || row.created_at,
      // The server timestamp is the optimistic-concurrency token for the next save.
      cloudUpdatedAt: row.updated_at || null,
      completedSteps: Array.isArray(saved.completedSteps) ? saved.completedSteps : [],
      versions: Array.isArray(saved.versions) ? saved.versions : []
    };
  };
  const scheduleMovieCloudSync = () => {
    const userId = authSession?.user?.id;
    if (!userId || !supabaseClient) return;
    clearTimeout(movieCloudState.timer);
    movieCloudState.timer = setTimeout(async () => {
      // Never let a queued sync from one account run after switching to guest or another user.
      if (authSession?.user?.id !== userId) return;
      // Wait for the initial cloud read so legacy local projects can acquire a server
      // concurrency token before the first compare-and-save attempt.
      if (movieCloudState.loadingUser === userId) { movieCloudState.pending = true; return; }
      if (movieCloudState.syncing) { movieCloudState.pending = true; return; }
      movieCloudState.syncing = true;
      try {
        const deletedIds = readMovieTombstones();
        if (deletedIds.length) {
          const { error: deleteError } = await supabaseClient.from("projects").delete()
            .in("id", deletedIds).eq("owner_id", userId).eq("project_type", "movie");
          if (deleteError) throw deleteError;
          // A session may change while the network request is in flight. Never mutate
          // the next account's local queue from this previous account's sync.
          if (authSession?.user?.id !== userId) return;
          writeMovieTombstones(readMovieTombstones().filter(id => !deletedIds.includes(id)));
        }
        const localProjects = movieRead().filter(project => !deletedIds.includes(project.id));
        const syncableProjects = localProjects.filter(project => !project.cloudConflict);
        const rows = syncableProjects.map(project => movieToCloudRow(project, userId));
        // Persist any UUID normalization before sending rows to Supabase.
        localStorage.setItem("pwa-studio-movie-projects:" + userId, JSON.stringify(localProjects));
        if (authSession?.user?.id !== userId) return;
        let conflictCount = 0;
        for (let index = 0; index < rows.length; index += 1) {
          if (authSession?.user?.id !== userId) return;
          const row = rows[index];
          const localProject = syncableProjects[index];
          // Atomic compare-and-save in Postgres prevents an older device from overwriting
          // a project that another device has changed since this device last loaded it.
          const { data, error } = await supabaseClient.rpc("save_movie_project", {
            p_project: row,
            p_expected_updated_at: localProject.cloudUpdatedAt || null
          });
          // The account can change while the RPC is in flight. Never apply its
          // response to the next account's local projects or UI.
          if (authSession?.user?.id !== userId) return;
          if (error) throw error;
          const result = Array.isArray(data) ? data[0] : data;
          if (!result || result.status !== "saved" || !result.row?.updated_at) {
            if (result?.status === "conflict") {
              conflictCount += 1;
              const current = movieRead();
              const conflicted = current.find(project => project.id === localProject.id);
              if (conflicted) {
                conflicted.cloudConflict = true;
                conflicted.cloudConflictAt = result.row?.updated_at || null;
                localStorage.setItem("pwa-studio-movie-projects:" + userId, JSON.stringify(current));
              }
              continue;
            }
            throw new Error("Сервер не подтвердил сохранение фильма.");
          }
          // Advance only the server base token. If the user edited during the request,
          // preserve that newer local draft and let the queued sync send it next.
          const current = movieRead();
          const currentProject = current.find(project => project.id === localProject.id);
          if (currentProject) {
            currentProject.cloudUpdatedAt = result.row.updated_at;
            if (currentProject.updatedAt === localProject.updatedAt) {
              currentProject.updatedAt = result.row.updated_at;
            }
            localStorage.setItem("pwa-studio-movie-projects:" + userId, JSON.stringify(current));
          }
        }
        const feedback = $("#movieFeedback");
        if (feedback) feedback.textContent = conflictCount
          ? "⚠ Обнаружен конфликт облачной версии (" + conflictCount + " фильм(а/ов)). Локальный черновик сохранён и заблокирован от перезаписи. Обновите страницу на другом устройстве и сверьте версии вручную."
          : deletedIds.length
            ? "✓ Фильмы и удаления синхронизированы с облаком Supabase."
            : "✓ Изменения сохранены в облаке Supabase.";
      } catch (error) {
        console.error("Movie cloud sync failed:", error);
        if (authSession?.user?.id === userId) {
          const feedback = $("#movieFeedback");
          if (feedback) feedback.textContent = "Черновик сохранён на этом устройстве, но облачная синхронизация не удалась. Проверьте соединение и повторите попытку.";
        }
      } finally {
        movieCloudState.syncing = false;
        if (movieCloudState.pending) {
          movieCloudState.pending = false;
          scheduleMovieCloudSync();
        }
      }
    }, 350);
  };
  const loadMovieProjectsFromCloud = async () => {
    const userId = authSession?.user?.id;
    if (!userId || !supabaseClient || movieCloudState.loadingUser === userId) return;
    movieCloudState.loadingUser = userId;
    try {
      const { data, error } = await supabaseClient
        .from("projects")
        .select("id, owner_id, title, description, project_type, status, settings, created_at, updated_at")
        .eq("owner_id", userId)
        .eq("project_type", "movie")
        .order("updated_at", { ascending: false });
      if (error) throw error;
      if (authSession?.user?.id !== userId) return;
      const deletedIds = readMovieTombstones();
      if (deletedIds.length) {
        const { error: deleteError } = await supabaseClient.from("projects").delete()
          .in("id", deletedIds).eq("owner_id", userId).eq("project_type", "movie");
        if (deleteError) throw deleteError;
        if (authSession?.user?.id !== userId) return;
        // Preserve tombstones created while the cloud delete was in flight.
        writeMovieTombstones(readMovieTombstones().filter(id => !deletedIds.includes(id)));
      }
      // Re-read immediately before the synchronous merge: a delete may have
      // queued a new tombstone while the cloud cleanup above was in flight.
      if (authSession?.user?.id !== userId) return;
      const latestDeletedSet = new Set(readMovieTombstones());
      const local = movieRead().filter(project => !latestDeletedSet.has(project.id));
      const merged = new Map(local.map(project => [project.id, project]));
      (data || []).filter(row => row.owner_id === userId && !latestDeletedSet.has(row.id)).forEach(row => {
        const cloudProject = movieFromCloudRow(row);
        const localProject = merged.get(cloudProject.id);
        if (!localProject) {
          merged.set(cloudProject.id, cloudProject);
        } else if (localProject.cloudConflict) {
          // Keep a conflicted local draft untouched until the owner explicitly resolves it.
          merged.set(cloudProject.id, localProject);
        } else if (new Date(cloudProject.updatedAt || 0) >= new Date(localProject.updatedAt || 0)) {
          merged.set(cloudProject.id, cloudProject);
        } else {
          // Local edits are newer than the cloud snapshot. Carry forward the current
          // server token so the next save can compare-and-swap instead of false-conflicting.
          localProject.cloudUpdatedAt = cloudProject.cloudUpdatedAt;
          merged.set(cloudProject.id, localProject);
        }
      });
      const projects = [...merged.values()].sort((a, b) => new Date(b.updatedAt || b.createdAt || 0) - new Date(a.updatedAt || a.createdAt || 0));
      if (movieWrite(projects)) {
        renderMovieProjects();
        scheduleMovieCloudSync();
        const feedback = $("#movieFeedback");
        if (feedback) feedback.textContent = "✓ Фильмы загружены из облака. Изменения синхронизируются автоматически.";
      }
    } catch (error) {
      console.error("Movie cloud load failed:", error);
      if (authSession?.user?.id === userId) {
        const feedback = $("#movieFeedback");
        if (feedback) feedback.textContent = "Не удалось загрузить фильмы из облака. Локальные черновики сохранены на устройстве.";
      }
    } finally {
      if (movieCloudState.loadingUser === userId) movieCloudState.loadingUser = null;
      if (movieCloudState.pending) {
        movieCloudState.pending = false;
        scheduleMovieCloudSync();
      }
    }
  };
  const movieRead = () => {
    try {
      const raw = JSON.parse(localStorage.getItem(movieStorageKey()) || "[]");
      if (!Array.isArray(raw)) return [];
      const now = Date.now();
      let changed = false;
      const projects = raw.filter(item => item && typeof item === "object" && item.id).map(item => {
        const project = {
          ...item,
          story: item.story || item.idea || "",
          completedSteps: Array.isArray(item.completedSteps) ? item.completedSteps.filter(key => movieStages.some(stage => stage.key === key)) : []
        };
        if (!authSession?.user && !project.guestExpiresAt) {
          project.guestExpiresAt = new Date(now + 24 * 60 * 60 * 1000).toISOString();
          changed = true;
        }
        return project;
      });
      let active = projects;
      if (!authSession?.user) {
        const expired = projects.filter(project => Number.isFinite(Date.parse(project.guestExpiresAt)) && Date.parse(project.guestExpiresAt) <= now);
        active = projects.filter(project => !expired.includes(project));
        if (expired.length) {
          const archived = readGuestArchive();
          const byId = new Map(archived.map(project => [project.id, project]));
          expired.forEach(project => byId.set(project.id, { ...project, guestArchivedAt: project.guestArchivedAt || new Date(now).toISOString() }));
          if (writeGuestArchive([...byId.values()])) {
            changed = true;
            sessionStorage.setItem("pwa-studio-guest-expired-notice", "1");
          } else {
            // If archiving fails (for example, storage is full), keep expired records in the main list.
            active = projects;
          }
        }
      }
      if (changed) localStorage.setItem(movieStorageKey(), JSON.stringify(active));
      return active.sort((a, b) => new Date(b.updatedAt || b.createdAt || 0) - new Date(a.updatedAt || a.createdAt || 0));
    } catch { return []; }
  };
  const movieWrite = projects => {
    try {
      localStorage.setItem(movieStorageKey(), JSON.stringify(projects));
      scheduleMovieCloudSync();
      return true;
    } catch (error) {
      console.error("Movie project storage failed:", error);
      const feedback = $("#movieFeedback");
      if (feedback) feedback.textContent = "Не удалось сохранить изменения в памяти браузера. Проверьте свободное место и настройки приватности.";
      return false;
    }
  };
  const movieId = () => (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : "movie-" + Date.now() + "-" + Math.random().toString(36).slice(2,9);
  const movieSnapshot = project => { const copy=typeof structuredClone==="function" ? structuredClone(project) : JSON.parse(JSON.stringify(project)); delete copy.versions; return copy; };
  const addMovieVersion = project => {
    const versions=Array.isArray(project.versions)?project.versions:[];
    versions.unshift({savedAt:new Date().toISOString(),data:movieSnapshot(project)});
    project.versions=versions.slice(0,20);
  };
  const movieDate = value => {
    const date=new Date(value || Date.now());
    return Number.isNaN(date.getTime())?"Дата не указана":date.toLocaleString("ru-RU",{dateStyle:"short",timeStyle:"short"});
  };
  const ensureMovieWorkflowPanel = () => {
    let panel=$("#movieWorkflowPanel"); if(panel)return panel;
    const tools=$(".movie-tools-grid"); if(!tools)return null;
    panel=document.createElement("section"); panel.id="movieWorkflowPanel"; panel.className="panel movie-workflow-panel"; panel.hidden=true;
    tools.parentNode.insertBefore(panel,tools); return panel;
  };
  const movieProgress = project => {
    const done=Array.isArray(project.completedSteps)?project.completedSteps:[];
    return done.length+" из 4 этапов завершено";
  };
  const movieEditionLabel = project => [
    project.seriesNumber ? "Серия "+project.seriesNumber : "",
    project.versionLabel ? "Версия: "+project.versionLabel : ""
  ].filter(Boolean).join(" · ");
  // Keep collection cards focused on the synopsis, not stage-specific production notes.
  const isMovieProductionNotes = value => /(?:Музыка и звуковое оформление|План монтажа|Монтаж\s*\n|Визуальный стиль\s*\n|Титры\s*\n|Full HD|24 кадра)/i.test(String(value || ""));
  const movieCardDescription = project => {
    const current = String(project.story || project.idea || "").trim();
    if (current && !isMovieProductionNotes(current)) return current;
    const previous = (Array.isArray(project.versions) ? project.versions : [])
      .map(version => version && version.data ? String(version.data.idea || "").trim() : "")
      .find(value => value && !isMovieProductionNotes(value));
    return previous || "Краткое описание истории пока не добавлено. Сценарий и материалы этапов сохранены отдельно.";
  };
  const updateMovieStageCards = () => {
    const project=movieRead().find(item=>item.id===activeMovieId);
    $$(".movie-tool-card[data-movie-tool]").forEach((button,index)=>{
      const unlocked=!!project && (index===0 || (project.completedSteps||[]).includes(movieStages[index-1].key));
      button.disabled=!unlocked; button.setAttribute("aria-disabled",String(!unlocked)); button.classList.toggle("is-locked",!unlocked);
      const hint=$("em",button);
      if(hint)hint.textContent=!project?"Сначала создайте или выберите фильм":unlocked?((project.completedSteps||[]).includes(movieStages[index].key)?"Открыть и изменить этап ↗":"Начать этап ↗"):"🔒 Сначала завершите предыдущий этап";
    });
  };
  const setMovieCreationFormVisible = visible => {
    const form=$("#movieForm");
    const heading=form?.closest(".movie-workbench")?.querySelector(".movie-section-head");
    if(form)form.hidden=!visible;
    if(heading)heading.hidden=!visible;
  };
  const openMovieDetailsStage = projectId => {
    const project=movieRead().find(item=>item.id===projectId);
    const panel=ensureMovieWorkflowPanel();
    if(!project||!panel)return;
    activeMovieId=projectId; editingMovieId=projectId; setMovieCreationFormVisible(false); updateMovieStageCards(); panel.replaceChildren();
    const head=document.createElement("div"); head.className="movie-workflow-head";
    const title=document.createElement("h2"); title.textContent="Этап 1 из 5 · Основные сведения о фильме";
    const subtitle=document.createElement("p"); subtitle.textContent="Фильм: "+(project.name||"Без названия")+" · Измените сведения и перейдите к сценарию. Уже сохранённые материалы останутся на месте.";
    head.append(title,subtitle);
    const form=document.createElement("div"); form.className="movie-stage-fields movie-details-fields";
    const fields=[
      ["movieName","Название фильма",project.name||"", "Например: Тайна старого маяка","text"],
      ["movieSeriesNumber","Номер серии",project.seriesNumber||"", "Если это продолжение","number"],
      ["movieVersionLabel","Название версии",project.versionLabel||"", "Необязательно","text"],
      ["movieIdea","Идея и краткое описание",project.idea||"", "О чём ваша история?","textarea"],
      ["movieGenre","Жанр",project.genre||"Приключения","","select"],
      ["movieDuration","Продолжительность",String(project.duration||5),"","duration"],
      ["movieFrame","Формат кадра",project.frame||"16:9","","frame"]
    ];
    const inputs={};
    fields.forEach(([key,labelText,value,placeholder,type])=>{
      const wrap=document.createElement("label"); wrap.className="movie-stage-field";
      const label=document.createElement("span"); label.textContent=labelText;
      let field;
      if(type==="textarea"){field=document.createElement("textarea");field.rows=5;field.maxLength=12000;field.placeholder=placeholder;}
      else if(type==="select"||type==="duration"||type==="frame"){
        field=document.createElement("select");
        const choices=type==="select"?["Приключения","Фэнтези","Фантастика","Драма","Комедия","Детектив","Мультфильм","Документальный","Обучающий фильм","Музыкальный клип"]:type==="duration"?[["1","До 1 минуты"],["3","Около 3 минут"],["5","Около 5 минут"],["10","Около 10 минут"],["15","Около 15 минут"],["30","30 минут и более"]]:[["16:9","Кино · 16:9"],["9:16","Вертикальный · 9:16"],["1:1","Квадрат · 1:1"]];
        choices.forEach(choice=>{const option=document.createElement("option");option.value=Array.isArray(choice)?choice[0]:choice;option.textContent=Array.isArray(choice)?choice[1]:choice;field.append(option);});
      }else{field=document.createElement("input");field.type=type;field.maxLength=key==="movieName"?90:60;if(type==="number"){field.min="1";field.max="999";field.step="1";}}
      field.value=String(value); field.id="movieDetails_"+key; inputs[key]=field; wrap.append(label,field); form.append(wrap);
    });
    const actions=document.createElement("div"); actions.className="movie-stage-actions";
    const status=document.createElement("p"); status.className="movie-stage-feedback"; status.setAttribute("role","status"); status.style.cssText="display:block;flex-basis:100%;margin:8px 0;";
    const saveDraft=document.createElement("button"); saveDraft.type="button"; saveDraft.className="secondary-button"; saveDraft.textContent="Сохранить сведения";
    const back=document.createElement("button"); back.type="button"; back.className="secondary-button"; back.textContent="← К списку фильмов"; back.addEventListener("click",()=>{panel.hidden=true;setMovieCreationFormVisible(true);});
    const next=document.createElement("button"); next.type="button"; next.className="primary-button"; next.textContent="Сохранить и перейти к сценарию →";
    const persist=()=>{
      const name=inputs.movieName.value.trim();
      if(!name){status.textContent="Укажите название фильма.";inputs.movieName.focus();return false;}
      const latest=movieRead(); const index=latest.findIndex(item=>item.id===projectId); if(index<0){status.textContent="Фильм не найден.";return false;}
      const current=latest[index]; addMovieVersion(current);
      Object.assign(current,{
        name, seriesNumber:inputs.movieSeriesNumber.value?Number(inputs.movieSeriesNumber.value):null,
        versionLabel:inputs.movieVersionLabel.value.trim(), idea:inputs.movieIdea.value.trim(),
        genre:inputs.movieGenre.value, duration:Number(inputs.movieDuration.value), frame:inputs.movieFrame.value,
        updatedAt:new Date().toISOString()
      });
      if(!movieWrite(latest)){status.textContent="Не удалось сохранить изменения.";return false;}
      renderMovieProjects(); status.textContent="✓ Основные сведения сохранены.";
      return true;
    };
    saveDraft.addEventListener("click",persist);
    next.addEventListener("click",()=>{if(persist())openMovieStage(projectId,0);});
    actions.append(back,saveDraft,next,status); panel.append(head,form,actions); panel.hidden=false; panel.setAttribute("data-active-stage","details");
    requestAnimationFrame(()=>panel.scrollIntoView({behavior:"smooth",block:"start"}));
  };
  const openMovieStage = (projectId,stageIndex) => {
    const projects=movieRead(); const project=projects.find(item=>item.id===projectId); const panel=ensureMovieWorkflowPanel();
    if(!project||!panel||stageIndex<0||stageIndex>=movieStages.length)return;
    const done=Array.isArray(project.completedSteps)?project.completedSteps:[];
    if(stageIndex>0&&!done.includes(movieStages[stageIndex-1].key)){const feedback=$("#movieFeedback");if(feedback)feedback.textContent="Сначала завершите предыдущий этап.";return;}
    activeMovieId=projectId; setMovieCreationFormVisible(false); updateMovieStageCards();
    const stage=movieStages[stageIndex]; panel.replaceChildren();
    const head=document.createElement("div"); head.className="movie-workflow-head";
    const title=document.createElement("h2"); title.textContent="Этап "+(stageIndex+1)+" из 4 · "+stage.title;
    const edition=movieEditionLabel(project);
    const subtitle=document.createElement("p"); subtitle.textContent="Фильм: "+project.name+(edition?" · "+edition:"")+" · "+(done.includes(stage.key)?"Этап сохранён — его можно редактировать.":"Заполните материалы и сохраните, чтобы открыть следующий этап.");
    head.append(title,subtitle);
    const form=document.createElement("div"); form.className="movie-stage-fields"; form.style.cssText="display:grid;grid-template-columns:minmax(0,1fr);gap:14px;width:100%;margin:16px 0;"; const inputs={};
    stage.fields.forEach(([key,labelText,placeholder])=>{
      const wrap=document.createElement("label"); wrap.className="movie-stage-field"; wrap.style.cssText="display:grid;gap:9px;width:100%;min-width:0;padding:14px;border:1px solid rgba(166,154,187,.22);border-radius:12px;background:rgba(17,16,32,.72);color:#c4bed5;";
      const label=document.createElement("span"); label.textContent=labelText; label.style.cssText="display:block;font-size:13px;font-weight:700;color:#e5def5;";
      const textarea=document.createElement("textarea"); textarea.rows=(key==="story"||key==="storyboard")?7:6; textarea.maxLength=30000; textarea.placeholder=placeholder; textarea.style.cssText="display:block;width:100%;min-height:150px;padding:13px;border:1px solid rgba(166,154,187,.35);border-radius:9px;background:#0f0e1d;color:#eee9fa;font:inherit;font-size:14px;line-height:1.55;resize:vertical;visibility:visible;opacity:1;";
      textarea.value=project[key]||(key==="story"?project.idea||"":""); inputs[key]=textarea; wrap.append(label,textarea); form.append(wrap);
    });
    let showTitlesControl=null;
    if(stage.key==="edit"){
      const titlesWrap=document.createElement("label");
      titlesWrap.className="movie-stage-field";
      titlesWrap.style.cssText="display:flex;align-items:center;gap:12px;padding:14px;border:1px solid rgba(166,154,187,.22);border-radius:12px;background:rgba(17,16,32,.72);color:#e5def5;";
      showTitlesControl=document.createElement("input");
      showTitlesControl.type="checkbox";
      showTitlesControl.checked=project.showTitles!==false;
      showTitlesControl.style.cssText="width:20px;height:20px;accent-color:#a98aff;flex:0 0 auto;";
      const titlesLabel=document.createElement("span");
      titlesLabel.textContent="Показывать титры (вступительные, имена персонажей и заключительные)";
      titlesWrap.append(showTitlesControl,titlesLabel);
      form.append(titlesWrap);
    }
    const aiTools=document.createElement("div"); aiTools.className="movie-stage-ai-tools";
    aiTools.style.cssText="display:flex;flex-wrap:wrap;gap:10px;margin:14px 0;width:100%;";
    let aiStatus=null;
    if(["story","characters","voices","edit"].includes(stage.key)){
      const aiButton=document.createElement("button"); aiButton.type="button"; aiButton.className="primary-button"; aiButton.textContent="✦ Создать с Studio AI";
      const manualButton=document.createElement("button"); manualButton.type="button"; manualButton.className="secondary-button"; manualButton.textContent="✍ Заполнить самостоятельно";
      aiStatus=document.createElement("p"); aiStatus.className="movie-stage-feedback"; aiStatus.setAttribute("role","status"); aiStatus.setAttribute("aria-live","polite"); aiStatus.style.cssText="display:block;flex-basis:100%;margin:4px 0;padding:10px 12px;border-radius:10px;background:rgba(157,121,235,.12);font-size:13px;";
      const stageHints={
        story:"Studio AI создаст сценарий и раскадровку по идее фильма.",
        characters:"Studio AI разработает персонажей и сохранит визуальную непрерывность.",
        voices:"Studio AI подготовит распределение голосов, реплики, музыку и звуковые эффекты.",
        edit:"Studio AI составит подробный план монтажа и будущего экспорта."
      };
      aiStatus.textContent=stageHints[stage.key];
      manualButton.addEventListener("click",()=>{const first=Object.values(inputs)[0];first?.focus();aiStatus.textContent="Можно заполнить материалы самостоятельно. Ваш текст сохранится после нажатия кнопки сохранения.";});
      aiButton.addEventListener("click",async()=>{
        aiButton.disabled=true;manualButton.disabled=true;aiButton.textContent="Studio AI работает…";
        aiStatus.textContent="Изучаю материалы фильма и готовлю результат для этого этапа…";
        const latest=movieRead().find(item=>item.id===projectId)||project;
        const title=String(latest.name||"Без названия").slice(0,100);
        const idea=String(latest.idea||"").slice(0,5000);
        const story=String(latest.story||latest.idea||"").slice(0,16000);
        const storyboard=String(latest.storyboard||"").slice(0,7000);
        const characters=String(latest.characters||"").slice(0,7000);
        const voices=String(latest.voices||"").slice(0,9000);
        const edit=String(latest.edit||"").slice(0,7000);
        let prompt="";
        if(stage.key==="story"){
          prompt=[
            "Ты — сценарист и режиссёр раскадровки PWA Studio.",
            "Разработай сценарий фильма «"+title+"» и подробную раскадровку.",
            "Исходная идея: "+(idea||"Пользователь пока не добавил отдельное описание идеи. Развивай название и имеющиеся материалы бережно."),
            "Жанр: "+String(latest.genre||"не указан")+". Заявленная длительность: "+String(latest.duration||5)+" минут. Кадр: "+String(latest.frame||"16:9")+".",
            "Если ниже уже есть сценарий или раскадровка, улучшай и развивай их, сохраняя имена, факты, сюжетные решения и авторский замысел. Не переписывай без необходимости уже готовый материал.",
            "Верни строго два раздела с точными заголовками: === СЦЕНАРИЙ === и === РАСКАДРОВКА ===.",
            "В сценарии: логлайн, персонажи в кратком виде, сцены по порядку, место/время, действия и диалоги, кульминация и финал. Соблюдай заявленную длительность; если история длиннее, честно укажи ориентировочный хронометраж.",
            "В раскадровке: для каждой сцены нумерованные кадры, крупность, композиция, движение камеры, действие, свет/цвет, переход и ориентировочная длительность. Учитывай, что это план, а не готовое видео.",
            "Пиши по-русски. Не добавляй опасных инструкций, не выдавай вымысел за реальные факты.",
            "\nТЕКУЩИЙ СЦЕНАРИЙ:\n"+story,
            "\nТЕКУЩАЯ РАСКАДРОВКА:\n"+storyboard
          ].join("\n");
        }else if(stage.key==="characters"){
          prompt=[
            "Ты — художник-постановщик и специалист по дизайну персонажей PWA Studio.",
            "Создай подробную библию персонажей фильма «"+title+"» на основе сценария и раскадровки.",
            "Не меняй сюжет, имена, возраст и отношения, если они уже указаны. Не добавляй новых важных героев без необходимости. Для каждого героя опиши роль, возраст (только если известен), лицо, телосложение, волосы, одежду, обувь, аксессуары, характер, пластику, мимику, манеру держаться и отличительные детали.",
            "Добавь отдельные блоки: визуальные референсы словами для генерации; палитра и материалы; правила постоянства внешности между сценами; что нельзя менять от кадра к кадру; варианты одежды только если они обоснованы сценой.",
            "Если персонаж появляется только голосом, явно отметь это и не придумывай ему видимую внешность. Не приписывай реальным людям неуказанные особенности.",
            "Пиши по-русски, структурированно и практически, чтобы описание можно было использовать как основу для генерации изображений и видео.",
            "\nСЦЕНАРИЙ:\n"+story,
            "\nРАСКАДРОВКА:\n"+storyboard,
            "\nТЕКУЩИЕ ОПИСАНИЯ ПЕРСОНАЖЕЙ:\n"+String(inputs.characters?.value||characters).slice(0,7000)
          ].join("\n");
        }else if(stage.key==="voices"){
          prompt=[
            "Ты — режиссёр по звуку и специалист по озвучке PWA Studio.",
            "Подготовь полный практический план голосов и звука для фильма «"+title+"».",
            "Используй сценарий, раскадровку и персонажей. Не меняй сюжет и имена. Точные реплики бери из сценария, не придумывай события.",
            "Структура: 1) язык и общий стиль; 2) таблица персонаж → тип/тембр/возрастное звучание/манера речи/темп/эмоция; 3) реплики и голос за кадром по сценам; 4) музыка по сценам и переходам; 5) звуковые эффекты и атмосфера; 6) технические заметки для будущей генерации.",
            "Пиши по-русски, конкретно. Художественные предложения помечай как предложения. Не утверждай, что аудио уже создано.",
            "\nСЦЕНАРИЙ:\n"+story,
            "\nРАСКАДРОВКА:\n"+storyboard,
            "\nПЕРСОНАЖИ:\n"+characters,
            "\nТЕКУЩИЙ ПЛАН ОЗВУЧКИ:\n"+String(inputs.voices?.value||voices||"Нет.").slice(0,5000)
          ].join("\n");
        }else{
          prompt=[
            "Ты — режиссёр монтажа и супервайзер постпроизводства PWA Studio.",
            "Составь подробный план монтажа и будущего экспорта фильма «"+title+"» по предоставленным материалам.",
            "Сохраняй сюжет, порядок событий, имена и визуальные решения. Не добавляй новые сцены, если их нет в сценарии; допустимы только технические предложения, явно помеченные как предложения.",
            "Структура: 1) монтажная концепция и ориентировочный хронометраж; 2) последовательность сцен с длительностью, ключевыми кадрами и склейками; 3) темп и ритм; 4) цветокоррекция и визуальная непрерывность; 5) размещение диалогов, музыки и эффектов с учётом плана озвучки; 6) титры только согласно настройке пользователя; 7) параметры будущего экспорта и список контроля качества.",
            "Настройка титров: "+(showTitlesControl?.checked?"ТИТРЫ ВКЛЮЧЕНЫ — предложи уместные вступительные, имена персонажей и заключительные титры.":"ТИТРЫ ОТКЛЮЧЕНЫ — не добавляй никаких титров, надписей, имён персонажей или заключительных заставок; оставь только изображение и звук."),
            "Учитывай настройки проекта: длительность "+String(latest.duration||5)+" минут, кадр "+String(latest.frame||"16:9")+". Предлагай Full HD и 24 кадра/с только как параметры будущего экспорта, не заявляй, что рендер уже выполнен.",
            "Пиши по-русски, практично и по сценам.",
            "\nСЦЕНАРИЙ:\n"+story,
            "\nРАСКАДРОВКА:\n"+storyboard,
            "\nПЕРСОНАЖИ:\n"+characters,
            "\nПЛАН ОЗВУЧКИ:\n"+voices,
            "\nТЕКУЩИЙ ПЛАН МОНТАЖА:\n"+String(inputs.edit?.value||edit||"Нет.").slice(0,7000)
          ].join("\n");
        }
        try{
          const result=await apiRequest("/api/chat",{method:"POST",body:JSON.stringify({message:prompt,history:[]})});
          const generated=String(result.reply||"").trim();
          if(!generated)throw new Error("Studio AI вернул пустой ответ.");
          if(stage.key==="story"){
            const storyMarker="=== СЦЕНАРИЙ ===";
            const boardMarker="=== РАСКАДРОВКА ===";
            const storyAt=generated.indexOf(storyMarker);
            const boardAt=generated.indexOf(boardMarker);
            if(storyAt>=0&&boardAt>storyAt){
              inputs.story.value=generated.slice(storyAt+storyMarker.length,boardAt).trim();
              inputs.storyboard.value=generated.slice(boardAt+boardMarker.length).trim();
            }else{
              inputs.story.value=generated;
              aiStatus.textContent="✓ Черновик сценария создан. Если раскадровка не выделилась отдельно, попроси Studio AI повторить с двумя точными заголовками.";
            }
          }else{
            const key=stage.key==="characters"?"characters":stage.key==="voices"?"voices":"edit";
            if(inputs[key])inputs[key].value=generated;
          }
          Object.values(inputs).forEach(input=>input.dispatchEvent(new Event("input",{bubbles:true})));
          if(!aiStatus.textContent.startsWith("✓ Черновик сценария"))aiStatus.textContent="✓ Материалы этапа подготовлены. Проверь их, при необходимости отредактируй и нажми «Сохранить черновик» или кнопку завершения этапа.";
          Object.values(inputs)[0]?.focus();
        }catch(error){
          aiStatus.textContent="Не удалось создать материалы: "+(error?.message||"ошибка соединения")+". Можно заполнить поля самостоятельно.";
        }finally{
          aiButton.disabled=false;manualButton.disabled=false;aiButton.textContent="✦ Создать с Studio AI";
        }
      });
      aiTools.append(aiButton,manualButton,aiStatus);
    }
    const actions=document.createElement("div"); actions.className="movie-stage-actions";
    const draft=document.createElement("button"); draft.type="button"; draft.className="secondary-button"; draft.textContent="Сохранить черновик";
    const draftStatus=document.createElement("p"); draftStatus.className="movie-stage-feedback"; draftStatus.setAttribute("role","status"); draftStatus.setAttribute("aria-live","polite"); draftStatus.style.cssText="display:block;flex-basis:100%;margin:8px 0;padding:10px 12px;border-radius:10px;background:rgba(16,185,129,.12);font-size:14px;";
    let draftStatusTimer=null;
    draft.addEventListener("click",()=>{
      if(draftStatusTimer)clearTimeout(draftStatusTimer);
      draftStatus.textContent="";
      draft.disabled=true; draftStatus.textContent="Сохраняю черновик…";
      try{
        const latest=movieRead(); const index=latest.findIndex(item=>item.id===projectId);
        if(index<0){draftStatus.textContent="Не удалось найти этот фильм. Вернитесь к проекту и откройте этап снова.";return;}
        const current=latest[index]; addMovieVersion(current);
        stage.fields.forEach(([key])=>{current[key]=inputs[key].value.trim();});
        if(stage.key==="edit"&&showTitlesControl)current.showTitles=showTitlesControl.checked;
        if(stage.key==="story" && current.story) current.idea=current.story;
        current.updatedAt=new Date().toISOString();
        if(!movieWrite(latest)){draftStatus.textContent="Сохранение не удалось. Проверьте сообщение вверху страницы.";return;}
        draftStatus.textContent="✓ Черновик этапа «"+stage.title+"» сохранён. Этап не отмечен завершённым.";
        const savedMessage=draftStatus.textContent;
        draftStatusTimer=setTimeout(()=>{if(draftStatus.textContent===savedMessage)draftStatus.textContent="";},4000);
        const feedback=$("#movieFeedback"); if(feedback)feedback.textContent=savedMessage;
        renderMovieProjects();
      }catch(error){
        draftStatus.textContent="Ошибка сохранения: "+(error&&error.message?error.message:"неизвестная ошибка");
      }finally{draft.disabled=false;}
    });
    const close=document.createElement("button"); close.type="button"; close.className="secondary-button"; close.textContent="← К проекту"; close.addEventListener("click",()=>{panel.hidden=true;setMovieCreationFormVisible(true);});
    const save=document.createElement("button"); save.type="button"; save.className="primary-button"; save.textContent=stageIndex===3?"Завершить этап":"Сохранить и открыть следующий этап →";
    save.addEventListener("click",()=>{
      const emptyField=stage.fields.find(([key])=>!inputs[key].value.trim());
      if(emptyField){$("#movieFeedback").textContent="Заполните поле «"+emptyField[1]+"», прежде чем завершить этап.";inputs[emptyField[0]].focus();return;}
      const latest=movieRead(); const index=latest.findIndex(item=>item.id===projectId); if(index<0)return;
      const current=latest[index]; addMovieVersion(current);
      stage.fields.forEach(([key])=>{current[key]=inputs[key].value.trim();});
      if(stage.key==="edit"&&showTitlesControl)current.showTitles=showTitlesControl.checked;
      current.completedSteps=(Array.isArray(current.completedSteps)?current.completedSteps:[]).filter(key=>movieStages.findIndex(item=>item.key===key)<=stageIndex);
      if(!current.completedSteps.includes(stage.key))current.completedSteps.push(stage.key);
      current.workflowStep=Math.min(stageIndex+1,4); current.updatedAt=new Date().toISOString();
      if(!movieWrite(latest))return;
      renderMovieProjects(); $("#movieFeedback").textContent="✓ Этап «"+stage.title+"» сохранён в фильме «"+current.name+"».";
      if(stageIndex<3)openMovieStage(projectId,stageIndex+1);
      else {
        panel.hidden=false; panel.replaceChildren();
        const complete=document.createElement("div"); complete.className="movie-workflow-complete";
        const h=document.createElement("h2"); h.textContent="✓ Подготовительные этапы завершены";
        const p=document.createElement("p"); p.textContent="Все материалы фильма сохранены. Генерация видео и реальный экспорт пока не подключены.";
        const back=document.createElement("button"); back.type="button"; back.className="secondary-button"; back.textContent="Вернуться к проекту"; back.addEventListener("click",()=>{panel.hidden=true;setMovieCreationFormVisible(true);});
        complete.append(h,p,back); panel.append(complete);
      }
    });
    const previous= document.createElement("button"); previous.type="button"; previous.className="secondary-button"; previous.textContent="← Предыдущий лист";
    previous.addEventListener("click",()=>stageIndex===0?openMovieDetailsStage(projectId):openMovieStage(projectId,stageIndex-1));
    actions.append(previous,draft,close,save,draftStatus); panel.append(head,aiTools,form,actions); panel.hidden=false; panel.setAttribute("data-active-stage",stage.key); requestAnimationFrame(()=>panel.scrollIntoView({behavior:"smooth",block:"start"}));
  };
  const openMovieAssetPicker = async projectId => {
    const panel = ensureMovieWorkflowPanel();
    const project = movieRead().find(item => item.id === projectId);
    if (!panel || !project) return;
    panel.replaceChildren();
    panel.hidden = false;
    const head = document.createElement("div"); head.className = "movie-workflow-head";
    const title = document.createElement("h2"); title.textContent = "Материалы фильма";
    const subtitle = document.createElement("p"); subtitle.textContent = "Выбирайте оригиналы из личной медиатеки. Файлы не копируются — фильм получает только ссылку на материал.";
    head.append(title, subtitle);
    const status = document.createElement("p"); status.className = "movie-stage-note"; status.setAttribute("role", "status"); status.textContent = "Загружаем материалы…";
    const body = document.createElement("div"); body.className = "movie-media-picker";
    const back = document.createElement("button"); back.type = "button"; back.className = "secondary-button"; back.textContent = "← К этапам фильма";
    back.addEventListener("click", () => openMovieOverview(projectId));
    panel.append(head, status, body, back);
    requestAnimationFrame(() => panel.scrollIntoView({ behavior: "smooth", block: "start" }));
    if (!authSession?.access_token || !authSession?.user?.id) {
      status.textContent = "Чтобы прикреплять материалы к фильму, войдите в аккаунт. Гостевые черновики остаются только в браузере.";
      return;
    }
    if (!isUuid(project.id)) {
      status.textContent = "Не удалось определить облачный проект фильма. Сохраните фильм и попробуйте ещё раз.";
      return;
    }
    try {
      // Ensure the project row exists before the API validates project ownership.
      // Never upsert an existing row here: the local draft may be stale and must
      // not overwrite newer cloud settings merely because the picker was opened.
      if (!supabaseClient) throw new Error("Облачная база недоступна. Проверьте подключение Supabase.");
      const ownerId = authSession.user.id;
      const { data: existingProject, error: lookupError } = await supabaseClient
        .from("projects").select("id").eq("id", project.id).eq("owner_id", ownerId)
        .eq("project_type", "movie").maybeSingle();
      if (lookupError) throw lookupError;
      if (!existingProject) {
        const { error: projectError } = await supabaseClient.from("projects").insert(
          movieToCloudRow(project, ownerId)
        );
        if (projectError) throw projectError;
      }
      const pageSize = 100;
      const loadAllPages = async path => {
        const collected = [];
        for (let offset = 0; ; offset += pageSize) {
          const page = await apiRequest(path + (path.includes("?") ? "&" : "?") + "limit=" + pageSize + "&offset=" + offset);
          if (!Array.isArray(page)) throw new Error("Сервер вернул неверный формат списка материалов.");
          collected.push(...page);
          if (page.length < pageSize) return collected;
        }
      };
      const [assets, links] = await Promise.all([
        loadAllPages("/api/media/assets?archived_only=false"),
        loadAllPages("/api/media/links?workspace_key=mini_cinema&project_id=" + encodeURIComponent(project.id))
      ]);
      const linkedIds = new Set(links.map(link => link.asset_id));
      const assetById = new Map(assets.map(asset => [asset.id, asset]));
      const linkedHead = document.createElement("h3"); linkedHead.textContent = "Уже в этом фильме (" + links.length + ")";
      const linkedList = document.createElement("div"); linkedList.className = "movie-media-linked-list";
      if (!links.length) {
        const empty = document.createElement("p"); empty.className = "movie-stage-note"; empty.textContent = "Пока материалы не прикреплены.";
        linkedList.appendChild(empty);
      }
      links.forEach(link => {
        const row = document.createElement("div"); row.className = "movie-media-row";
        const name = document.createElement("span");
        name.textContent = (assetById.get(link.asset_id)?.file_name || link.metadata?.label || "Материал") + " · " + link.relation_type;
        const unlink = document.createElement("button"); unlink.type = "button"; unlink.className = "secondary-button"; unlink.textContent = "Убрать из фильма";
        unlink.addEventListener("click", async () => {
          unlink.disabled = true;
          try {
            await apiRequest("/api/media/links/" + encodeURIComponent(link.id), { method: "DELETE" });
            await openMovieAssetPicker(projectId);
          } catch (error) { status.textContent = error.message || "Не удалось убрать связь."; unlink.disabled = false; }
        });
        row.append(name, unlink); linkedList.appendChild(row);
      });
      const availableHead = document.createElement("h3"); availableHead.textContent = "Добавить из медиатеки";
      const search = document.createElement("input"); search.type = "search"; search.className = "movie-media-search"; search.placeholder = "Найти материал по названию…"; search.setAttribute("aria-label", "Поиск материала");
      const selection = document.createElement("div"); selection.className = "movie-media-asset-list";
      const add = document.createElement("button"); add.type = "button"; add.className = "primary-button"; add.textContent = "Добавить выбранные материалы";
      const selected = new Map();
      const renderAssets = () => {
        selection.replaceChildren();
        const query = search.value.trim().toLocaleLowerCase();
        const available = assets.filter(asset => !linkedIds.has(asset.id) && String(asset.file_name || "").toLocaleLowerCase().includes(query));
        if (!available.length) {
          const empty = document.createElement("p"); empty.className = "movie-stage-note";
          empty.textContent = assets.length ? "Новых материалов по этому запросу нет." : "Медиатека пуста. Сначала загрузите материалы в разделе «Медиатека».";
          selection.appendChild(empty);
        }
        available.forEach(asset => {
          const row = document.createElement("label"); row.className = "movie-media-row";
          const check = document.createElement("input"); check.type = "checkbox"; check.checked = selected.has(asset.id);
          check.addEventListener("change", () => check.checked ? selected.set(asset.id, relation.value) : selected.delete(asset.id));
          const name = document.createElement("span"); name.textContent = (asset.file_name || "Без названия") + " · " + (asset.file_type || asset.metadata?.mime_type || "файл");
          const relation = document.createElement("select"); relation.setAttribute("aria-label", "Роль материала");
          [["reference","Референс"],["input","Исходник"],["attachment","Вложение"],["cover","Обложка"],["soundtrack","Саундтрек"],["output","Результат"]].forEach(([value,label]) => {
            const option = document.createElement("option"); option.value = value; option.textContent = label; relation.appendChild(option);
          });
          relation.value = selected.get(asset.id) || "reference";
          relation.addEventListener("change", () => { if (selected.has(asset.id)) selected.set(asset.id, relation.value); });
          row.append(check, name, relation); selection.appendChild(row);
        });
      };
      search.addEventListener("input", renderAssets);
      add.addEventListener("click", async () => {
        if (!selected.size) { status.textContent = "Сначала отметьте материалы, которые нужно добавить."; return; }
        add.disabled = true; status.textContent = "Добавляем ссылки на материалы…";
        try {
          for (const [assetId, relationType] of selected.entries()) {
            await apiRequest("/api/media/links", { method: "POST", body: JSON.stringify({
              asset_id: assetId, project_id: project.id, workspace_key: "mini_cinema",
              relation_type: relationType, metadata: { label: project.name || "Материал фильма" }
            }) });
          }
          await openMovieAssetPicker(projectId);
        } catch (error) {
          const message = error.message || "Не удалось добавить некоторые материалы.";
          // A network failure may happen after the server committed a link. Reload
          // the server state before allowing another attempt, avoiding duplicate links.
          await openMovieAssetPicker(projectId);
          const refreshedStatus = panel.querySelector('[role="status"]');
          if (refreshedStatus) refreshedStatus.textContent = message + " Список обновлён — проверьте, что уже добавлено.";
        }
      });
      renderAssets();
      body.append(linkedHead, linkedList, availableHead, search, selection, add);
      status.textContent = "Загружено материалов: " + assets.length + "; связей фильма: " + links.length + ". Все страницы списка проверены. Связи не создают копии файлов.";
    } catch (error) {
      status.textContent = error.message || "Не удалось загрузить материалы фильма. Проверьте вход и доступ к медиатеке.";
    }
  };
  const openMovieOverview = projectId => {
    const project=movieRead().find(item=>item.id===projectId); const panel=ensureMovieWorkflowPanel();
    if(!project||!panel)return;
    activeMovieId=projectId; updateMovieStageCards(); panel.replaceChildren();
    const done=Array.isArray(project.completedSteps)?project.completedSteps:[];
    const allDone=movieStages.every(stage=>done.includes(stage.key));
    const head=document.createElement("div"); head.className="movie-workflow-head";
    const title=document.createElement("h2"); title.textContent=allDone?"✓ Все этапы завершены":"Рабочие этапы фильма";
    const edition=movieEditionLabel(project);
    const subtitle=document.createElement("p"); subtitle.textContent="Фильм: "+project.name+(edition?" · "+edition:"")+" · "+movieProgress(project)+". Выберите доступный этап для просмотра или редактирования.";
    head.append(title,subtitle);
    const list=document.createElement("div"); list.className="movie-stage-fields";
    movieStages.forEach((stage,index)=>{
      const row=document.createElement("div"); row.className="movie-stage-field";
      const isDone=done.includes(stage.key); const unlocked=index===0||done.includes(movieStages[index-1].key);
      const label=document.createElement("span"); label.textContent=(index+1)+". "+stage.title+" · "+(isDone?"Сохранён":unlocked?"Черновик":"Заблокирован до завершения предыдущего этапа");
      const button=document.createElement("button"); button.type="button"; button.className="secondary-button"; button.textContent=unlocked?"Открыть этап":"Недоступен"; button.disabled=!unlocked;
      button.addEventListener("click",()=>openMovieStage(projectId,index));
      row.append(label,button); list.append(row);
    });
    const materials=document.createElement("button"); materials.type="button"; materials.className="primary-button"; materials.textContent="▧ Материалы фильма"; materials.addEventListener("click",()=>openMovieAssetPicker(projectId));
    const note=document.createElement("p"); note.className="movie-stage-note"; note.textContent="Генерация видео и реальный экспорт пока не подключены.";
    const back=document.createElement("button"); back.type="button"; back.className="secondary-button"; back.textContent="← К списку фильмов"; back.addEventListener("click",()=>{panel.hidden=true;});
    panel.append(head,list,materials,note,back); panel.hidden=false; panel.removeAttribute("data-active-stage");
    requestAnimationFrame(()=>panel.scrollIntoView({behavior:"smooth",block:"start"}));
  };
  const renderMovieProjects = () => {
    const list=$("#movieProjectList"); if(!list)return;
    const projects=movieRead(); const count=$("#movieCount");
    if(count)count.textContent=projects.length+(projects.length===1?" проект":projects.length>1&&projects.length<5?" проекта":" проектов");
    if(!projects.length){
      list.innerHTML='<div class="movie-empty"><span>✧</span><b>Здесь появятся ваши фильмы</b><small>Создайте первый проект, чтобы начать свою кинематографическую историю.</small></div>';
      activeMovieId=null; updateMovieStageCards(); return;
    }
    if(!projects.some(item=>item.id===activeMovieId))activeMovieId=projects[0].id;
    list.replaceChildren();
    projects.forEach((project,index)=>{
      const card=document.createElement("article"); card.className="movie-project-card movie-project-accordion"; card.classList.toggle("is-active",project.id===activeMovieId);
      const toggle=document.createElement("button"); toggle.type="button"; toggle.className="movie-project-toggle"; toggle.setAttribute("aria-expanded","false");
      const number=document.createElement("span"); number.className="movie-project-number"; number.textContent=String(index+1).padStart(2,"0");
      const heading=document.createElement("span"); heading.className="movie-project-heading";
      const title=document.createElement("b"); title.textContent=project.name||"Без названия";
      const details=document.createElement("small"); details.textContent=[movieEditionLabel(project),project.genre||"Жанр не указан",(project.duration||5)+" мин",project.frame||"16:9"].filter(Boolean).join(" · ");
      heading.append(title,details); const chevron=document.createElement("span"); chevron.className="movie-project-chevron"; chevron.textContent="⌄"; toggle.append(number,heading,chevron);
      const panel=document.createElement("div"); panel.className="movie-project-details"; panel.hidden=true;
      const idea=document.createElement("p"); idea.textContent=movieCardDescription(project);
      const progress=document.createElement("small"); progress.className="movie-project-progress"; progress.textContent=movieProgress(project);
      const date=document.createElement("span"); date.className="movie-project-date"; date.textContent="Изменён: "+movieDate(project.updatedAt||project.createdAt);
      const conflictNotice=document.createElement("small"); conflictNotice.className="movie-project-progress";
      conflictNotice.hidden=!project.cloudConflict;
      conflictNotice.setAttribute("role","alert");
      conflictNotice.textContent="⚠ Конфликт версий: облачный фильм изменён на другом устройстве. Локальный черновик сохранён и не будет отправлен поверх облачной версии.";
      const actions=document.createElement("div"); actions.className="movie-project-actions";
      const makeAction=(label,style,handler)=>{const button=document.createElement("button");button.type="button";button.className=style;button.textContent=label;button.addEventListener("click",handler);return button;};
      if(project.cloudConflict){
        const resolve=makeAction("Загрузить облачную версию","secondary-button",async()=>{
          if(!window.confirm("Перед загрузкой облачной версии будет скачана резервная копия вашего локального черновика. Продолжить?"))return;
          try{
            const {data,error}=await supabaseClient.from("projects")
              .select("id,owner_id,title,description,project_type,status,settings,created_at,updated_at")
              .eq("id",project.id).eq("owner_id",authSession?.user?.id).eq("project_type","movie").maybeSingle();
            if(error)throw error;
            if(!data)throw new Error("Облачная версия не найдена. Локальный черновик не изменён.");
            const backup={format:"PWA Studio movie conflict backup",schemaVersion:1,exportedAt:new Date().toISOString(),project};
            const blob=new Blob([JSON.stringify(backup,null,2)],{type:"application/json;charset=utf-8"});
            const url=URL.createObjectURL(blob);
            const safeName=String(project.name||"movie").replace(/[^a-zа-яё0-9_-]+/gi,"-").slice(0,60)||"movie";
            const link=document.createElement("a");link.href=url;link.download="pwa-studio-conflict-"+safeName+".json";
            document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
            const latest=movieRead().filter(item=>item.id!==project.id);
            latest.push(movieFromCloudRow(data));
            if(!movieWrite(latest))throw new Error("Резервная копия скачана, но не удалось сохранить облачную версию локально.");
            renderMovieProjects();
            $("#movieFeedback").textContent="Облачная версия загружена. Локальный конфликтный черновик предварительно скачан отдельным JSON-файлом.";
          }catch(error){window.alert("Не удалось разрешить конфликт: "+(error.message||"ошибка синхронизации."));}
        });
        actions.append(resolve);
      }
      const edit=makeAction("✎ Этапы и материалы","secondary-button",()=>{
        activeMovieId=project.id; openMovieOverview(project.id);
      });
      const editDetails=makeAction("Изменить сведения","secondary-button",()=>openMovieDetailsStage(project.id));
      const rename=makeAction("✎ Переименовать фильм","secondary-button",()=>{
        const latest=movieRead(); const original=latest.find(item=>item.id===project.id); if(!original)return;
        const entered=window.prompt("Введите новое название фильма:",original.name||"");
        if(entered===null)return;
        const nextName=entered.trim();
        if(!nextName){window.alert("Название фильма не может быть пустым.");return;}
        if(nextName===(original.name||""))return;
        addMovieVersion(original);
        original.name=nextName; original.updatedAt=new Date().toISOString();
        if(!movieWrite(latest))return;
        renderMovieProjects();
        $("#movieFeedback").textContent="✓ Название фильма изменено на «"+nextName+"». Сценарий, этапы и их прогресс сохранены без изменений.";
      });
      const copy=makeAction("⧉ Создать копию","secondary-button",()=>{
        const latest=movieRead(); const original=latest.find(item=>item.id===project.id); if(!original)return;
        const clone={...movieSnapshot(original),id:movieId(),name:(original.name||"Фильм")+" — копия",createdAt:new Date().toISOString(),updatedAt:new Date().toISOString(),versions:[]};
        // Media links belong to the original project; clear copied reference IDs to avoid stale references.
        if(Array.isArray(clone.charactersData))clone.charactersData=clone.charactersData.map(character=>({...character,reference_asset_ids:[]}));
        latest.unshift(clone); if(movieWrite(latest)){activeMovieId=clone.id;renderMovieProjects();$("#movieFeedback").textContent="Копия создана. Сценарий и персонажи скопированы; материалы и референсы нужно прикрепить к копии отдельно. Оригинал не изменён.";}
      });
      const version=makeAction("↶ История версий ("+(project.versions||[]).length+")","secondary-button",()=>{
        const current=movieRead().find(item=>item.id===project.id); if(!current)return;
        const versions=Array.isArray(current.versions)?current.versions:[];
        if(!versions.length){$("#movieFeedback").textContent="Пока нет сохранённых версий. Они создаются автоматически перед изменениями.";return;}
        let selectedIndex=0;
        const overlay=document.createElement("div");
        overlay.className="movie-history-overlay";
        overlay.setAttribute("role","dialog");
        overlay.setAttribute("aria-modal","true");
        overlay.setAttribute("aria-labelledby","movieHistoryTitle");
        const dialog=document.createElement("div"); dialog.className="movie-history-dialog";
        const heading=document.createElement("div"); heading.className="movie-history-heading";
        const title=document.createElement("h2"); title.id="movieHistoryTitle"; title.textContent="История версий";
        const close=makeAction("×","secondary-button",()=>overlay.remove()); close.setAttribute("aria-label","Закрыть историю");
        heading.append(title,close);
        const intro=document.createElement("p"); intro.className="movie-history-intro"; intro.textContent="Сначала выберите версию и просмотрите её содержимое. Текущий фильм не изменится, пока вы отдельно не подтвердите восстановление.";
        const layout=document.createElement("div"); layout.className="movie-history-layout";
        const list=document.createElement("div"); list.className="movie-history-list";
        const preview=document.createElement("div"); preview.className="movie-history-preview";
        const renderPreview=()=>{
          const entry=versions[selectedIndex]||{}; const data=entry.data||{};
          preview.replaceChildren();
          const meta=document.createElement("div"); meta.className="movie-history-meta";
          meta.textContent="Версия "+(selectedIndex+1)+" из "+versions.length+" · "+movieDate(entry.savedAt);
          const name=document.createElement("h3"); name.textContent=data.name||current.name||"Без названия";
          const facts=document.createElement("p"); facts.className="movie-history-facts";
          facts.textContent=[data.genre||"Жанр не указан",data.duration||"Длительность не указана",data.frame||"Формат не указан",(data.completedSteps||[]).length+" из 4 этапов"].join(" · ");
          preview.append(meta,name,facts);
          const addSection=(label,value)=>{
            const section=document.createElement("section"); section.className="movie-history-section";
            const h=document.createElement("b"); h.textContent=label;
            const body=document.createElement("p"); body.textContent=String(value||"").trim()||"В этой версии поле пустое.";
            section.append(h,body); preview.append(section);
          };
          addSection("Сценарий",data.story||data.idea);
          addSection("Раскадровка",data.storyboard);
          addSection("Персонажи",data.characters);
          addSection("Голоса и звук",data.voices);
          addSection("План монтажа",data.edit);
          const restore=makeAction("Восстановить эту версию","primary-button",async()=>{
            if(!window.confirm("Восстановить версию от "+movieDate(entry.savedAt)+"? Текущая версия будет сохранена в истории. Связи с материалами хранятся отдельно и останутся текущими; референсы персонажей будут сверены с Медиатекой."))return;
            restore.disabled=true; restore.textContent="Проверяем связи с Медиатекой…";
            const restoreUserId=authSession?.user?.id||null;
            const restoreAuthVersion=authContextVersion;
            const restoreBaseUpdatedAt=project.updatedAt||null;
            const restoreContextIsCurrent=()=>restoreAuthVersion===authContextVersion
              && restoreUserId===(authSession?.user?.id||null);
            try{
              const latest=movieRead(); const live=latest.find(item=>item.id===project.id); if(!live)return;
              if((live.updatedAt||null)!==restoreBaseUpdatedAt)throw new Error("Проект уже изменился. Обновите историю и повторите восстановление.");
              const restored=movieSnapshot(versions[selectedIndex].data);
              if(restoreUserId&&authSession?.access_token&&isUuid(project.id)&&Array.isArray(restored.charactersData)){
                const links=await storyboardLoadPages("/api/media/links?workspace_key=character_studio&project_id="+encodeURIComponent(project.id));
                if(!restoreContextIsCurrent())throw new Error("Аккаунт изменился во время восстановления. Повторите попытку.");
                restored.charactersData=restored.charactersData.map(character=>({
                  ...character,
                  reference_asset_ids:links
                    .filter(link=>String(link.metadata?.note||"")==="character:"+character.id&&link.relation_type==="reference")
                    .map(link=>link.asset_id)
                }));
              }else if(Array.isArray(restored.charactersData)){
                restored.charactersData=restored.charactersData.map(character=>({...character,reference_asset_ids:[]}));
              }
              if(!restoreContextIsCurrent())throw new Error("Контекст аккаунта изменился. Версия не применена.");
              const current=movieRead(); const liveIndex=current.findIndex(item=>item.id===project.id); if(liveIndex<0)return;
              if((current[liveIndex].updatedAt||null)!==restoreBaseUpdatedAt)throw new Error("Проект изменился во время проверки. Восстановление отменено, чтобы не затереть новые правки.");
              const currentProject=current[liveIndex]; addMovieVersion(currentProject);
              restored.versions=currentProject.versions;
              restored.updatedAt=new Date().toISOString();
              current[liveIndex]=restored;
              if(movieWrite(current)){overlay.remove();renderMovieProjects();$("#movieFeedback").textContent="Версия восстановлена. Референсы персонажей сверены с текущими связями Медиатеки; сами файлы и остальные связи не удалялись.";}
            }catch(error){
              if(restoreContextIsCurrent())$("#movieFeedback").textContent="Не удалось проверить связи с Медиатекой, версия не восстановлена. Повторите попытку. "+(error.message||"");
            }finally{
              if(restore.isConnected){restore.disabled=false;restore.textContent="Восстановить эту версию";}
            }
          });
          restore.classList.add("movie-history-restore"); preview.append(restore);
        };
        versions.forEach((entry,index)=>{
          const button=document.createElement("button"); button.type="button"; button.className="movie-history-item";
          button.textContent=(index+1)+". "+movieDate(entry.savedAt);
          button.setAttribute("aria-pressed",String(index===selectedIndex));
          button.addEventListener("click",()=>{
            selectedIndex=index;
            [...list.children].forEach((item,i)=>item.setAttribute("aria-pressed",String(i===index)));
            renderPreview();
          });
          list.append(button);
        });
        layout.append(list,preview); dialog.append(heading,intro,layout); overlay.append(dialog);
        overlay.addEventListener("click",event=>{if(event.target===overlay)overlay.remove();});
        document.addEventListener("keydown",function closeOnEscape(event){if(event.key==="Escape"&&overlay.isConnected){overlay.remove();document.removeEventListener("keydown",closeOnEscape);}});
        document.body.append(overlay); renderPreview();
      });
      const remove=makeAction("🗑 Удалить","danger-button",async()=>{
         if(!window.confirm("Удалить фильм «"+(project.name||"Без названия")+"» вместе со всей его историей версий? Связи с материалами будут сняты, сами файлы останутся в Медиатеке. Это действие нельзя отменить."))return;
         remove.disabled=true;
         const deletedIds=readMovieTombstones();
         const needsTombstone=isUuid(project.id)&&!deletedIds.includes(project.id);
         try {
           // Unlink first. Write the tombstone immediately before local removal so a sync timer
           // cannot clear it while the project is still present in local storage.
           if(authSession?.access_token && isUuid(project.id)) {
             const links=await storyboardLoadPages("/api/media/links?project_id="+encodeURIComponent(project.id)+"&include_archived=true");
             for(const link of links) await apiRequest("/api/media/links/"+encodeURIComponent(link.id),{method:"DELETE"});
           }
           if(needsTombstone&&!writeMovieTombstones([...deletedIds,project.id])) {
             remove.disabled=false;
             window.alert("Не удалось сохранить очередь удаления. Проект оставлен на месте; его связи с материалами уже могли быть частично сняты. Повторите удаление. Файлы в Медиатеке сохранены.");
             return;
           }
           const latest=movieRead().filter(item=>item.id!==project.id);
           if(movieWrite(latest)){
             if(activeMovieId===project.id)activeMovieId=latest[0]?.id||null;
             renderMovieProjects();
             const workflow=$("#movieWorkflowPanel");if(workflow)workflow.hidden=true;
             $("#movieFeedback").textContent=authSession?.user?"Проект удалён. Его связи с материалами сняты; оригинальные файлы сохранены в Медиатеке. Удаление проекта отправлено в облако.":"Проект удалён с этого устройства.";
           } else {
             const rolledBack=!needsTombstone||writeMovieTombstones(deletedIds);
             remove.disabled=false;
             window.alert(rolledBack
               ? "Не удалось сохранить удаление проекта. Очередь облачного удаления отменена; проект оставлен на месте."
               : "Не удалось сохранить удаление и отменить очередь облачного удаления. Не закрывайте страницу; проверьте синхронизацию перед продолжением работы.");
           }
         } catch(error) {
           remove.disabled=false;
           window.alert("Не удалось полностью снять связи проекта с материалами. Сам проект оставлен на месте. Если часть связей уже снята, повторите удаление — оставшиеся связи будут обработаны. Файлы в Медиатеке не удаляются.\\n\\n"+(error.message||"Ошибка запроса."));
         }
       });
      const allStagesDone=movieStages.every(stage=>(project.completedSteps||[]).includes(stage.key));
      const stageButton=makeAction((allStagesDone?"Открыть готовый проект":"Продолжить работу")+" · "+movieProgress(project), "primary-button",()=>{
        activeMovieId=project.id;
        if(allStagesDone){openMovieOverview(project.id);return;}
        const next=movieStages.findIndex(stage=>!(project.completedSteps||[]).includes(stage.key));
        openMovieStage(project.id,next<0?0:next);
      });
      actions.append(rename,edit,editDetails,copy,version,remove,stageButton); panel.append(idea,progress,date,conflictNotice,actions);
      toggle.addEventListener("click",()=>{
        const opening=panel.hidden; panel.hidden=!opening; toggle.setAttribute("aria-expanded",String(opening)); chevron.textContent=opening?"⌃":"⌄";
        if(opening){activeMovieId=project.id;updateMovieStageCards();$$(".movie-project-card").forEach(item=>item.classList.remove("is-active"));card.classList.add("is-active");}
      });
      card.append(toggle,panel); list.append(card);
    });
    updateMovieStageCards();
  };
  $("#movieStart").addEventListener("click",()=>{
    editingMovieId=null; $("#movieForm").reset();
    const submit=$("#movieForm button[type='submit']"); if(submit)submit.innerHTML="Сохранить изменения <span>→</span>";
    $("#movieFeedback").textContent="Задайте основу нового фильма. Уже существующие проекты останутся без изменений.";
    $("#movieName").focus(); $("#movieForm").scrollIntoView({behavior:"smooth",block:"center"});
  });

  $("#movieForm").addEventListener("submit",event=>{
    event.preventDefault();
    const name=$("#movieName").value.trim(); if(!name){$("#movieFeedback").textContent="Укажите название будущего фильма.";return;}
    const projects=movieRead(); const existingIndex=editingMovieId?projects.findIndex(item=>item.id===editingMovieId):-1; const now=new Date().toISOString();
    let savedProject;
    if(existingIndex>=0){
      savedProject=projects[existingIndex]; addMovieVersion(savedProject);
      const ideaChanged=(savedProject.idea||"")!==$("#movieIdea").value.trim();
      Object.assign(savedProject,{name,idea:$("#movieIdea").value.trim(),genre:$("#movieGenre").value,seriesNumber:$("#movieSeriesNumber").value?Number($("#movieSeriesNumber").value):null,versionLabel:$("#movieVersionLabel").value.trim(),duration:Number($("#movieDuration").value),frame:$("#movieFrame").value,updatedAt:now});
      if(ideaChanged){savedProject.completedSteps=[];savedProject.workflowStep=0;}
      projects[existingIndex]=savedProject;
    }else{
      savedProject={id:movieId(),name,idea:$("#movieIdea").value.trim(),genre:$("#movieGenre").value,seriesNumber:$("#movieSeriesNumber").value?Number($("#movieSeriesNumber").value):null,versionLabel:$("#movieVersionLabel").value.trim(),duration:Number($("#movieDuration").value),frame:$("#movieFrame").value,createdAt:now,updatedAt:now,...(!authSession?.user?{guestExpiresAt:new Date(Date.now()+24*60*60*1000).toISOString()}:{}),workflowStep:0,completedSteps:[],story:"",storyboard:"",characters:"",voices:"",edit:"",versions:[]};
      projects.unshift(savedProject);
    }
    if(!movieWrite(projects))return;
    activeMovieId=savedProject.id; editingMovieId=savedProject.id;
    const submit=$("#movieForm button[type='submit']"); if(submit)submit.innerHTML="Создать проект фильма <span>→</span>";
    renderMovieProjects();
    $("#movieFeedback").textContent=existingIndex>=0?"✓ Изменения сохранены в проекте «"+name+"».":(!authSession?.user?"✓ Гостевой фильм создан. Он будет храниться в этом браузере 24 часа. Откройте «Гостевое пространство», чтобы скачать копию.":"✓ Фильм «"+name+"» создан. Форма теперь редактирует этот проект; для нового фильма нажмите «Новый фильм». Этап 1 — сценарий и раскадровка — уже доступен.");
    if(!authSession?.user) renderGuestSpace();
    const workflow=$("#movieWorkflowPanel"); if(workflow)workflow.hidden=true;
  });
  $$(".movie-tool-card[data-movie-tool]").forEach((button,index)=>button.addEventListener("click",()=>{
    if(button.disabled)return; const project=movieRead().find(item=>item.id===activeMovieId);
    if(!project){$("#movieFeedback").textContent="Сначала создайте фильм или выберите его в разделе «Мои фильмы».";return;}
    openMovieStage(project.id,index);
  }));
  const workflowStyle=document.createElement("style");
  workflowStyle.textContent=".movie-project-accordion{padding:0!important;overflow:hidden}.movie-project-toggle{display:flex;align-items:center;gap:14px;width:100%;padding:16px 18px;text-align:left;color:inherit;background:transparent;border:0;cursor:pointer}.movie-project-toggle:hover,.movie-project-card.is-active .movie-project-toggle{background:rgba(160,130,230,.08)}.movie-project-number{display:grid;place-items:center;flex:0 0 36px;height:36px;border-radius:11px;background:rgba(157,121,235,.15);color:#c8aaff;font-weight:800;font-size:12px}.movie-project-heading{display:grid;gap:5px;min-width:0;flex:1}.movie-project-heading b{font-size:15px;overflow-wrap:anywhere}.movie-project-heading small,.movie-project-date,.movie-project-progress{color:var(--muted);font-size:12px}.movie-project-chevron{font-size:22px;color:#c8aaff}.movie-project-details{padding:0 18px 18px 68px}.movie-project-details[hidden],.movie-workflow-panel[hidden]{display:none}.movie-project-details p{white-space:pre-wrap;line-height:1.65;margin:0 0 10px;color:var(--text)}.movie-project-progress{display:block;margin:8px 0}.movie-project-actions,.movie-stage-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}.movie-project-actions button,.movie-stage-actions button{min-height:40px}.movie-tool-card:disabled{opacity:.45;cursor:not-allowed;filter:grayscale(.5)}.movie-tool-card.is-locked em{font-style:normal}.movie-workflow-panel{margin:24px 0;padding:22px}.movie-workflow-head h2{margin:0 0 8px}.movie-workflow-head p,.movie-workflow-complete p{color:var(--muted);line-height:1.6}.movie-stage-fields{display:grid;gap:16px;margin-top:18px}.movie-stage-field{display:grid;gap:8px;font-weight:600}.movie-stage-field textarea{width:100%;min-height:130px;padding:13px;border:1px solid var(--border);border-radius:12px;background:var(--surface);color:var(--text);font:inherit;resize:vertical}.movie-stage-actions{justify-content:space-between}.movie-workflow-complete h2{margin-top:0}.danger-button{border:1px solid rgba(255,90,90,.35);color:#ff9292;background:rgba(255,70,70,.08);border-radius:10px;padding:9px 12px}@media(max-width:520px){.movie-project-toggle{padding:14px 12px;gap:10px}.movie-project-details{padding:0 12px 14px 58px}.movie-project-heading b{font-size:14px}.movie-project-actions button{font-size:12px;padding:8px 10px}.movie-workflow-panel{padding:15px}}";
  document.head.appendChild(workflowStyle);
  const formatGuestRemaining = expiresAt => {
    const ms = Math.max(0, Date.parse(expiresAt) - Date.now());
    const hours = Math.floor(ms / 3600000);
    const minutes = Math.floor((ms % 3600000) / 60000);
    return hours > 0 ? hours + " ч " + minutes + " мин" : minutes + " мин";
  };
  const downloadGuestProject = project => {
    const payload = { format:"PWA Studio guest project", schemaVersion:1, exportedAt:new Date().toISOString(), project };
    const blob = new Blob([JSON.stringify(payload,null,2)],{type:"application/json;charset=utf-8"});
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href=url; link.download=(String(project.name||"guest-project").replace(/[^a-zа-яё0-9_-]+/gi,"-").replace(/^-|-$/g,"")||"guest-project")+".pwa-project.json";
    document.body.append(link); link.click(); link.remove(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  const renderGuestSpace = () => {
    const list=$("#guestProjectList"); if(!list)return;
    const projects=authSession?.user?[]:movieRead();
    const count=$("#guestProjectCount");
    if(count)count.textContent=projects.length+(projects.length===1?" проект":projects.length>1&&projects.length<5?" проекта":" проектов");
    const notice=$("#guestExpiryNotice");
    if(notice){notice.hidden=sessionStorage.getItem("pwa-studio-guest-expired-notice")!=="1";if(!notice.hidden)sessionStorage.removeItem("pwa-studio-guest-expired-notice");}
    const warning=$("#guestExpiryWarning");
    const hasExpiring=projects.some(project=>{const left=Date.parse(project.guestExpiresAt)-Date.now();return left>0&&left<=60*60*1000;});
    if(warning)warning.hidden=!hasExpiring;
    list.replaceChildren();
    if(!projects.length){
      const empty=document.createElement("div");empty.className="movie-empty";
      const icon=document.createElement("span");icon.textContent="✧";
      const title=document.createElement("b");title.textContent="Пока здесь пусто";
      const hint=document.createElement("small");hint.textContent="Создайте фильм в Миникиностудии — он появится в этом пространстве.";
      empty.append(icon,title,hint);list.append(empty);
    }
    projects.forEach((project,index)=>{
      const card=document.createElement("article");card.className="guest-project-card";
      const head=document.createElement("div");head.className="guest-project-card-head";
      const number=document.createElement("span");number.className="movie-project-number";number.textContent=String(index+1).padStart(2,"0");
      const title=document.createElement("b");title.textContent=project.name||"Без названия";
      head.append(number,title);
      const meta=document.createElement("p");meta.textContent=[project.genre||"Жанр не указан",(project.duration||5)+" мин",project.frame||"16:9",movieProgress(project)].join(" · ");
      const expiry=document.createElement("div");expiry.className="guest-project-expiry";expiry.textContent="Осталось: "+formatGuestRemaining(project.guestExpiresAt);
      const remaining=Date.parse(project.guestExpiresAt)-Date.now();
      if(remaining>0&&remaining<=60*60*1000){expiry.textContent+=" · Скоро удаление — скачайте копию";expiry.setAttribute("role","alert");}
      const actions=document.createElement("div");actions.className="guest-project-actions";
      const open=document.createElement("button");open.type="button";open.className="primary-button";open.textContent="Продолжить фильм";open.addEventListener("click",()=>{activeMovieId=project.id;editingMovieId=project.id;navigate("movie");const next=movieStages.findIndex(stage=>!(project.completedSteps||[]).includes(stage.key));if((project.completedSteps||[]).length===4)openMovieOverview(project.id);else openMovieStage(project.id,next<0?0:next);});
      const download=document.createElement("button");download.type="button";download.className="secondary-button";download.textContent="⇩ Скачать проект";download.addEventListener("click",()=>downloadGuestProject(project));
      actions.append(open,download);card.append(head,meta,expiry,actions);list.append(card);
    });
    // A restored project may still have a safety copy in the archive if archive cleanup
    // failed after the active-project write. Hide that duplicate while the active copy exists.
    const activeGuestIds=new Set(projects.map(project=>project.id));
    const archived=authSession?.user?[]:readGuestArchive().filter(project=>!activeGuestIds.has(project.id));
    if(archived.length){
      const archiveHeading=document.createElement("h3");archiveHeading.textContent="Архив гостевых проектов";archiveHeading.style.margin="22px 0 10px";list.append(archiveHeading);
      archived.forEach((project,index)=>{
        const card=document.createElement("article");card.className="guest-project-card";
        const head=document.createElement("div");head.className="guest-project-card-head";
        const number=document.createElement("span");number.className="movie-project-number";number.textContent="А"+String(index+1).padStart(2,"0");
        const title=document.createElement("b");title.textContent=project.name||"Без названия";head.append(number,title);
        const meta=document.createElement("p");meta.textContent=[project.genre||"Жанр не указан",(project.duration||5)+" мин",project.frame||"16:9",movieProgress(project)].join(" · ");
        const expiry=document.createElement("div");expiry.className="guest-project-expiry";expiry.textContent="Срок хранения истёк · проект сохранён в архиве";
        const actions=document.createElement("div");actions.className="guest-project-actions";
        const restore=document.createElement("button");restore.type="button";restore.className="primary-button";restore.textContent="↶ Восстановить на 24 часа";restore.addEventListener("click",()=>{
          const current=movieRead();if(current.some(item=>item.id===project.id)){window.alert("Этот проект уже есть в активном списке.");return;}
          const restored={...project,guestExpiresAt:new Date(Date.now()+24*60*60*1000).toISOString(),updatedAt:new Date().toISOString()};
          // Save the active copy first. If browser storage is full, the archive remains untouched.
          if(!movieWrite([restored,...current]))return;
          // Archive cleanup is secondary: if it fails, keep the active copy and the archive
          // safety copy rather than risking loss of the only remaining copy.
          const nextArchive=readGuestArchive().filter(item=>item.id!==project.id);
          const archiveCleaned=writeGuestArchive(nextArchive);
          renderGuestSpace();renderMovieProjects();
          if(!archiveCleaned){
            const feedback=$("#movieFeedback");
            if(feedback)feedback.textContent="Проект восстановлен на 24 часа. Архивная копия пока сохранена как резервная — повторная очистка не удалась.";
          }
        });
        const download=document.createElement("button");download.type="button";download.className="secondary-button";download.textContent="⇩ Скачать копию";download.addEventListener("click",()=>downloadGuestProject(project));
        actions.append(restore,download);card.append(head,meta,expiry,actions);list.append(card);
      });
    }
  };
  // Import controls are static in index.html so they remain visible even if dynamic rendering changes.
  const guestImportButton=$("#guestImportButton");
  const guestImportInput=$("#guestImportInput");
  if(guestImportButton&&guestImportInput&&!guestImportButton.dataset.bound){
    guestImportButton.dataset.bound="true";
    // The native label in index.html opens the Android file picker directly.
    guestImportInput.addEventListener("change",async()=>{
      const file=guestImportInput.files?.[0];guestImportInput.value="";
      if(!file)return;
      if(authSession?.user){window.alert("Нельзя импортировать гостевой проект в аккаунт.");return;}
      if(file.size>5*1024*1024){window.alert("Файл слишком большой. Максимальный размер JSON-копии — 5 МБ.");return;}
      try{
        const importStatus=$("#guestImportStatus");
        if(importStatus){importStatus.hidden=false;importStatus.textContent="Читаем резервную копию…";}
        const raw=await new Promise((resolve,reject)=>{
          if(typeof file.text==="function"){file.text().then(resolve,reject);return;}
          const reader=new FileReader();
          reader.onload=()=>resolve(String(reader.result||""));
          reader.onerror=()=>reject(new Error("Не удалось прочитать выбранный файл."));
          reader.readAsText(file,"UTF-8");
        });
        const data=JSON.parse(raw);
        const imported=[...(Array.isArray(data?.projects)?data.projects:[]),...(Array.isArray(data?.archivedProjects)?data.archivedProjects:[]),...(data?.project?[data.project]:[])];
        if(!["PWA Studio guest project","PWA Studio guest workspace"].includes(data?.format)||!imported.length)throw new Error("Это не резервная копия PWA Studio.");
        if(![1,2].includes(Number(data.schemaVersion)))throw new Error("Версия формата резервной копии не поддерживается.");
        const valid=imported.filter(item=>item&&typeof item==="object"&&!Array.isArray(item)&&typeof item.name==="string"&&item.name.trim());
        if(!valid.length)throw new Error("В файле нет корректных проектов для импорта.");
        const current=movieRead();
        const now=new Date().toISOString();
        const used=new Set(current.map(item=>item.id));
        const stripExternalReferences=characters=>Array.isArray(characters)?characters.map(character=>{
          if(!character||typeof character!=="object"||Array.isArray(character))return character;
          const {reference_asset_ids,...safeCharacter}=character;
          return safeCharacter;
        }):characters;
        const restored=valid.map(item=>{
          const {cloudConflict,cloudConflictAt,cloudUpdatedAt,owner_id,ownerId,project_id,storage_path,media_links,...portable}=item;
          const copy={...portable};
          copy.id=movieId();
          while(used.has(copy.id))copy.id=movieId();
          used.add(copy.id);
          copy.name=String(copy.name||"Импортированный фильм").slice(0,160);
          copy.idea=String(copy.idea||copy.story||"").slice(0,20000);
          copy.story=String(copy.story||copy.idea||"").slice(0,30000);
          copy.storyboard=String(copy.storyboard||"").slice(0,30000);
          copy.characters=String(copy.characters||"").slice(0,30000);
          copy.voices=String(copy.voices||"").slice(0,30000);
          copy.edit=String(copy.edit||"").slice(0,30000);
          if(Array.isArray(copy.charactersData))copy.charactersData=stripExternalReferences(copy.charactersData);
          copy.completedSteps=Array.isArray(copy.completedSteps)?copy.completedSteps.filter(key=>movieStages.some(stage=>stage.key===key)):[];
          copy.versions=Array.isArray(copy.versions)?copy.versions.slice(0,20).filter(entry=>entry&&typeof entry==="object"&&!Array.isArray(entry)).map(entry=>{
            if(!entry.data||typeof entry.data!=="object"||Array.isArray(entry.data))return entry;
            return {...entry,data:{...entry.data,...(Array.isArray(entry.data.charactersData)?{charactersData:stripExternalReferences(entry.data.charactersData)}:{})}};
          }):[];
          copy.createdAt=now;copy.updatedAt=now;
          copy.guestExpiresAt=new Date(Date.now()+24*60*60*1000).toISOString();
          copy.workflowStep=Math.max(0,Math.min(3,Number(copy.workflowStep)||0));
          return copy;
        });
        if(!movieWrite([...restored,...current]))throw new Error("Не удалось сохранить импорт. Проверьте свободное место в браузере.");
        activeMovieId=restored[0].id;
        renderGuestSpace();renderMovieProjects();
        const message="Импортировано проектов: "+restored.length+". Они будут храниться в этом браузере ещё 24 часа.";
        const status=$("#guestImportStatus");if(status){status.hidden=false;status.textContent="✓ "+message;}
        window.alert(message);
      }catch(error){
        const status=$("#guestImportStatus");if(status){status.hidden=false;status.textContent="Ошибка импорта: "+(error.message||"проверьте JSON-копию.");}
        window.alert("Не удалось импортировать файл: "+(error.message||"проверьте JSON-копию."));
      }
    });
  }
  $("#guestCreateMovie")?.addEventListener("click",()=>navigate("movie"));
  $("#guestExportAll")?.addEventListener("click",()=>{
    const projects=movieRead();
    const activeIds=new Set(projects.map(project=>project.id));
    // A failed archive cleanup may leave a safety copy beside its restored active project.
    // Do not export that same project twice.
    const archivedProjects=readGuestArchive().filter(project=>!activeIds.has(project.id));
    if(!projects.length&&!archivedProjects.length){window.alert("Пока нет гостевых проектов для скачивания.");return;}
    const blob=new Blob([JSON.stringify({format:"PWA Studio guest workspace",schemaVersion:2,exportedAt:new Date().toISOString(),projects,archivedProjects},null,2)],{type:"application/json;charset=utf-8"});
    const url=URL.createObjectURL(blob);const link=document.createElement("a");link.href=url;link.download="pwa-studio-guest-projects.json";document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  renderGuestSpace();
  // Re-check expiry on a timer and whenever the tab becomes active again.
  const refreshGuestExpiry=()=>{
    if(authSession?.user)return;
    const before=localStorage.getItem(movieStorageKey());
    const active=movieRead();
    const after=localStorage.getItem(movieStorageKey());
    if(before!==after||!$("#view-guestspace")?.hidden)renderGuestSpace();
  };
  setInterval(refreshGuestExpiry,60000);
  window.addEventListener("focus",refreshGuestExpiry);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)refreshGuestExpiry();});
  window.addEventListener("pageshow",refreshGuestExpiry);

  renderMovieProjects();

  // Store only the backend URL in this browser; provider secrets stay server-side.
  const apiUrlInput = $("#backendUrl");
  const apiStatus = $("#backendStatus");
  if (apiUrlInput) apiUrlInput.value = getApiBase();
  const checkBackend = async () => {
    apiStatus.textContent = "Проверяем соединение…";
    try {
      const data = await apiRequest("/api/health");
      apiStatus.textContent = "API доступен · " + data.service + " · " + data.ai_provider + " · ключ настроен: " + (data.ai_configured ? "да" : "нет") + ".";
    } catch (error) {
      apiStatus.textContent = error.message;
    }
  };
  $("#saveBackend").addEventListener("click", () => {
    const value = apiUrlInput.value.trim().replace(/\/+$/, "");
    if (value && !/^https:\/\//i.test(value) && !/^http:\/\/localhost(?::\d+)?$/i.test(value) && !/^http:\/\/127\.0\.0\.1(?::\d+)?$/i.test(value)) {
      apiStatus.textContent = "Укажите полный адрес API с https:// (для локальной разработки допустим localhost).";
      return;
    }
    localStorage.setItem(API_URL_KEY, value);
    apiStatus.textContent = value ? "Адрес сохранён. Проверяем соединение…" : "Адрес API очищен.";
    if (value) checkBackend();
  });
  $("#testBackend").addEventListener("click", checkBackend);

  if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("./sw.js").catch(error => console.warn("PWA service worker:", error));
    });
  }
})();