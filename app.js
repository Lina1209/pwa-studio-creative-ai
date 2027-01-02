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
  // Message profile cache is viewer-scoped and invalidated on account changes.
  const messageProfileCache = new Map();
  const messageProfilePending = new Map();
  // Shared invalidation state: auth changes must invalidate in-flight Pixel previews.
  let pixelPreviewGeneration = 0;
  let currentPixelPlan = null;
  let activeAssistantConversationId = null;
  let activeAssistantId = "kati";
  let assistantSpaceVersion = 0;
  let assistantSpacesReady = false;
  let assistantAvailableSpaces = ["kati"];
  let assistantSpacesStatusLoaded = false;
  let assistantSpacesStatusError = "";
  let assistantHistoryBusyVersion = null;
  let assistantUserId = null;
  let activeWorkspaceId = "home";
  let activeMessageThreadId = null;
  let activeMessagePartnerId = null;
  let conversationsCache = [];
  let ownerFinanceMfaState = { factorId: null, challengeId: null, enrolling: false };
  let ownerFinanceMfaExpiresAt = 0;
  let ownerFinanceMfaExpiryTimer = null;
  let ownerFinanceMfaGeneration = 0;
  const lockOwnerFinanceMfaUi = (message = "Срок подтверждения MFA истёк. Подтвердите второй фактор снова.") => {
    ownerFinanceMfaGeneration += 1;
    ownerFinanceMfaExpiresAt = 0;
    if (ownerFinanceMfaExpiryTimer) clearTimeout(ownerFinanceMfaExpiryTimer);
    ownerFinanceMfaExpiryTimer = null;
    financeAuditorMemoryManager?.setUnlocked?.(false);
    const summary = $("#ownerFinanceSummary"); if (summary) summary.hidden = true;
    const financeChatSubmit = $("#ownerFinanceChatForm button[type=submit]"); if (financeChatSubmit) financeChatSubmit.disabled = false;
    const financeChatMessages = $("#ownerFinanceChatMessages"); if (financeChatMessages) financeChatMessages.replaceChildren();
    const financeChatInput = $("#ownerFinanceChatInput"); if (financeChatInput) financeChatInput.value = "";
    const financeChatStatus = $("#ownerFinanceChatStatus"); if (financeChatStatus) financeChatStatus.textContent = "Финансовый кабинет закрыт до повторного подтверждения MFA.";
    ["#adminReportsList", "#adminSuspensionsList", "#klingBalancePackages"].forEach(selector => {
      const node = $(selector); if (node) node.replaceChildren();
    });
    ["#adminReportCount", "#adminSuspensionCount"].forEach(selector => {
      const node = $(selector); if (node) node.textContent = "—";
    });
    const klingFeedback = $("#klingBalanceFeedback");
    if (klingFeedback) klingFeedback.textContent = "Данные скрыты до повторного подтверждения MFA.";
    const adminFeedbackNode = $("#adminFeedback");
    if (adminFeedbackNode) adminFeedbackNode.textContent = "Данные владельца скрыты. Подтвердите MFA повторно.";
    const openButton = $("#ownerFinanceOpen"); if (openButton) openButton.disabled = false;
    const submitButton = $("#ownerFinanceMfaForm button[type=submit]"); if (submitButton) submitButton.disabled = false;
    const otp = $("#ownerFinanceOtp"); if (otp) otp.value = "";
    const qrWrap = $("#ownerFinanceQrWrap"); if (qrWrap) qrWrap.hidden = true;
    const qr = $("#ownerFinanceQr"); if (qr) qr.removeAttribute("src");
    const secret = $("#ownerFinanceSecret"); if (secret) secret.textContent = "";
    if (message) ownerFinanceFeedback(message);
  };
  const armOwnerFinanceMfaExpiry = () => {
    ownerFinanceMfaGeneration += 1;
    ownerFinanceMfaExpiresAt = Date.now() + 10 * 60 * 1000;
    if (ownerFinanceMfaExpiryTimer) clearTimeout(ownerFinanceMfaExpiryTimer);
    ownerFinanceMfaExpiryTimer = setTimeout(() => lockOwnerFinanceMfaUi(), 10 * 60 * 1000);
  };
  const ownerFinanceMfaIsFresh = () => {
    if (!ownerFinanceMfaExpiresAt || Date.now() >= ownerFinanceMfaExpiresAt) {
      lockOwnerFinanceMfaUi();
      return false;
    }
    return true;
  };
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && ownerFinanceMfaExpiresAt && Date.now() >= ownerFinanceMfaExpiresAt) lockOwnerFinanceMfaUi();
  });
  let katiMemoryEnabled = false;
  let katiMemoryAvailable = false;
  let katiMemoryRequestVersion = 0;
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
    window.PWAStudioCurrentUserId = nextUserId;
    window.dispatchEvent(new CustomEvent("pwa-studio:account-change", { detail: { userId: nextUserId } }));
    if (nextUserId !== assistantUserId) {
      window.PWAMovieGeneratorHandoff?.clear?.();
      const adminPanel = $("#adminPanel"); if (adminPanel) adminPanel.hidden = true;
      const financeSummary = $("#ownerFinanceSummary"); if (financeSummary) financeSummary.hidden = true;
      const financeChatMessages = $("#ownerFinanceChatMessages"); if (financeChatMessages) financeChatMessages.replaceChildren();
      const financeChatInput = $("#ownerFinanceChatInput"); if (financeChatInput) financeChatInput.value = "";
      const financeChatStatus = $("#ownerFinanceChatStatus"); if (financeChatStatus) financeChatStatus.textContent = "Финансовые данные не запрашивались.";
      const financeMfa = $("#ownerFinanceMfa"); if (financeMfa) financeMfa.hidden = true;
      const financeQr = $("#ownerFinanceQr"); if (financeQr) financeQr.removeAttribute("src");
      const financeSecret = $("#ownerFinanceSecret"); if (financeSecret) financeSecret.textContent = "";
      const financeOtp = $("#ownerFinanceOtp"); if (financeOtp) financeOtp.value = "";
      const financeFeedback = $("#ownerFinanceFeedback"); if (financeFeedback) financeFeedback.textContent = "Финансовые данные не запрашивались.";
      katiMemoryEnabled = false;
      katiMemoryAvailable = false;
      pixelMemoryManager?.reset?.();
      financeAuditorMemoryManager?.setUnlocked?.(false);
      const memoryConsent = $("#katiMemoryConsent"); if (memoryConsent) { memoryConsent.checked = false; memoryConsent.disabled = true; }
      const memoryForm = $("#katiMemoryForm"); if (memoryForm) memoryForm.hidden = true;
      const memoryNotes = $("#katiMemoryNotes"); if (memoryNotes) memoryNotes.replaceChildren();
      const memoryStatus = $("#katiMemoryStatus"); if (memoryStatus) memoryStatus.textContent = "Войдите в аккаунт, чтобы управлять личной памятью Кати.";
      const memoryDeleteAll = $("#katiMemoryDeleteAll"); if (memoryDeleteAll) memoryDeleteAll.disabled = true;
      ownerFinanceMfaState = { factorId: null, challengeId: null, enrolling: false };
      ownerFinanceMfaGeneration += 1;
      ownerFinanceMfaExpiresAt = 0;
      if (ownerFinanceMfaExpiryTimer) clearTimeout(ownerFinanceMfaExpiryTimer);
      ownerFinanceMfaExpiryTimer = null;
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
      const blockedUsersList = $("#blockedUsersList"); if (blockedUsersList) blockedUsersList.replaceChildren();
      const directMessageForm = $("#directMessageForm"); if (directMessageForm) directMessageForm.hidden = true;
      const conversationTitle = $("#conversationTitle"); if (conversationTitle) conversationTitle.textContent = "Выберите диалог";
      activeMessageThreadId = null;
      activeMessagePartnerId = null;
      assistantUserId = nextUserId;
      authContextVersion += 1;
      messageProfileCache.clear();
      messageProfilePending.clear();
      assistantHistoryBusyVersion = null;
      activeAssistantConversationId = null;
      assistantSpacesReady = false;
      assistantAvailableSpaces = ["kati"];
      assistantSpacesStatusLoaded = false;
      assistantSpacesStatusError = "";
      activeAssistantId = "kati";
      assistantSpaceVersion += 1;
      const history = $("#assistantHistoryList");
      const messages = $("#assistantMessages");
      const status = $("#assistantHistoryStatus");
      if (history) history.replaceChildren();
      if (messages) messages.replaceChildren();
      if (status) status.textContent = nextUserId ? "Загружаем историю нового аккаунта…" : "Войдите в аккаунт, чтобы сохранять историю диалогов.";
      // Invalidate pending responses and discard plans whenever the signed-in identity changes.
      pixelPreviewGeneration += 1;
      currentPixelPlan = null;
      const pixelPlanHandoffButton = $("#pixelPlanHandoffButton"); if (pixelPlanHandoffButton) pixelPlanHandoffButton.disabled = true;
      const pixelPreviewPanel = $("#pixelPreviewPanel"); if (pixelPreviewPanel) pixelPreviewPanel.hidden = true;
      const pixelPreviewSteps = $("#pixelPreviewSteps"); if (pixelPreviewSteps) pixelPreviewSteps.replaceChildren();
      const pixelPreviewButton = $("#pixelPreviewButton"); if (pixelPreviewButton) pixelPreviewButton.disabled = false;
      const pixelPreviewStatus = $("#pixelPreviewStatus"); if (pixelPreviewStatus) pixelPreviewStatus.textContent = "Сначала сформулируйте задачу — Pixel подготовит безопасный план.";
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
    window.dispatchEvent(new CustomEvent("pwa-auth-ready", { detail: { authenticated: Boolean(user), userId: user?.id || null } }));
  };
  if (!supabaseClient) {
    authGate.hidden = false;
    setAuthMessage("Не найдена конфигурация Supabase. Проверьте файл supabase-config.js.", true);
  } else {
    supabaseClient.auth.getSession().then(({data,error}) => {
      if (error) setAuthMessage(error.message, true);
      refreshAuthUI(data?.session || null);
      setTimeout(() => { if (typeof renderMovieProjects === "function") renderMovieProjects(); if (typeof loadMovieProjectsFromCloud === "function") loadMovieProjectsFromCloud(); if (typeof loadAccountRole === "function") loadAccountRole(); if (typeof loadNotifications === "function") loadNotifications(); if (typeof loadConversations === "function") loadConversations(); if (typeof loadCommunityProfile === "function") loadCommunityProfile(); if (typeof renderAssistantHistory === "function") renderAssistantHistory(); if (data?.session?.user && typeof loadKatiMemory === "function") loadKatiMemory(); }, 0);
    });
    supabaseClient.auth.onAuthStateChange((_event, session) => { refreshAuthUI(session); setTimeout(() => { loadAccountRole(); if (typeof loadNotifications === "function") loadNotifications(); if (typeof loadConversations === "function") loadConversations(); if (typeof loadCommunityProfile === "function") loadCommunityProfile(); if (typeof renderMovieProjects === "function") renderMovieProjects(); if (typeof loadMovieProjectsFromCloud === "function") loadMovieProjectsFromCloud(); if (typeof renderAssistantHistory === "function") renderAssistantHistory(); if (session?.user && typeof loadKatiMemory === "function") loadKatiMemory(); }, 0); });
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
      if (data.role === "admin") adminFeedback("Панель владельца защищена свежей MFA-проверкой. Нажмите «Подтвердить и открыть» для доступа к данным.");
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
    if (!response.ok) throw new Error(data.detail || "Ошибка API (" + response.status + ").");
    return data;
  };

  // Narrow public bridge for separate feature modules; credentials remain in this closure.
  window.PWAStudioApi = { request: apiRequest, isAuthenticated: () => Boolean(authSession?.access_token), getUserId: () => authSession?.user?.id || null };

  // Shared bridge for Audio → Story. Uses the existing authenticated AI endpoint and movie storage.
  window.PWAStudioAudioBridge = {
    async generate({ transcript, outputType, language, sourceKind, fileName }) {
      if (!authSession?.access_token) {
        throw new Error("Войдите в аккаунт, чтобы создавать материал с Studio AI. Гостевой режим сохраняет только локальные черновики.");
      }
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
  const messageProfileCacheKey = userId => String(authSession?.user?.id || "") + ":" + String(userId || "");
  const messageDisplayName = userId => {
    const profile = messageProfileCache.get(messageProfileCacheKey(userId));
    return profile?.display_name || profile?.username || ("Пользователь · " + String(userId || "").slice(0, 8) + "…");
  };
  const loadMessageProfile = async userId => {
    const viewerId = authSession?.user?.id;
    const requestVersion = authContextVersion;
    if (!viewerId || !userId) return null;
    const cacheKey = viewerId + ":" + userId;
    if (messageProfileCache.has(cacheKey)) return messageProfileCache.get(cacheKey);
    if (messageProfilePending.has(cacheKey)) return messageProfilePending.get(cacheKey);
    const requestIsCurrent = () => authSession?.user?.id === viewerId && authContextVersion === requestVersion;
    let pending;
    pending = apiRequest("/api/community/profiles/" + encodeURIComponent(userId))
      .then(profile => {
        if (requestIsCurrent()) messageProfileCache.set(cacheKey, profile || {});
        return requestIsCurrent() ? profile : null;
      })
      .catch(() => {
        if (requestIsCurrent()) messageProfileCache.set(cacheKey, {});
        return null;
      })
      .finally(() => {
        if (messageProfilePending.get(cacheKey) === pending) messageProfilePending.delete(cacheKey);
      });
    messageProfilePending.set(cacheKey, pending);
    return pending;
  };
  const messagePartnerId = thread => thread.user_a_id === authSession?.user?.id ? thread.user_b_id : thread.user_a_id;
  const renderConversations = threads => {
    const renderUserId = authSession?.user?.id;
    const renderVersion = authContextVersion;
    const renderIsCurrent = () => authSession?.user?.id === renderUserId && authContextVersion === renderVersion;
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
      loadMessageProfile(partnerId).then(()=>{if(!renderIsCurrent())return;const title=button.querySelector("b");if(title)title.textContent=messageDisplayName(partnerId);if(thread.id===activeMessageThreadId)$( "#conversationTitle" ).textContent="Диалог с "+messageDisplayName(partnerId);});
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
      const isBlockedUsersRequestCurrent=()=>version===authContextVersion&&authSession?.user?.id===userId;
      const unblockOne=async(row,item,button)=>{
        button.disabled=true;
        try{
          await apiRequest("/api/blocks",{method:"DELETE",body:JSON.stringify({user_id:row.blocked_id})});
          if(!isBlockedUsersRequestCurrent())return false;
          item.remove();selectedIds.delete(row.blocked_id);
          if(activeMessagePartnerId===row.blocked_id){
            const blockButton=$("#blockConversationUser");
            if(blockButton){blockButton.textContent="Заблокировать";blockButton.disabled=false;}
            $("#directMessageForm").hidden=false;
          }
          return true;
        }catch(error){if(isBlockedUsersRequestCurrent())button.disabled=false;throw error;}
      };
      const items=new Map();
      rows.forEach(row=>{
        const item=adminNode("div","blocked-user-item");
        const choice=document.createElement("input");choice.type="checkbox";choice.setAttribute("aria-label","Выбрать пользователя "+String(row.blocked_id||"").slice(0,8));
        const label=adminNode("span","",messageDisplayName(row.blocked_id));
        loadMessageProfile(row.blocked_id).then(()=>{if(isBlockedUsersRequestCurrent()&&item.isConnected)label.textContent=messageDisplayName(row.blocked_id);});
        const button=adminNode("button","secondary-button","Разблокировать");button.type="button";
        choice.addEventListener("change",()=>{if(choice.checked)selectedIds.add(row.blocked_id);else selectedIds.delete(row.blocked_id);updateSelection();});
        button.addEventListener("click",async()=>{
          if(!window.confirm("Разблокировать этого пользователя? Возможность переписки будет восстановлена."))return;
          try{
            await unblockOne(row,item,button);
            if(!isBlockedUsersRequestCurrent())return;
            if(!list.querySelector(".blocked-user-item")){list.replaceChildren(adminNode("div","admin-empty","Вы никого не заблокировали."));}
            else updateSelection();
            messagesFeedback("Пользователь разблокирован. Теперь вы снова можете обмениваться сообщениями.");
          }catch(error){if(isBlockedUsersRequestCurrent())messagesFeedback("Не удалось разблокировать пользователя: "+error.message);}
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
          if(!isBlockedUsersRequestCurrent())return;
          const entry=items.get(row.blocked_id);if(!entry)continue;
          try{if(await unblockOne(row,entry.item,entry.button))success++;}
          catch(error){failures.push(String(row.blocked_id).slice(0,8)+": "+error.message);}
        }
        if(!isBlockedUsersRequestCurrent())return;
        if(!list.querySelector(".blocked-user-item"))list.replaceChildren(adminNode("div","admin-empty","Вы никого не заблокировали."));
        else{selectAll.disabled=false;updateSelection();}
        if(!isBlockedUsersRequestCurrent())return;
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
  const loadKlingAccountBalance = async () => {
    const button = $("#klingBalanceRefresh"), list = $("#klingBalancePackages"), feedback = $("#klingBalanceFeedback");
    if (!authSession?.user || !button || !list) return;
    button.disabled = true;
    if (feedback) feedback.textContent = "Запрашиваем данные пакетов Kling…";
    list.replaceChildren(adminNode("div","admin-empty","Загрузка баланса Kling…"));
    try {
      const data = await apiRequest("/api/admin/kling/account-balance");
      if (!authSession?.user) return;
      list.replaceChildren();
      const packages = Array.isArray(data.packages) ? data.packages : [];
      if (!packages.length) {
        list.append(adminNode("div","admin-empty","Пакеты ресурсов не найдены за доступный период."));
      } else {
        packages.forEach(item => {
          const card = adminNode("article","admin-item");
          const head = adminNode("div","admin-item-head");
          head.append(adminNode("b","","Kling · " + (item.name || "Пакет без названия")),adminNode("span","admin-status",item.status || "Статус неизвестен"));
          card.append(head);
          const remaining = item.remaining_quantity == null ? "—" : new Intl.NumberFormat("ru-RU",{maximumFractionDigits:2}).format(item.remaining_quantity);
          const total = item.total_quantity == null ? "—" : new Intl.NumberFormat("ru-RU",{maximumFractionDigits:2}).format(item.total_quantity);
          card.append(adminNode("p","admin-item-meta","Остаток: " + remaining + " из " + total + " единиц"));
          if (item.tier || item.type) card.append(adminNode("p","admin-item-meta","Уровень: " + (item.tier || "—") + " · Тип: " + (item.type || "—")));
          if (item.models) card.append(adminNode("p","admin-item-meta","Модели: " + item.models));
          card.append(adminNode("p","admin-item-meta","Куплен: " + formatAdminDate(item.purchase_time) + " · Действует до: " + formatAdminDate(item.expires_at)));
          list.append(card);
        });
      }
      if (feedback) feedback.textContent = "Обновлено: " + formatAdminDate(data.fetched_at) + ". Остатки Kling могут обновляться с задержкой до 12 часов.";
    } catch (error) {
      list.replaceChildren(adminNode("div","admin-empty","Баланс Kling временно недоступен."));
      if (feedback) feedback.textContent = "Не удалось получить баланс: " + error.message;
    } finally {
      button.disabled = false;
    }
  };


  const katiMemoryStatus = message => { const el = $("#katiMemoryStatus"); if (el) el.textContent = message; };
  const captureMemoryAuthContext = () => {
    const userId = authSession?.user?.id || null;
    const version = authContextVersion;
    return { userId, version, isCurrent: () => version === authContextVersion && userId === (authSession?.user?.id || null) };
  };
  const renderKatiMemoryNotes = notes => {
    const list = $("#katiMemoryNotes"), deleteAll = $("#katiMemoryDeleteAll");
    if (!list) return;
    list.replaceChildren();
    const rows = Array.isArray(notes) ? notes : [];
    if (!rows.length) list.append(adminNode("div", "admin-empty", "Сохранённых заметок пока нет."));
    const labels = { project: "Проект", workflow: "Рабочий процесс", preference: "Предпочтение", other: "Другое" };
    rows.forEach(note => {
      const card = adminNode("article", "assistant-memory-note");
      const body = document.createElement("div");
      body.append(adminNode("small", "", labels[note.category] || "Заметка"));
      body.append(adminNode("p", "", note.content || ""));
      const remove = adminNode("button", "secondary-button", "Удалить");
      remove.type = "button";
      remove.addEventListener("click", async () => {
        if (!confirm("Удалить эту заметку из памяти Кати?")) return;
        const context = captureMemoryAuthContext();
        if (!context.userId || !katiMemoryAvailable) return;
        remove.disabled = true;
        try {
          await apiRequest("/api/assistant-memory/kati/notes/" + encodeURIComponent(note.id), { method: "DELETE" });
          if (!context.isCurrent()) return;
          await loadKatiMemory();
        } catch (error) {
          if (!context.isCurrent()) return;
          katiMemoryStatus("Не удалось удалить заметку: " + error.message);
          remove.disabled = false;
        }
      });
      card.append(body, remove);
      list.append(card);
    });
    if (deleteAll) deleteAll.disabled = !katiMemoryAvailable || rows.length === 0;
  };

  const setKatiMemoryControls = enabled => {
    katiMemoryEnabled = enabled === true;
    const form = $("#katiMemoryForm"), content = $("#katiMemoryContent");
    const category = $("#katiMemoryCategory"), consent = $("#katiMemoryConsent");
    if (form) form.hidden = !katiMemoryEnabled;
    if (content) content.disabled = !katiMemoryEnabled;
    if (category) category.disabled = !katiMemoryEnabled;
    if (consent) consent.checked = katiMemoryEnabled;
  };

  const loadKatiMemory = async () => {
    const requestVersion = ++katiMemoryRequestVersion;
    const requestUserId = authSession?.user?.id || null;
    const requestAuthVersion = authContextVersion;
    const isCurrent = () => requestVersion === katiMemoryRequestVersion &&
      requestAuthVersion === authContextVersion && requestUserId === (authSession?.user?.id || null);
    const refresh = $("#katiMemoryRefresh"), consent = $("#katiMemoryConsent");
    if (!authSession?.user) {
      katiMemoryStatus("Войдите в аккаунт, чтобы управлять личной памятью Кати.");
      if (consent) consent.disabled = true;
      setKatiMemoryControls(false);
      return;
    }
    if (refresh) refresh.disabled = true;
    katiMemoryStatus("Проверяем доступность отдельного пространства памяти Кати…");
    try {
      const bundle = await apiRequest("/api/assistant-memory/kati");
      if (!isCurrent()) return;
      katiMemoryAvailable = true;
      if (consent) consent.disabled = false;
      setKatiMemoryControls(bundle.enabled === true);
      renderKatiMemoryNotes(bundle.notes || []);
      katiMemoryStatus(bundle.enabled
        ? "Память включена по вашему согласию. Заметки доступны только Кати и только вашему аккаунту."
        : "Память выключена. Существующие заметки не используются в диалогах, пока вы не дадите согласие.");
    } catch (error) {
      if (!isCurrent()) return;
      katiMemoryAvailable = false;
      setKatiMemoryControls(false);
      if (consent) consent.disabled = true;
      const list = $("#katiMemoryNotes"); if (list) list.replaceChildren(adminNode("div", "admin-empty", "Память пока недоступна."));
      const deleteAll = $("#katiMemoryDeleteAll"); if (deleteAll) deleteAll.disabled = true;
      katiMemoryStatus("Память пока выключена на сервере до отдельного безопасного запуска. " + error.message);
    } finally {
      if (isCurrent() && refresh) refresh.disabled = false;
    }
  };

  $("#katiMemoryRefresh")?.addEventListener("click", loadKatiMemory);
  $("#katiMemoryConsent")?.addEventListener("change", async event => {
    const consent = event.currentTarget, desired = consent.checked;
    const context = captureMemoryAuthContext();
    if (!context.userId) { consent.checked = false; return; }
    consent.disabled = true;
    katiMemoryStatus(desired ? "Сохраняем ваше согласие…" : "Отключаем использование памяти…");
    try {
      await apiRequest("/api/assistant-memory/kati/consent", {
        method: "PUT", body: JSON.stringify({ enabled: desired })
      });
      if (!context.isCurrent()) return;
      await loadKatiMemory();
    } catch (error) {
      if (!context.isCurrent()) return;
      consent.checked = !desired;
      consent.disabled = false;
      katiMemoryStatus("Не удалось изменить согласие: " + error.message);
    }
  });
  $("#katiMemoryForm")?.addEventListener("submit", async event => {
    event.preventDefault();
    if (!katiMemoryEnabled) return;
    const context = captureMemoryAuthContext();
    if (!context.userId) return;
    const content = ($("#katiMemoryContent")?.value || "").trim();
    if (!content || content.length > 300) {
      katiMemoryStatus("Заметка должна содержать от 1 до 300 символов.");
      return;
    }
    const submit = $("#katiMemoryForm button[type=submit]");
    if (submit) submit.disabled = true;
    try {
      await apiRequest("/api/assistant-memory/kati/notes", {
        method: "POST",
        body: JSON.stringify({ category: $("#katiMemoryCategory").value, content })
      });
      if (!context.isCurrent()) return;
      $("#katiMemoryContent").value = "";
      await loadKatiMemory();
    } catch (error) {
      if (!context.isCurrent()) return;
      katiMemoryStatus("Не удалось сохранить заметку: " + error.message);
    } finally {
      if (context.isCurrent() && submit) submit.disabled = !katiMemoryEnabled;
    }
  });
  $("#katiMemoryDeleteAll")?.addEventListener("click", async () => {
    if (!katiMemoryEnabled || !confirm("Удалить все заметки из памяти Кати?")) return;
    const context = captureMemoryAuthContext();
    if (!context.userId) return;
    const button = $("#katiMemoryDeleteAll"); if (button) button.disabled = true;
    try {
      const result = await apiRequest("/api/assistant-memory/kati/notes", { method: "DELETE" });
      if (!context.isCurrent()) return;
      katiMemoryStatus("Удалено заметок: " + (result.deleted ?? 0) + ".");
      await loadKatiMemory();
    } catch (error) {
      if (!context.isCurrent()) return;
      katiMemoryStatus("Не удалось удалить заметки: " + error.message);
      if (button) button.disabled = false;
    }
  });

  const createAssistantMemoryManager = ({ assistantId, prefix, title, requiresOwnerMfa = false }) => {
    let available = false;
    let enabled = false;
    let unlocked = !requiresOwnerMfa;
    let requestVersion = 0;
    const el = suffix => $("#" + prefix + suffix);
    const status = message => { const node = el("Status"); if (node) node.textContent = message; };
    const setUnlocked = value => {
      unlocked = value === true;
      const panel = el("Panel");
      if (panel) panel.hidden = !unlocked;
      if (!unlocked) reset();
    };
    const reset = () => {
      requestVersion += 1;
      available = false;
      enabled = false;
      const consent = el("Consent"); if (consent) { consent.checked = false; consent.disabled = true; }
      const form = el("Form"); if (form) form.hidden = true;
      const content = el("Content"); if (content) { content.value = ""; content.disabled = true; }
      const category = el("Category"); if (category) category.disabled = true;
      const notes = el("Notes"); if (notes) notes.replaceChildren();
      const removeAll = el("DeleteAll"); if (removeAll) removeAll.disabled = true;
      status(requiresOwnerMfa ? "Память откроется после успешной проверки MFA." : "Память не запрашивалась.");
    };
    const render = rows => {
      const list = el("Notes"), removeAll = el("DeleteAll");
      if (!list) return;
      list.replaceChildren();
      const notes = Array.isArray(rows) ? rows : [];
      if (!notes.length) list.append(adminNode("div", "admin-empty", "Сохранённых заметок пока нет."));
      const labels = { project: "Проект", workflow: "Рабочий процесс", preference: "Предпочтение", other: "Другое" };
      notes.forEach(note => {
        const card = adminNode("article", "assistant-memory-note");
        const body = document.createElement("div");
        body.append(adminNode("small", "", labels[note.category] || "Заметка"));
        body.append(adminNode("p", "", note.content || ""));
        const remove = adminNode("button", "secondary-button", "Удалить");
        remove.type = "button";
        remove.addEventListener("click", async () => {
          if (!confirm("Удалить эту заметку из пространства «" + title + "»?")) return;
          const context = captureMemoryAuthContext();
          if (!context.userId || !available || (requiresOwnerMfa && !unlocked)) return;
          remove.disabled = true;
          try {
            await apiRequest("/api/assistant-memory/" + assistantId + "/notes/" + encodeURIComponent(note.id), { method: "DELETE" });
            if (!context.isCurrent() || (requiresOwnerMfa && !unlocked)) return;
            await load();
          } catch (error) {
            if (!context.isCurrent() || (requiresOwnerMfa && !unlocked)) return;
            status("Не удалось удалить заметку: " + error.message);
            remove.disabled = false;
          }
        });
        card.append(body, remove);
        list.append(card);
      });
      if (removeAll) removeAll.disabled = !available || notes.length === 0;
    };
    const setControls = value => {
      enabled = value === true;
      const form = el("Form"), content = el("Content"), category = el("Category"), consent = el("Consent");
      if (form) form.hidden = !enabled;
      if (content) content.disabled = !enabled;
      if (category) category.disabled = !enabled;
      if (consent) consent.checked = enabled;
    };
    const load = async () => {
      const currentRequest = ++requestVersion;
      const requestUserId = authSession?.user?.id || null;
      const requestAuthVersion = authContextVersion;
      const isCurrent = () => currentRequest === requestVersion &&
        requestAuthVersion === authContextVersion && requestUserId === (authSession?.user?.id || null);
      if (!authSession?.user) {
        status("Войдите в аккаунт, чтобы управлять этим пространством памяти.");
        return;
      }
      if (requiresOwnerMfa && !unlocked) {
        status("Сначала подтвердите MFA в кабинете владельца.");
        return;
      }
      const refresh = el("Refresh"), consent = el("Consent");
      if (refresh) refresh.disabled = true;
      status("Проверяем изолированное пространство памяти «" + title + "»…");
      try {
        const bundle = await apiRequest("/api/assistant-memory/" + assistantId);
        if (!isCurrent() || (requiresOwnerMfa && !unlocked)) return;
        available = true;
        if (consent) consent.disabled = false;
        setControls(bundle.enabled === true);
        render(bundle.notes || []);
        status(bundle.enabled
          ? "Память включена по вашему согласию. Заметки доступны только этому помощнику и вашему аккаунту."
          : "Память выключена. Заметки не используются, пока вы не дадите согласие.");
      } catch (error) {
        if (!isCurrent()) return;
        available = false;
        setControls(false);
        if (consent) consent.disabled = true;
        const list = el("Notes"); if (list) list.replaceChildren(adminNode("div", "admin-empty", "Память пока недоступна."));
        const removeAll = el("DeleteAll"); if (removeAll) removeAll.disabled = true;
        status("Пространство памяти пока недоступно: " + error.message);
      } finally {
        if (isCurrent() && refresh) refresh.disabled = false;
      }
    };
    el("Refresh")?.addEventListener("click", load);
    el("Consent")?.addEventListener("change", async event => {
      const consent = event.currentTarget, desired = consent.checked;
      const context = captureMemoryAuthContext();
      if (!context.userId || (requiresOwnerMfa && !unlocked)) { consent.checked = false; return; }
      consent.disabled = true;
      status(desired ? "Сохраняем согласие…" : "Отключаем использование памяти…");
      try {
        await apiRequest("/api/assistant-memory/" + assistantId + "/consent", {
          method: "PUT", body: JSON.stringify({ enabled: desired })
        });
        if (!context.isCurrent() || (requiresOwnerMfa && !unlocked)) return;
        await load();
      } catch (error) {
        if (!context.isCurrent() || (requiresOwnerMfa && !unlocked)) return;
        consent.checked = !desired;
        consent.disabled = false;
        status("Не удалось изменить согласие: " + error.message);
      }
    });
    el("Form")?.addEventListener("submit", async event => {
      event.preventDefault();
      if (!enabled || (requiresOwnerMfa && !unlocked)) return;
      const context = captureMemoryAuthContext();
      if (!context.userId) return;
      const content = (el("Content")?.value || "").trim();
      if (!content || content.length > 300) {
        status("Заметка должна содержать от 1 до 300 символов.");
        return;
      }
      const submit = el("Form button[type=submit]");
      if (submit) submit.disabled = true;
      try {
        await apiRequest("/api/assistant-memory/" + assistantId + "/notes", {
          method: "POST", body: JSON.stringify({ category: el("Category").value, content })
        });
        if (!context.isCurrent() || (requiresOwnerMfa && !unlocked)) return;
        el("Content").value = "";
        await load();
      } catch (error) {
        if (!context.isCurrent() || (requiresOwnerMfa && !unlocked)) return;
        status("Не удалось сохранить заметку: " + error.message);
      } finally {
        if (context.isCurrent() && !(requiresOwnerMfa && !unlocked) && submit) submit.disabled = !enabled;
      }
    });
    el("DeleteAll")?.addEventListener("click", async () => {
      if (!available || (requiresOwnerMfa && !unlocked) || !confirm("Удалить все заметки из пространства «" + title + "»?")) return;
      const context = captureMemoryAuthContext();
      if (!context.userId) return;
      const button = el("DeleteAll"); if (button) button.disabled = true;
      try {
        const result = await apiRequest("/api/assistant-memory/" + assistantId + "/notes", { method: "DELETE" });
        if (!context.isCurrent() || (requiresOwnerMfa && !unlocked)) return;
        status("Удалено заметок: " + (result.deleted ?? 0) + ".");
        await load();
      } catch (error) {
        if (!context.isCurrent() || (requiresOwnerMfa && !unlocked)) return;
        status("Не удалось удалить заметки: " + error.message);
        if (button) button.disabled = false;
      }
    });
    if (requiresOwnerMfa) setUnlocked(false);
    return { load, reset, setUnlocked };
  };

  const pixelMemoryManager = createAssistantMemoryManager({
    assistantId: "pixel", prefix: "pixelMemory", title: "Пиксель"
  });
  const financeAuditorMemoryManager = createAssistantMemoryManager({
    assistantId: "finance_auditor", prefix: "financeAuditorMemory",
    title: "Финансовый аудитор", requiresOwnerMfa: true
  });

  const ownerFinanceFeedback = message => { const el = $("#ownerFinanceFeedback"); if (el) el.textContent = message; };
  const financeUsd = value => value == null ? "—" : new Intl.NumberFormat("ru-RU", { style: "currency", currency: "USD", maximumFractionDigits: 4 }).format(Number(value) || 0);
  const financeCount = value => value == null ? "—" : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 }).format(Number(value) || 0);

  const renderOwnerFinanceSummary = data => {
    const root = $("#ownerFinanceSummary"), totals = $("#ownerFinanceTotals");
    const providers = $("#ownerFinanceProviders"), recommendations = $("#ownerFinanceRecommendations");
    const substatus = $("#ownerFinanceSubstatus");
    if (!root || !totals || !providers || !recommendations || !substatus) return;
    root.hidden = false;
    totals.replaceChildren();
    providers.replaceChildren();
    recommendations.replaceChildren();
    substatus.replaceChildren();
    const total = data.totals || {};
    const cards = [
      ["Расходы сегодня", financeUsd(total.actual_spend_today_usd)],
      ["Расходы за месяц", financeUsd(total.actual_spend_month_usd)],
      ["Открытые резервы", financeUsd(total.open_provider_reservations_usd)],
      ["Кредитные обязательства", financeCount(total.credit_liability_credits) + " кредитов"],
      ["Доступные кредиты", financeCount(total.available_credits)],
      ["Токены за 7 дней", financeCount(total.ai_tokens_7d)]
    ];
    cards.forEach(([label, value]) => {
      const card = adminNode("article", "owner-finance-stat");
      card.append(adminNode("small", "", label), adminNode("b", "", value));
      totals.append(card);
    });
    const statusLabel = data.status === "available" ? "Данные доступны" : "Источники не готовы";
    const chips = [
      statusLabel + " · полнота: " + (data.completeness || "—"),
      "Баланс провайдеров: " + (data.provider_balances?.status === "unverified" ? "не подтверждён" : data.provider_balances?.status || "—"),
      "Выручка: " + (data.revenue?.status === "not_connected" ? "не подключена" : data.revenue?.status || "—"),
      "Подписки: " + (data.subscriptions?.status === "not_connected" ? "не подключены" : data.subscriptions?.status || "—")
    ];
    chips.forEach(label => substatus.append(adminNode("span", "owner-finance-chip", label)));
    if (Array.isArray(data.missing_sources) && data.missing_sources.length) {
      substatus.append(adminNode("span", "owner-finance-chip", "Не хватает: " + data.missing_sources.join(", ")));
    }
    const providerRows = Array.isArray(data.providers) ? data.providers : [];
    if (!providerRows.length) providers.append(adminNode("div", "admin-empty", "Провайдерские расходы пока недоступны."));
    providerRows.forEach(item => {
      const card = adminNode("article", "admin-item");
      const head = adminNode("div", "admin-item-head");
      head.append(adminNode("b", "", String(item.provider || "AI-провайдер").toUpperCase()),
        adminNode("span", "admin-status", item.enabled ? "Включён в бюджете" : "Не включён"));
      card.append(head);
      card.append(adminNode("p", "admin-item-meta", "Сегодня: " + financeUsd(item.actual_spend_today_usd) +
        " · Месяц: " + financeUsd(item.actual_spend_month_usd)));
      card.append(adminNode("p", "admin-item-meta", "Резервы: " + financeUsd(item.open_reservations_usd) +
        " · Неопределённые: " + financeCount(item.uncertain_reservations)));
      card.append(adminNode("p", "admin-item-meta", "Лимит на день: " +
        (item.daily_budget_usd == null ? "не задан" : financeUsd(item.daily_budget_usd)) +
        " · на месяц: " + (item.monthly_budget_usd == null ? "не задан" : financeUsd(item.monthly_budget_usd))));
      card.append(adminNode("p", "admin-item-meta", "Баланс у провайдера: не подтверждён."));
      providers.append(card);
    });
    const items = Array.isArray(data.recommendations) ? data.recommendations : [];
    if (!items.length) recommendations.append(adminNode("div", "admin-empty", "Новых рекомендаций нет."));
    items.forEach(item => {
      const card = adminNode("article", "admin-item owner-finance-recommendation");
      card.dataset.severity = item.severity || "info";
      card.append(adminNode("div", "admin-item-head", item.title || "Рекомендация"));
      card.append(adminNode("p", "admin-item-text", item.detail || ""));
      recommendations.append(card);
    });
    const chatForm = $("#ownerFinanceChatForm");
    const chatStatus = $("#ownerFinanceChatStatus");
    const chatEnabled = data.accountant_chat_enabled === true && data.status === "available";
    if (chatForm) chatForm.hidden = !chatEnabled;
    if (chatStatus) chatStatus.textContent = chatEnabled
      ? "Вопросы обрабатываются только по текущей проверенной сводке. Финансовые действия недоступны."
      : data.status !== "available"
        ? "AI-чат недоступен: сначала нужно подтвердить полноту финансовых источников."
        : "AI-чат аудитора выключен до отдельного включения OWNER_ACCOUNTANT_ENABLED.";
  };

  const beginOwnerFinanceMfa = async () => {
    const mfaPanel = $("#ownerFinanceMfa"), form = $("#ownerFinanceMfaForm");
    const qrWrap = $("#ownerFinanceQrWrap"), qr = $("#ownerFinanceQr"), secret = $("#ownerFinanceSecret");
    const open = $("#ownerFinanceOpen");
    if (!supabaseClient || !authSession?.user) {
      ownerFinanceFeedback("Для финансового кабинета войдите в аккаунт через PWA Studio.");
      return;
    }
    if (open) open.disabled = true;
    ownerFinanceFeedback("Проверяем фактор MFA владельца…");
    if (mfaPanel) mfaPanel.hidden = true;
    if (form) form.hidden = true;
    if (qrWrap) qrWrap.hidden = true;
    ownerFinanceMfaState = { factorId: null, challengeId: null, enrolling: false };
    try {
      const { data: factorData, error: factorError } = await supabaseClient.auth.mfa.listFactors();
      if (factorError) throw factorError;
      let factor = (factorData?.totp || []).find(item => item.status === "verified");
      if (!factor) {
        ownerFinanceFeedback("Для владельца ещё не подключён TOTP-аутентификатор. Создаём защищённую привязку…");
        const { data: enrolled, error: enrollError } = await supabaseClient.auth.mfa.enroll({
          factorType: "totp", friendlyName: "PWA Studio Finance Office"
        });
        if (enrollError) throw enrollError;
        factor = { id: enrolled.id };
        ownerFinanceMfaState.enrolling = true;
        const qrCode = enrolled.totp?.qr_code || "";
        if (qr && qrCode) {
          qr.src = qrCode.startsWith("data:") ? qrCode :
            "data:image/svg+xml;charset=utf-8," + encodeURIComponent(qrCode);
          qr.hidden = false;
        }
        if (secret) secret.textContent = enrolled.totp?.secret || "Секрет не предоставлен провайдером.";
        if (qrWrap) qrWrap.hidden = false;
      }
      ownerFinanceMfaState.factorId = factor.id;
      const { data: challenge, error: challengeError } = await supabaseClient.auth.mfa.challenge({ factorId: factor.id });
      if (challengeError) throw challengeError;
      ownerFinanceMfaState.challengeId = challenge.id;
      if (mfaPanel) mfaPanel.hidden = false;
      if (form) form.hidden = false;
      $("#ownerFinanceOtp")?.focus();
      ownerFinanceFeedback(ownerFinanceMfaState.enrolling
        ? "Отсканируйте QR-код, затем введите шестизначный код из приложения."
        : "Введите свежий шестизначный код из приложения-аутентификатора.");
    } catch (error) {
      ownerFinanceFeedback("Не удалось подготовить MFA: " + (error.message || "проверьте настройки входа."));
    } finally {
      if (open) open.disabled = false;
    }
  };

  const loadOwnerFinanceSummary = async () => {
    const button = $("#ownerFinanceOpen");
    if (!ownerFinanceMfaIsFresh()) return false;
    const requestUserId = authSession?.user?.id || null;
    const requestAuthVersion = authContextVersion;
    const requestMfaGeneration = ownerFinanceMfaGeneration;
    const isCurrent = () => requestAuthVersion === authContextVersion &&
      requestUserId === (authSession?.user?.id || null) &&
      requestMfaGeneration === ownerFinanceMfaGeneration;
    if (!requestUserId) return false;
    if (button) button.disabled = true;
    ownerFinanceFeedback("Проверяем доступ владельца и загружаем финансовую сводку…");
    try {
      const data = await apiRequest("/api/admin/finance/summary");
      // A slow response must never re-open private data after account switch or MFA expiry.
      if (!isCurrent() || !ownerFinanceMfaIsFresh()) return false;
      renderOwnerFinanceSummary(data);
      financeAuditorMemoryManager.setUnlocked(true);
      await financeAuditorMemoryManager.load();
      // Memory loading is another async boundary; re-check before leaving any owner UI visible.
      if (!isCurrent() || !ownerFinanceMfaIsFresh()) {
        lockOwnerFinanceMfaUi();
        return false;
      }
      ownerFinanceFeedback(data.status === "available"
        ? "✓ Сводка обновлена. Это отчёт только для чтения; реальные балансы провайдеров не подтверждены."
        : "Сводка открыта безопасно, но часть канонических источников ещё не готова: " +
          ((data.missing_sources || []).join(", ") || "см. рекомендации ниже") + ".");
      const mfaPanel = $("#ownerFinanceMfa"); if (mfaPanel) mfaPanel.hidden = true;
      return true;
    } catch (error) {
      if (!isCurrent()) return false;
      ownerFinanceFeedback("Доступ не открыт: " + error.message +
        (String(error.message).includes("MFA") ? " Нажмите «Подтвердить и открыть» и пройдите проверку ещё раз." : ""));
      return false;
    } finally {
      if (isCurrent() && button) button.disabled = false;
    }
  };

  const appendOwnerFinanceChatMessage = (role, content) => {
    const list = $("#ownerFinanceChatMessages");
    if (!list) return;
    const card = adminNode("article", "owner-finance-chat-message " + role);
    card.append(adminNode("small", "", role === "owner" ? "Вы" : "Finance Guardian"));
    card.append(adminNode("p", "", content));
    list.append(card);
    while (list.children.length > 20) list.firstElementChild?.remove();
  };

  $("#ownerFinanceChatForm")?.addEventListener("submit", async event => {
    event.preventDefault();
    if (!ownerFinanceMfaIsFresh()) return;
    const context = captureMemoryAuthContext();
    if (!context.userId) return;
    const input = $("#ownerFinanceChatInput");
    const message = (input?.value || "").trim();
    if (!message || message.length > 4000) {
      const status = $("#ownerFinanceChatStatus");
      if (status) status.textContent = "Введите вопрос длиной от 1 до 4000 символов.";
      return;
    }
    const form = $("#ownerFinanceChatForm");
    const submit = form?.querySelector("button[type=submit]");
    if (submit) submit.disabled = true;
    const status = $("#ownerFinanceChatStatus");
    if (status) status.textContent = "Проверяем сводку и готовим ответ аудитора…";
    try {
      const data = await apiRequest("/api/owner/finance/accountant/chat", {
        method: "POST", body: JSON.stringify({ message })
      });
      if (!context.isCurrent() || !ownerFinanceMfaIsFresh()) return;
      appendOwnerFinanceChatMessage("owner", message);
      appendOwnerFinanceChatMessage("assistant", data.reply || "Аудитор не вернул текст ответа.");
      if (input) input.value = "";
      if (status) status.textContent = "Ответ подготовлен по текущей финансовой сводке. Действия не выполнялись.";
    } catch (error) {
      if (!context.isCurrent()) return;
      if (status) status.textContent = "Не удалось получить ответ: " + error.message;
    } finally {
      if (context.isCurrent() && submit) submit.disabled = false;
    }
  });

  $("#ownerFinanceOpen")?.addEventListener("click", beginOwnerFinanceMfa);
  $("#ownerFinanceMfaForm")?.addEventListener("submit", async event => {
    event.preventDefault();
    const code = ($("#ownerFinanceOtp")?.value || "").replace(/\D/g, "");
    if (!/^\d{6}$/.test(code) || !ownerFinanceMfaState.factorId || !ownerFinanceMfaState.challengeId) {
      ownerFinanceFeedback("Введите шестизначный код из приложения-аутентификатора.");
      return;
    }
    const submit = $("#ownerFinanceMfaForm button[type=submit]");
    if (submit) submit.disabled = true;
    ownerFinanceFeedback("Подтверждаем второй фактор…");
    try {
      const { error } = await supabaseClient.auth.mfa.verify({
        factorId: ownerFinanceMfaState.factorId,
        challengeId: ownerFinanceMfaState.challengeId,
        code
      });
      if (error) throw error;
      armOwnerFinanceMfaExpiry();
      const { data: sessionData, error: sessionError } = await supabaseClient.auth.getSession();
      if (sessionError) throw sessionError;
      authSession = sessionData.session || authSession;
      $("#ownerFinanceOtp").value = "";
      const qrWrap = $("#ownerFinanceQrWrap"); if (qrWrap) qrWrap.hidden = true;
      const qr = $("#ownerFinanceQr"); if (qr) qr.removeAttribute("src");
      const secret = $("#ownerFinanceSecret"); if (secret) secret.textContent = "";
      const opened = await loadOwnerFinanceSummary();
      if (opened) await loadAdminWorkspace();
    } catch (error) {
      ownerFinanceFeedback("Код не принят: " + (error.message || "попробуйте ещё раз."));
    } finally {
      if (submit) submit.disabled = false;
    }
  });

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
  $("#adminRefresh")?.addEventListener("click",beginOwnerFinanceMfa);
  $("#klingBalanceRefresh")?.addEventListener("click",loadKlingAccountBalance);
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
  const labels = {guestspace:"Гостевое пространство",account:"Личный кабинет",rules:"Правила и безопасность",home:"Главная",create:"Создать видео",movie:"Миникиностудия",editor:"Видеоредактор",prompts:"Prompt Studio",library:"Медиатека",characters:"Библиотека персонажей",voice:"Голос и музыка",showcase:"Афиша",scenes:"Сценарий и сцены",assistant:"Кати",guide:"Путеводитель",about:"О студии",settings:"Настройки"};

  function navigate(view) {
    if (!labels[view]) return;
    const pixelWorkspaceIds = new Set(["home","create","movie","editor","prompts","library","showcase","characters","account","voice","scenes","assistant","guide","rules","settings","about","guestspace"]);
    if (view !== "assistant" && pixelWorkspaceIds.has(view) && activeWorkspaceId !== view) {
      activeWorkspaceId = view;
      // A plan belongs to exactly one workspace; navigation invalidates previews and handoffs.
      pixelPreviewGeneration += 1;
      currentPixelPlan = null;
      const handoff = $("#pixelPlanHandoffButton"); if (handoff) handoff.disabled = true;
      const previewPanel = $("#pixelPreviewPanel"); if (previewPanel) previewPanel.hidden = true;
      const previewSteps = $("#pixelPreviewSteps"); if (previewSteps) previewSteps.replaceChildren();
      const previewStatus = $("#pixelPreviewStatus"); if (previewStatus) previewStatus.textContent = "Раздел изменился. Сформируйте новый план Pixel.";
    }
    updatePixelWorkspaceLabel();
    $$(".view").forEach(el => el.classList.toggle("active", el.id === "view-" + view));
    $$(".nav-item[data-view]").forEach(el => el.classList.toggle("active", el.dataset.view === view));
    $("#crumbCurrent").textContent = labels[view];
    $("#sidebar").classList.remove("open");
    window.location.hash = view === "home" ? "" : view;
    if(view==="guestspace" && typeof renderGuestSpace==="function")renderGuestSpace();
    window.scrollTo({top:0,behavior:"smooth"});
  }

  function updatePixelWorkspaceLabel() {
    const label = $("#pixelWorkspaceLabel");
    if (!label) return;
    const workspaceLabels = {home:"Главная",create:"Создать видео",movie:"Миникиностудия",editor:"Видеоредактор",prompts:"Prompt Studio",library:"Медиатека",showcase:"Афиша",characters:"Библиотека персонажей",account:"Личный кабинет",voice:"Голос и музыка",scenes:"Сценарий и сцены",guide:"Путеводитель",rules:"Правила и безопасность",settings:"Настройки",about:"О студии",guestspace:"Гостевое пространство"};
    const suggestions = {
      home:["Составь план работы в студии","Помоги выбрать инструмент","Придумай творческий проект"],
      create:["Подготовь идею короткого видео","Составь подробный промт для видео","Проверь мой замысел перед генерацией"],
      movie:["Разработай концепцию мини-фильма","Разбей историю на сцены","Подготовь карточки персонажей"],
      editor:["Составь план монтажа ролика","Помоги улучшить ритм и переходы","Проверь настройки экспорта"],
      prompts:["Улучши мой промт","Сделай промт точнее и выразительнее","Объясни параметры промта"],
      library:["Предложи структуру медиатеки","Помоги составить каталог материалов","Подскажи правила именования файлов"],
      showcase:["Подготовь описание проекта для афиши","Придумай привлекательный заголовок","Улучши презентацию моей работы"],
      characters:["Разработай образ персонажа","Составь описание внешности и характера","Проверь согласованность персонажа"],
      account:["Объясни настройки аккаунта","Помоги разобраться с профилем","Подскажи, как защитить аккаунт"],
      voice:["Подготовь текст для озвучки","Предложи стиль голоса для ролика","Помоги разработать музыкальную идею"],
      scenes:["Разбей сюжет на сцены","Проверь структуру сценария","Подготовь описание следующей сцены"],
      guide:["Покажи, с чего начать в студии","Объясни возможности разделов","Составь маршрут освоения PWA Studio"],
      rules:["Объясни правила безопасной работы","Проверь идею на возможные риски","Подскажи, как защитить авторство"],
      settings:["Помоги разобраться с настройками","Объясни доступные параметры","Подскажи безопасную конфигурацию"],
      about:["Объясни возможности PWA Studio","Помоги познакомиться со студией","Покажи основные инструменты"],
      guestspace:["Помоги подготовить гостевой черновик","Объясни ограничения гостевого режима","Подскажи, как сохранить работу после входа"]
    };
    label.textContent = workspaceLabels[activeWorkspaceId] || "Главная";
    const buttons = $$(".suggestion-row [data-assist]");
    (suggestions[activeWorkspaceId] || suggestions.home).forEach((prompt, index) => {
      if (!buttons[index]) return;
      buttons[index].textContent = prompt.length > 31 ? prompt.slice(0, 29) + "…" : prompt;
      buttons[index].dataset.assist = prompt;
      buttons[index].title = prompt;
      buttons[index].setAttribute("aria-label", prompt);
    });
  }
  updatePixelWorkspaceLabel();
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

  $("#buildPrompt").addEventListener("click", async () => {
    if (!authSession?.user) { setAuthMode("signup"); setAuthMessage("Войдите или зарегистрируйтесь, чтобы пользоваться AI-инструментами."); return; }
    const idea = $("#promptIdea").value.trim();
    if (!idea) {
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
  let activeAssistantSpeechButton = null;
  let activeAssistantUtterance = null;
  const stopAssistantSpeech = () => {
    const button = activeAssistantSpeechButton;
    activeAssistantSpeechButton = null;
    activeAssistantUtterance = null;
    if (button) button.textContent = "🔊 Слушать";
    if (window.speechSynthesis && typeof window.speechSynthesis.cancel === "function") {
      window.speechSynthesis.cancel();
    }
  };
  const speakAssistantMessage = (content, button) => {
    const synth = window.speechSynthesis;
    const Utterance = window.SpeechSynthesisUtterance;
    if (!synth || typeof Utterance !== "function") {
      setAssistantStatus("Озвучивание не поддерживается этим браузером. Ответ можно прочитать текстом.");
      return;
    }
    if (activeAssistantSpeechButton === button && synth.speaking) {
      stopAssistantSpeech();
      return;
    }
    stopAssistantSpeech();
    const text = String(content || "").trim().slice(0, 12000);
    if (!text) return;
    const utterance = new Utterance(text);
    utterance.lang = "ru-RU";
    const russianVoice = (synth.getVoices?.() || []).find(voice => /^ru(?:-|$)/i.test(voice.lang));
    if (russianVoice) utterance.voice = russianVoice;
    activeAssistantSpeechButton = button;
    activeAssistantUtterance = utterance;
    button.textContent = "■ Остановить";
    utterance.onend = () => {
      if (activeAssistantUtterance !== utterance) return;
      activeAssistantUtterance = null;
      activeAssistantSpeechButton = null;
      button.textContent = "🔊 Слушать";
    };
    utterance.onerror = () => {
      if (activeAssistantUtterance !== utterance) return;
      activeAssistantUtterance = null;
      activeAssistantSpeechButton = null;
      button.textContent = "🔊 Слушать";
      setAssistantStatus("Браузер не смог озвучить ответ. Проверьте системный голос и громкость устройства.");
    };
    synth.speak(utterance);
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopAssistantSpeech();
  });
  window.addEventListener("pagehide", stopAssistantSpeech);

  const renderAssistantMessage = (role, content, specialistPlan = null) => {
    const bubble = document.createElement("div");
    bubble.className = "helper-text assistant-message " + (role === "user" ? "user-message" : "ai-message");
    const text = document.createElement("div");
    text.className = "assistant-message-content";
    const assistantName = activeAssistantId === "pixel" ? "Пиксель" : "Кати";
    text.textContent = (role === "user" ? "Вы: " : assistantName + ": ") + content;
    bubble.appendChild(text);
    if (role !== "user" && specialistPlan && Array.isArray(specialistPlan.roles) && specialistPlan.roles.length) {
      const team = document.createElement("div");
      team.className = "assistant-specialist-plan";
      team.textContent = "План команды: " + specialistPlan.roles.map(item => item.display_name).filter(Boolean).join(" · ") + " (подготовка плана, без отдельных запусков моделей)";
      team.setAttribute("role", "note");
      bubble.appendChild(team);
    }
    if (role !== "user") {
      const speak = document.createElement("button");
      speak.type = "button";
      speak.className = "secondary-button assistant-speak-button";
      speak.textContent = "🔊 Слушать";
      speak.setAttribute("aria-label", "Прослушать ответ " + assistantName);
      speak.addEventListener("click", () => speakAssistantMessage(content, speak));
      bubble.appendChild(speak);

      const copy = document.createElement("button");
      copy.type = "button"; copy.className = "secondary-button assistant-copy-button";
      copy.textContent = "⧉ Копировать";
      copy.addEventListener("click", () => copyAssistantText(content, copy));
      bubble.appendChild(copy);
    }
    assistantMessages.appendChild(bubble);
    // Keep the companion card visible while the conversation transcript grows.
    // Hiding the whole welcome block also removed Kati's avatar and presence card.
    const suggestions = document.querySelector(".assistant-panel .suggestion-row");
    if (suggestions) suggestions.hidden = true;
  };
  const clearAssistantMessages = () => {
    stopAssistantSpeech();
    if (assistantMessages) assistantMessages.replaceChildren();
    const welcome = document.querySelector(".assistant-welcome");
    if (welcome) welcome.hidden = false;
    const assistantName = activeAssistantId === "pixel" ? "Пиксель" : "Кати";
    setKatiPresence("idle", assistantName + " рядом · готов(а) общаться");
    const suggestions = document.querySelector(".assistant-panel .suggestion-row");
    if (suggestions) suggestions.hidden = activeAssistantId === "pixel";
  };
  const loadAssistantMessages = async conversationId => {
    if (!supabaseClient || !authSession?.user || !conversationId) return;
    const requestUserId = authSession.user.id;
    const requestVersion = authContextVersion;
    const requestSpaceVersion = assistantSpaceVersion;
    const { data, error } = await supabaseClient.from("assistant_messages")
      .select("id,role,content,created_at").eq("conversation_id", conversationId)
      .eq("user_id", requestUserId).order("created_at", { ascending: true });
    if (error) throw error;
    if (authSession?.user?.id !== requestUserId || authContextVersion !== requestVersion ||
        assistantSpaceVersion !== requestSpaceVersion) return;
    clearAssistantMessages();
    (data || []).forEach(message => renderAssistantMessage(message.role, message.content));
    activeAssistantConversationId = conversationId;
  };
  const ensureAssistantSpacesReady = async () => {
    if (assistantSpacesStatusLoaded) {
      if (!assistantAvailableSpaces.includes(activeAssistantId)) {
        activeAssistantId = "kati";
        assistantSpaceVersion += 1;
        activeAssistantConversationId = null;
      }
      if (assistantModeSelect) {
        assistantModeSelect.disabled = !assistantSpacesReady;
        if (!assistantSpacesReady) assistantModeSelect.value = "kati";
      }
      applyAssistantModeUi();
      return assistantSpacesReady;
    }
    if (!authSession?.access_token) return false;
    try {
      const status = await apiRequest("/api/assistant-spaces/status");
      if (!status || typeof status.enabled !== "boolean" || !Array.isArray(status.spaces)) {
        throw new Error("Сервер вернул неполный статус помощников.");
      }
      assistantSpacesReady = status.enabled === true;
      assistantAvailableSpaces = status.enabled ? [...new Set(["kati", ...status.spaces.filter(id => ["kati", "pixel"].includes(id))])] : ["kati"];
      assistantSpacesStatusLoaded = true;
      assistantSpacesStatusError = "";
    } catch (error) {
      // Do not cache a transient failure: allow an explicit retry without reloading the app.
      assistantSpacesReady = false;
      assistantAvailableSpaces = ["kati"];
      assistantSpacesStatusLoaded = false;
      assistantSpacesStatusError = error?.message || "Неизвестная ошибка";
    }
    if (!assistantAvailableSpaces.includes(activeAssistantId)) {
      activeAssistantId = "kati";
      assistantSpaceVersion += 1;
      activeAssistantConversationId = null;
    }
    if (assistantModeSelect) {
      assistantModeSelect.disabled = !assistantSpacesReady;
      Array.from(assistantModeSelect.options).forEach(option => { option.disabled = !assistantAvailableSpaces.includes(option.value); });
      if (!assistantAvailableSpaces.includes(activeAssistantId)) assistantModeSelect.value = "kati";
    }
    const modeStatus = $("#assistantModeStatus");
    if (modeStatus) modeStatus.textContent = assistantSpacesReady
      ? (assistantAvailableSpaces.includes("pixel")
        ? "Раздельные чаты Кати и Пикселя включены."
        : "Чат Кати доступен. Пиксель пока отключён на сервере.")
      : assistantSpacesStatusError
        ? "Не удалось проверить доступность отдельных чатов: " + assistantSpacesStatusError
        : "Раздельные чаты пока выключены на сервере. Кати остаётся доступна.";
    const retry = $("#assistantModeRetry");
    if (retry) retry.hidden = assistantSpacesReady || !assistantSpacesStatusError;
    applyAssistantModeUi();
    return assistantSpacesReady;
  };

  const renderAssistantHistory = async () => {
    if (!assistantHistoryList) return;
    if (!authSession?.user || !supabaseClient) {
      if (assistantModeSelect) assistantModeSelect.disabled = true;
      assistantHistoryList.replaceChildren();
      setAssistantStatus("Войдите в аккаунт, чтобы сохранять историю диалогов.");
      clearAssistantMessages(); activeAssistantConversationId = null; return;
    }
    const initialUserId = authSession.user.id;
    const initialAuthVersion = authContextVersion;
    await ensureAssistantSpacesReady();
    if (authSession?.user?.id !== initialUserId || authContextVersion !== initialAuthVersion) return;
    const requestUserId = initialUserId;
    const requestVersion = initialAuthVersion;
    const requestSpaceVersion = assistantSpaceVersion;
    const requestKey = String(requestVersion) + ":" + String(requestSpaceVersion);
    const requestIsCurrent = () => authSession?.user?.id === requestUserId &&
      authContextVersion === requestVersion && assistantSpaceVersion === requestSpaceVersion;
    if (assistantHistoryBusyVersion === requestKey) return;
    assistantHistoryBusyVersion = requestKey;
    setAssistantStatus("Загружаем ваши диалоги…");
    try {
      // Always scope PWA Studio history to the active PWA assistant.
      // The DB may contain legacy rows for the separate Katarina app; never
      // fall back to an unfiltered conversation list when assistant spaces are disabled.
      let conversationQuery = supabaseClient.from("assistant_conversations")
        .select("id,title,updated_at,assistant_id")
        .eq("user_id", requestUserId)
        .eq("assistant_id", activeAssistantId);
      const { data, error } = await conversationQuery.order("updated_at", { ascending: false });
      if (error) throw error;
      if (!requestIsCurrent()) return;
      assistantHistoryList.replaceChildren();
      (data || []).forEach(conversation => {
        const row = document.createElement("div"); row.className = "assistant-history-row";
        const open = document.createElement("button"); open.type = "button";
        open.className = "assistant-history-open"; open.textContent = conversation.title || "Новый диалог";
        open.title = open.textContent; open.setAttribute("aria-current", conversation.id === activeAssistantConversationId ? "true" : "false");
        open.addEventListener("click", async () => {
          if (!requestIsCurrent()) return;
          try {
            await loadAssistantMessages(conversation.id);
            if (!requestIsCurrent()) return;
            renderAssistantHistory(); setAssistantStatus("");
          } catch (error) {
            if (requestIsCurrent()) setAssistantStatus("Не удалось открыть диалог: " + error.message);
          }
        });
        const rename = document.createElement("button"); rename.type = "button";
        rename.className = "assistant-history-rename"; rename.textContent = "✎";
        rename.title = "Переименовать диалог"; rename.setAttribute("aria-label", "Переименовать диалог");
        rename.addEventListener("click", async () => {
          if (!requestIsCurrent()) return;
          const title = prompt("Название диалога:", conversation.title || "Новый диалог");
          if (title === null || !requestIsCurrent()) return;
          const cleanTitle = title.trim().slice(0, 100); if (!cleanTitle) return;
          const { error: updateError } = await supabaseClient.from("assistant_conversations")
            .update({ title: cleanTitle }).eq("id", conversation.id).eq("user_id", requestUserId);
          if (!requestIsCurrent()) return;
          if (updateError) setAssistantStatus("Не удалось переименовать: " + updateError.message);
          else { setAssistantStatus("Название сохранено."); renderAssistantHistory(); }
        });
        row.append(open, rename); assistantHistoryList.appendChild(row);
      });
      if (!activeAssistantConversationId && data?.length) {
        await loadAssistantMessages(data[0].id);
        if (!requestIsCurrent()) return;
      }
      const assistantName = activeAssistantId === "pixel" ? "Пикселя" : "Кати";
      setAssistantStatus((data || []).length ? "Диалоги " + assistantName + " сохраняются отдельно в вашем аккаунте." : "У " + assistantName + " пока нет диалогов. Начните новый разговор.");
    } catch (error) {
      if (requestIsCurrent()) setAssistantStatus("История пока недоступна. Проверьте, применена ли миграция Supabase. " + error.message);
    } finally {
      if (assistantHistoryBusyVersion === requestKey) assistantHistoryBusyVersion = null;
    }
  };
  const startAssistantConversation = async () => {
    if (!authSession?.user || !supabaseClient) throw new Error("Сначала войдите в аккаунт.");
    if (activeAssistantId !== "kati" && (!assistantSpacesReady || !assistantAvailableSpaces.includes(activeAssistantId))) {
      throw new Error("Этот чат пока не подтверждён сервером. Повторите проверку доступности помощников.");
    }
    const requestUserId = authSession.user.id;
    const requestVersion = authContextVersion;
    const requestSpaceVersion = assistantSpaceVersion;
    const conversationPayload = { user_id: requestUserId, title: "Новый диалог" };
    if (assistantSpacesReady) conversationPayload.assistant_id = activeAssistantId;
    const { data, error } = await supabaseClient.from("assistant_conversations")
      .insert(conversationPayload).select("id").single();
    if (error) throw error;
    if (authSession?.user?.id !== requestUserId || authContextVersion !== requestVersion ||
        assistantSpaceVersion !== requestSpaceVersion) return;
    activeAssistantConversationId = data.id; clearAssistantMessages();
    await renderAssistantHistory();
    if (authSession?.user?.id !== requestUserId || authContextVersion !== requestVersion) return;
    setAssistantStatus("Создан новый диалог. Предыдущие разговоры сохранены.");
  };
  $("#assistantNewChat")?.addEventListener("click", async () => {
    try { await startAssistantConversation(); $("#assistantInput").focus(); }
    catch (error) { setAssistantStatus("Не удалось создать диалог: " + error.message); }
  });
  const assistantModeSelect = $("#assistantMode");
  const applyAssistantModeUi = () => {
    const isPixel = assistantSpacesReady && activeAssistantId === "pixel";
    const assistantName = isPixel ? "Пиксель" : "Кати";
    const assistantId = isPixel ? "pixel" : "kati";
    const title = $("#assistantModeTitle");
    const description = $("#assistantModeDescription");
    const welcomeTitle = $("#assistantWelcomeTitle");
    const welcomeDescription = $("#assistantWelcomeDescription");
    const input = $("#assistantInput");
    const helper = $("#assistantChatHelper");
    const stage = document.querySelector(".kati-stage");
    const contextBar = document.querySelector(".pixel-context-bar");
    const previewTools = document.querySelector(".pixel-preview-tools");
    const previewPanel = $("#pixelPreviewPanel");
    const presence = document.querySelector(".kati-presence");
    const katiSuggestions = document.querySelector(".assistant-panel .suggestion-row");
    if (katiSuggestions) katiSuggestions.hidden = isPixel;
    if (title) title.textContent = assistantName;
    if (description) description.textContent = isPixel
      ? "Технический помощник рабочего пространства: анализ, безопасные планы, проверка и организация."
      : "Творческая помощница студии: идеи, истории, сценарии, промты и медиатека.";
    if (welcomeTitle) welcomeTitle.textContent = isPixel
      ? "Привет, я Пиксель. Помогу разобраться с рабочим пространством."
      : "Привет, я Кати! Добро пожаловать в нашу творческую вселенную.";
    if (welcomeDescription) welcomeDescription.textContent = isPixel
      ? "Сформулируйте задачу и выберите режим. Пиксель анализирует и предлагает план, но не меняет файлы и настройки автоматически."
      : "Не знаешь, с чего начать? Помогу придумать идею, превратить её в сценарий, сцены и промты, а ещё разобраться с инструментами студии.";
    if (input) {
      input.placeholder = isPixel ? "Опишите задачу в рабочем пространстве…" : "Расскажите, что хотите создать…";
      input.setAttribute("aria-label", isPixel ? "Сообщение Пикселю" : "Сообщение Кати");
    }
    if (helper) helper.textContent = isPixel
      ? "Пиксель консультирует и предлагает планы. Автоматическое выполнение действий отключено."
      : "Текстовый чат обращается к выбранной серверной AI-модели. Голосовой ввод запускается отдельно; для прослушивания ответа нажмите «🔊 Слушать».";
    if (stage) stage.hidden = false;
    stage?.querySelectorAll("[data-assistant-avatar]").forEach(avatar => { avatar.hidden = avatar.dataset.assistantAvatar !== assistantId; });
    if (presence) presence.hidden = isPixel;
    if (contextBar) contextBar.hidden = !isPixel;
    if (previewTools) previewTools.hidden = !isPixel;
    $$(".assistant-memory-panel[data-assistant]").forEach(panel => {
      panel.hidden = panel.dataset.assistant !== activeAssistantId || (panel.dataset.assistant !== "kati" && !assistantAvailableSpaces.includes(panel.dataset.assistant));
    });
    const stateLabel = $("#katiStateLabel");
    if (stateLabel) stateLabel.querySelector("span:last-child").textContent =
      isPixel ? "Пиксель готов помочь с задачей" : "Кати рядом · готова общаться";
  };
  const changeAssistantMode = async nextMode => {
    const next = ["kati", "pixel"].includes(nextMode) ? nextMode : "kati";
    if (next === activeAssistantId || !assistantAvailableSpaces.includes(next)) return;
    activeAssistantId = next;
    assistantSpaceVersion += 1;
    activeAssistantConversationId = null;
    assistantHistoryBusyVersion = null;
    clearAssistantMessages();
    applyAssistantModeUi();
    await renderAssistantHistory();
  };
  assistantModeSelect?.addEventListener("change", () => {
    changeAssistantMode(assistantModeSelect.value).catch(error =>
      setAssistantStatus("Не удалось переключить помощника: " + error.message));
  });
  $("#assistantModeRetry")?.addEventListener("click", async () => {
    const retry = $("#assistantModeRetry");
    if (retry) retry.disabled = true;
    assistantSpacesStatusLoaded = false;
    assistantSpacesStatusError = "";
    try {
      await ensureAssistantSpacesReady();
      await renderAssistantHistory();
    } finally {
      if (retry) retry.disabled = false;
    }
  });
  applyAssistantModeUi();
  $("#assistantForm").addEventListener("submit", async event => {
    event.preventDefault();
    const input = $("#assistantInput"); const value = input.value.trim(); if (!value) return;
    if (!authSession?.user) { setAuthMode("signup"); setAuthMessage("Войдите или зарегистрируйтесь, чтобы общаться с Кати."); return; }
    const button = $("#assistantForm button"); button.disabled = true; input.disabled = true; input.value = "";
    const requestUserId = authSession.user.id;
    const requestVersion = authContextVersion;
    const requestSpaceVersion = assistantSpaceVersion;
    const contextIsCurrent = () => authSession?.user?.id === requestUserId &&
      authContextVersion === requestVersion && assistantSpaceVersion === requestSpaceVersion;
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
      const assistantName = activeAssistantId === "pixel" ? "Пиксель" : "Кати";
      setKatiPresence("thinking", assistantName + " обдумывает ответ…");
      const { data: titleRow } = await supabaseClient.from("assistant_conversations")
        .select("title").eq("id", conversationId).eq("user_id", requestUserId).single();
      if (!contextIsCurrent()) return;
      if (titleRow?.title === "Новый диалог") {
        await supabaseClient.from("assistant_conversations")
          .update({ title: value.slice(0, 72) }).eq("id", conversationId).eq("user_id", requestUserId);
      }
      if (!contextIsCurrent()) return;
      const chatPayload = { message: value, history: chatHistory, assistant_id: activeAssistantId };
      if (assistantSpacesReady && activeAssistantId === "pixel") {
        chatPayload.workspace_context = {
          workspace_id: activeWorkspaceId,
          action: $("#pixelActionMode")?.value || "explain",
          user_goal: value.slice(0, 1000)
        };
      }
      const result = await apiRequest("/api/chat", { method: "POST", body: JSON.stringify(chatPayload) });
      if (!contextIsCurrent()) return;
      const { error: assistantSaveError } = await supabaseClient.from("assistant_messages")
        .insert({ conversation_id: conversationId, user_id: requestUserId, role: "assistant", content: result.reply });
      if (assistantSaveError) throw assistantSaveError;
      if (!contextIsCurrent()) return;
      renderAssistantMessage("assistant", result.reply, result.specialist_plan);
      setKatiPresence("answering", assistantName + " ответил(а) · можно продолжать"); await renderAssistantHistory();
    } catch (error) {
      if (!contextIsCurrent()) return;
      const detail = String(error?.message || "Неизвестная ошибка");
      setAssistantStatus("Сообщение не удалось полностью обработать: " + detail);
      const errorBubble = document.createElement("div");
      errorBubble.className = "helper-text assistant-message assistant-error-message";
      errorBubble.setAttribute("role", "alert");
      errorBubble.textContent = "Не удалось получить ответ. " + detail;
      assistantMessages.appendChild(errorBubble);
      setKatiPresence("idle", (activeAssistantId === "pixel" ? "Пиксель" : "Кати") + " готов(а) попробовать ещё раз");
    }
    finally { button.disabled = false; input.disabled = false; input.focus(); }
  });
  // Pixel task preview: authenticated, bounded and strictly read-only.
  const pixelPreviewButton = $("#pixelPreviewButton");
  const pixelPreviewPanel = $("#pixelPreviewPanel");
  const pixelPreviewStatus = $("#pixelPreviewStatus");
  const pixelPreviewActionLabels = { explain: "Объяснить", create: "Подготовить", edit: "Предложить правку", check: "Проверить", organize: "Организовать" };
  const pixelPlanHandoffButton = $("#pixelPlanHandoffButton");
  pixelPlanHandoffButton?.addEventListener("click", () => {
    const plan = currentPixelPlan;
    const input = $("#assistantInput");
    if (!plan || !input) return;
    const stillCurrent = authSession?.user?.id === plan.userId &&
      authContextVersion === plan.authVersion &&
      activeWorkspaceId === plan.workspaceId &&
      ($("#pixelActionMode")?.value || "explain") === plan.action &&
      ($("#assistantInput")?.value || "").trim().slice(0, 1000) === plan.userGoal;
    if (!stillCurrent) {
      currentPixelPlan = null;
      pixelPlanHandoffButton.disabled = true;
      if (pixelPreviewStatus) pixelPreviewStatus.textContent = "План устарел: раздел, запрос, режим или аккаунт изменился. Сформируйте новый план.";
      return;
    }
    const result = window.PWAPixelPlanHandoff?.prepare({
      workspaceTitle: plan.workspaceTitle,
      workspaceId: plan.workspaceId,
      actionLabel: pixelPreviewActionLabels[plan.action] || "План задачи",
      userGoal: plan.userGoal,
      objective: plan.objective,
      suggestedSteps: plan.suggestedSteps
    }, input);
    if (!result) {
      if (pixelPreviewStatus) pixelPreviewStatus.textContent = "Не удалось подготовить текст для Кати. План не отправлен.";
      return;
    }
    if (pixelPreviewStatus) pixelPreviewStatus.textContent = "План перенесён в поле Кати. Проверьте текст и нажмите «Отправить». Автоматической отправки нет.";
    if (assistantModeSelect && assistantModeSelect.value !== "kati") {
      assistantModeSelect.value = "kati";
      assistantModeSelect.dispatchEvent(new Event("change"));
    }
    currentPixelPlan = null;
    pixelPlanHandoffButton.disabled = true;
  });
  const clearPixelPreview = () => {
    pixelPreviewGeneration += 1;
    currentPixelPlan = null;
    if (pixelPlanHandoffButton) pixelPlanHandoffButton.disabled = true;
    if (pixelPreviewPanel) pixelPreviewPanel.hidden = true;
    if ($("#pixelPreviewSteps")) $("#pixelPreviewSteps").replaceChildren();
    if (pixelPreviewStatus) pixelPreviewStatus.textContent = "Сначала сформулируйте задачу — Pixel подготовит безопасный план.";
  };
  pixelPreviewButton?.addEventListener("click", async () => {
    const requestUserId = authSession?.user?.id;
    const requestToken = authSession?.access_token;
    const requestVersion = authContextVersion;
    if (!requestUserId || !requestToken) {
      if (pixelPreviewStatus) pixelPreviewStatus.textContent = "Войдите в аккаунт, чтобы запросить план Pixel.";
      setAuthMode("login");
      setAuthMessage("Войдите в аккаунт, чтобы использовать планирование Pixel.");
      return;
    }
    const generation = ++pixelPreviewGeneration;
    const action = $("#pixelActionMode")?.value || "explain";
    const userGoal = ($("#assistantInput")?.value || "").trim().slice(0, 1000);
    const requestWorkspaceId = activeWorkspaceId;
    const authIsCurrent = () => generation === pixelPreviewGeneration && authSession?.user?.id === requestUserId && authContextVersion === requestVersion;
    const requestIsCurrent = () => authIsCurrent() && activeWorkspaceId === requestWorkspaceId &&
      ($("#pixelActionMode")?.value || "explain") === action &&
      ($("#assistantInput")?.value || "").trim().slice(0, 1000) === userGoal;
    pixelPreviewButton.disabled = true;
    currentPixelPlan = null;
    if (pixelPlanHandoffButton) pixelPlanHandoffButton.disabled = true;
    if (pixelPreviewStatus) pixelPreviewStatus.textContent = "Pixel готовит план…";
    if (pixelPreviewPanel) pixelPreviewPanel.hidden = true;
    try {
      const preview = await apiRequest("/api/pixel/preview", {
        method: "POST",
        body: JSON.stringify({ workspace_id: requestWorkspaceId, action, user_goal: userGoal })
      });
      if (!requestIsCurrent()) return;
      $("#pixelPreviewTitle").textContent = "Pixel · " + (preview.workspace_title || "Рабочий раздел");
      $("#pixelPreviewMode").textContent = pixelPreviewActionLabels[preview.action] || "План задачи";
      $("#pixelPreviewObjective").textContent = preview.objective || "Цель не указана.";
      const steps = $("#pixelPreviewSteps");
      steps.replaceChildren();
      (Array.isArray(preview.suggested_steps) ? preview.suggested_steps : []).forEach(step => {
        const item = document.createElement("li");
        item.textContent = String(step);
        steps.appendChild(item);
      });
      if (pixelPreviewPanel) pixelPreviewPanel.hidden = false;
      currentPixelPlan = {
        userId: requestUserId, authVersion: requestVersion, workspaceId: requestWorkspaceId,
        action, userGoal, workspaceTitle: String(preview.workspace_title || "Рабочий раздел").slice(0, 120),
        objective: String(preview.objective || "Цель не указана.").slice(0, 1000),
        suggestedSteps: Array.isArray(preview.suggested_steps) ? preview.suggested_steps.slice(0, 8).map(step => String(step).slice(0, 500)) : []
      };
      if (pixelPlanHandoffButton) pixelPlanHandoffButton.disabled = false;
      if (pixelPreviewStatus) pixelPreviewStatus.textContent = "План готов. Это предварительный просмотр без выполнения.";
    } catch (error) {
      if (!requestIsCurrent()) return;
      const message = error?.message || "Неизвестная ошибка.";
      if (message.includes("(404)")) {
        if (pixelPreviewStatus) pixelPreviewStatus.textContent = "Предпросмотр пока выключен на сервере. Его включение выполняется отдельно владельцем.";
      } else {
        if (pixelPreviewStatus) pixelPreviewStatus.textContent = "Не удалось получить план: " + message;
      }
    } finally {
      if (authIsCurrent()) pixelPreviewButton.disabled = false;
    }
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
  const movieDeletedKey = (ownerId = authSession?.user?.id) => "pwa-studio-movie-deleted:" + (ownerId || "guest");
  const readMovieTombstones = (ownerId = authSession?.user?.id) => {
    try { const value = JSON.parse(localStorage.getItem(movieDeletedKey(ownerId)) || "[]"); return Array.isArray(value) ? value.filter(isUuid) : []; }
    catch { return []; }
  };
  const writeMovieTombstones = (ids, ownerId = authSession?.user?.id) => {
    try { localStorage.setItem(movieDeletedKey(ownerId), JSON.stringify([...new Set(ids.filter(isUuid))])); return true; }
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
      completedSteps: Array.isArray(saved.completedSteps) ? saved.completedSteps : [],
      versions: Array.isArray(saved.versions) ? saved.versions : []
    };
  };
  const scheduleMovieCloudSync = () => {
    const userId = authSession?.user?.id;
    const requestVersion = authContextVersion;
    if (!userId || !supabaseClient) return;
    clearTimeout(movieCloudState.timer);
    movieCloudState.timer = setTimeout(async () => {
      // Never let a queued sync from one account run after switching to guest or another user.
      const requestIsCurrent = () => authSession?.user?.id === userId && authContextVersion === requestVersion;
      if (!requestIsCurrent()) return;
      if (movieCloudState.syncing) { movieCloudState.pending = true; return; }
      movieCloudState.syncing = true;
      try {
        const deletedIds = readMovieTombstones(userId);
        if (deletedIds.length) {
          const { error: deleteError } = await supabaseClient.from("projects").delete()
            .in("id", deletedIds).eq("owner_id", userId).eq("project_type", "movie");
          if (deleteError) throw deleteError;
          // A request can finish after logout/account switch; never read or mutate the next account's local queue.
          if (!requestIsCurrent()) return;
          writeMovieTombstones(readMovieTombstones(userId).filter(id => !deletedIds.includes(id)), userId);
        }
        if (!requestIsCurrent()) return;
        const localProjects = movieRead().filter(project => !deletedIds.includes(project.id));
        const rows = localProjects.map(project => movieToCloudRow(project, userId));
        // Persist any UUID normalization before sending rows to Supabase.
        localStorage.setItem("pwa-studio-movie-projects:" + userId, JSON.stringify(localProjects));
        if (!requestIsCurrent()) return;
        if (rows.length) {
          const { error } = await supabaseClient.from("projects").upsert(rows, { onConflict: "id" });
          if (error) throw error;
        }
        if (!requestIsCurrent()) return;
        const feedback = $("#movieFeedback");
        if (feedback) feedback.textContent = deletedIds.length
          ? "✓ Фильмы и удаления синхронизированы с облаком Supabase."
          : "✓ Изменения сохранены в облаке Supabase.";
      } catch (error) {
        console.error("Movie cloud sync failed:", error);
        if (!requestIsCurrent()) return;
        const feedback = $("#movieFeedback");
        if (feedback) feedback.textContent = "Черновик сохранён на этом устройстве, но облачная синхронизация не удалась. Проверьте соединение и повторите попытку.";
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
    const requestVersion = authContextVersion;
    const requestIsCurrent = () => authSession?.user?.id === userId && authContextVersion === requestVersion;
    if (!userId || !supabaseClient || movieCloudState.loadingUser === userId) return;
    movieCloudState.loadingUser = userId;
    try {
      const { data, error } = await supabaseClient
        .from("projects")
        .select("id, owner_id, title, description, project_type, status, settings, created_at, updated_at")
        .eq("project_type", "movie")
        .eq("owner_id", userId)
        .order("updated_at", { ascending: false });
      if (error) throw error;
      if (!requestIsCurrent()) return;
      const deletedIds = readMovieTombstones(userId);
      if (deletedIds.length) {
        const { error: deleteError } = await supabaseClient.from("projects").delete()
          .in("id", deletedIds).eq("owner_id", userId).eq("project_type", "movie");
        if (deleteError) throw deleteError;
        if (!requestIsCurrent()) return;
        writeMovieTombstones([], userId);
      }
      const deletedSet = new Set(deletedIds);
      const local = movieRead().filter(project => !deletedSet.has(project.id));
      const merged = new Map(local.map(project => [project.id, project]));
      (data || []).filter(row => !deletedSet.has(row.id)).forEach(row => {
        const cloudProject = movieFromCloudRow(row);
        const localProject = merged.get(cloudProject.id);
        if (!localProject || new Date(cloudProject.updatedAt || 0) >= new Date(localProject.updatedAt || 0)) {
          merged.set(cloudProject.id, cloudProject);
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
      if (!requestIsCurrent()) return;
      const feedback = $("#movieFeedback");
      if (feedback) feedback.textContent = "Не удалось загрузить фильмы из облака. Локальные черновики сохранены на устройстве.";
    } finally {
      if (movieCloudState.loadingUser === userId) movieCloudState.loadingUser = null;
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
  // ShowFactory bridge: extend the canonical movie project instead of creating a parallel data store.
  window.PWAStudioShowFactoryBridge = {
    listProjects() { return movieRead().map(({id,name,genre,updatedAt})=>({id,name,genre,updatedAt})); },
    getActiveProjectId() {
      if (!authSession?.user || !activeMovieId) return null;
      const active = movieRead().find(project => project.id === activeMovieId);
      return active && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(active.id) ? active.id : null;
    },
     getProject(projectId) { return movieRead().find(project=>project.id===projectId) || null; },
    generateWritersRoom(payload) { return apiRequest("/api/showfactory/writers-room", { method: "POST", body: JSON.stringify(payload) }); },
    save(projectId, showFactory) {
      const projects=movieRead();
      const project=projects.find(item=>item.id===projectId);
      if(!project) throw new Error("Проект фильма не найден. Обновите список проектов.");
      addMovieVersion(project);
      project.showFactory=showFactory;
      project.updatedAt=new Date().toISOString();
      if(!movieWrite(projects)) throw new Error("Не удалось сохранить ShowFactory в проекте.");
      renderMovieProjects();
      return project;
    }
  };
  const movieId = () => (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : "movie-" + Date.now() + "-" + Math.random().toString(36).slice(2,9);
  // Movie projects are JSON-persisted. Deep-clone the snapshot so later nested
  // scene/cast/reference edits cannot mutate an earlier history entry by reference.
  const movieSnapshot = project => {
    const copy=JSON.parse(JSON.stringify(project));
    delete copy.versions;
    return copy;
  };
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
    const characterWrap=document.createElement("div"); characterWrap.className="movie-stage-field movie-details-characters";
    const characterLabel=document.createElement("span"); characterLabel.textContent="Персонажи из библиотеки";
    const characterChoices=document.createElement("div"); characterChoices.className="movie-character-choices";
    const characterHint=document.createElement("small"); characterHint.className="helper-text"; characterHint.textContent="Загружаем сохранённых персонажей…";
    characterWrap.append(characterLabel,characterChoices,characterHint); form.append(characterWrap);
    const currentUserId=authSession?.user?.id||null;
    const savedLinks=project.characterLinks?.ownerId===currentUserId?project.characterLinks:null;
    const savedCharacterIds=new Set(Array.isArray(savedLinks?.characterIds)?savedLinks.characterIds:[]);
    const selectedCharacterNames=new Map();
    let characterChoicesReady=!currentUserId;
    const saveCharacterButtons=[];
    const loadProjectCharacters=async()=>{
      if(!currentUserId){
        characterChoices.textContent="Войдите в аккаунт, чтобы прикреплять личных персонажей. Гостевой проект можно сохранить без них.";
        characterHint.textContent="Личные персонажи не переносятся в гостевые проекты.";
        characterChoicesReady=true; return;
      }
      try{
        const api=(localStorage.getItem(API_URL_KEY)||"https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/,"");
        const response=await fetch(api+"/api/characters?limit=100",{headers:{Authorization:"Bearer "+authSession.access_token}});
        const data=await response.json().catch(()=>[]);
        if(!response.ok)throw new Error(data.detail||"Ошибка API ("+response.status+").");
        if(authSession?.user?.id!==currentUserId)return;
        const available=(Array.isArray(data)?data:[]).filter(item=>!item.is_archived||savedCharacterIds.has(item.id));
        characterChoices.replaceChildren();
        available.forEach(character=>{
          const label=document.createElement("label"); label.className="movie-character-choice";
          const checkbox=document.createElement("input"); checkbox.type="checkbox"; checkbox.value=character.id; checkbox.checked=savedCharacterIds.has(character.id);
          const name=document.createElement("span"); name.textContent=character.name+(character.is_archived?" · архив":"");
          checkbox.addEventListener("change",()=>{if(checkbox.checked)selectedCharacterNames.set(character.id,character.name);else selectedCharacterNames.delete(character.id);});
          if(checkbox.checked)selectedCharacterNames.set(character.id,character.name);
          label.append(checkbox,name); characterChoices.append(label);
        });
        if(!available.length)characterChoices.textContent="В библиотеке пока нет активных персонажей.";
        characterHint.textContent=available.length?"Можно выбрать нескольких героев. Ранее привязанные архивные персонажи останутся доступны для этого проекта.":"Сначала добавьте персонажей в разделе «Библиотека персонажей».";
      }catch(error){
        characterChoices.textContent="Не удалось загрузить библиотеку персонажей.";
        characterHint.textContent=error.message+" Сохранённые связи останутся без изменений.";
        characterChoices.dataset.loadError="true";
      }finally{
        characterChoicesReady=true;
        saveCharacterButtons.forEach(button=>button.disabled=false);
      }
    };
    loadProjectCharacters();
    const actions=document.createElement("div"); actions.className="movie-stage-actions";
    const status=document.createElement("p"); status.className="movie-stage-feedback"; status.setAttribute("role","status"); status.style.cssText="display:block;flex-basis:100%;margin:8px 0;";
    const saveDraft=document.createElement("button"); saveDraft.type="button"; saveDraft.className="secondary-button"; saveDraft.textContent="Сохранить сведения";
    const back=document.createElement("button"); back.type="button"; back.className="secondary-button"; back.textContent="← К списку фильмов"; back.addEventListener("click",()=>{panel.hidden=true;setMovieCreationFormVisible(true);});
    const next=document.createElement("button"); next.type="button"; next.className="primary-button"; next.textContent="Сохранить и перейти к сценарию →";
    saveCharacterButtons.push(saveDraft,next);
    if(currentUserId){saveDraft.disabled=true;next.disabled=true;}
    const persist=()=>{
      const name=inputs.movieName.value.trim();
      if(!name){status.textContent="Укажите название фильма.";inputs.movieName.focus();return false;}
      const latest=movieRead(); const index=latest.findIndex(item=>item.id===projectId); if(index<0){status.textContent="Фильм не найден.";return false;}
      const current=latest[index]; addMovieVersion(current);
      if(currentUserId&&authSession?.user?.id!==currentUserId){status.textContent="Аккаунт изменился. Обновите проект и повторите попытку.";return false;}
      const selectedBoxes=Array.from(characterChoices.querySelectorAll('input[type="checkbox"]:checked'));
      if(currentUserId&&characterChoices.dataset.loadError!=="true"){
        if(!characterChoicesReady){status.textContent="Подождите, пока загрузится библиотека персонажей.";return false;}
        const characterIds=selectedBoxes.map(input=>input.value);
        const characterNames=selectedBoxes.map(input=>selectedCharacterNames.get(input.value)||input.parentElement?.querySelector("span")?.textContent||"Персонаж");
        current.characterLinks=characterIds.length?{ownerId:currentUserId,characterIds,characterNames}:null;
      }else if(!currentUserId||current.characterLinks?.ownerId!==currentUserId){
        current.characterLinks=null;
      }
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
        let libraryCharacterContext="";
        try{
          if(stage.key==="characters" && latest.characterLinks?.ownerId===authSession?.user?.id){
            if(!window.PWAMovieCharacterContext?.build)throw new Error("Модуль связи с Библиотекой персонажей не загружен. Обновите страницу и повторите попытку.");
            aiStatus.textContent="Проверяю выбранных персонажей в вашей личной библиотеке…";
            const libraryCharacters=await apiRequest("/api/characters?limit=100");
            libraryCharacterContext=window.PWAMovieCharacterContext.build(latest,authSession.user.id,libraryCharacters);
            if(!libraryCharacterContext)throw new Error("Не удалось подтвердить выбранных персонажей. Проверьте аккаунт и привязки проекта.");
          }
        }catch(error){
          aiStatus.textContent="Не удалось проверить персонажей: "+(error?.message||"ошибка API")+". Проверьте подключение и повторите попытку; можно заполнить поля самостоятельно.";
          aiButton.disabled=false;manualButton.disabled=false;aiButton.textContent="✦ Создать с Studio AI";
          return;
        }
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
            "\nПЕРСОНАЖИ ИЗ ЛИЧНОЙ БИБЛИОТЕКИ (ПРОВЕРЕНЫ ДЛЯ ТЕКУЩЕГО АККАУНТА):\n"+(libraryCharacterContext||"Пользователь не связал персонажей из библиотеки с этим фильмом."),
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
    if(stage.key==="characters"){
      const handoffTools=document.createElement("div"); handoffTools.className="movie-stage-ai-tools";
      const handoffSelect=document.createElement("select"); handoffSelect.setAttribute("aria-label","Персонаж для передачи в генератор");
      handoffSelect.style.cssText="min-width:220px;max-width:100%;padding:10px;border-radius:9px;background:#17152a;color:#eee9fa;border:1px solid rgba(166,154,187,.35);";
      handoffSelect.add(new Option("Загрузка выбранных персонажей…",""));
      const handoffButton=document.createElement("button"); handoffButton.type="button"; handoffButton.className="secondary-button"; handoffButton.textContent="Передать в генератор";
      const handoffStatus=document.createElement("p"); handoffStatus.className="movie-stage-feedback"; handoffStatus.setAttribute("role","status"); handoffStatus.style.cssText="flex-basis:100%;margin:4px 0;";
      handoffTools.append(handoffSelect,handoffButton,handoffStatus); aiTools.append(handoffTools);
      const handoffOwner=authSession?.user?.id||null;
      const handoffProject=movieRead().find(item=>item.id===projectId)||project;
      const handoffLinks=handoffProject.characterLinks?.ownerId===handoffOwner?handoffProject.characterLinks:null;
      const selectedIds=Array.isArray(handoffLinks?.characterIds)?[...new Set(handoffLinks.characterIds)].slice(0,20):[];
      handoffButton.disabled=true;
      if(!handoffOwner){handoffSelect.replaceChildren(new Option("Войдите в аккаунт",""));handoffStatus.textContent="Передача доступна только владельцу проекта после входа.";}
      else if(!selectedIds.length){handoffSelect.replaceChildren(new Option("Сначала привяжите персонажа",""));handoffStatus.textContent="Сначала сохраните связь с персонажем из личной Библиотеки.";}
      else{
        apiRequest("/api/characters?limit=100").then(rows=>{
          if(authSession?.user?.id!==handoffOwner)return;
          const available=(Array.isArray(rows)?rows:[]).filter(item=>selectedIds.includes(item.id)&&!item.is_archived);
          handoffSelect.replaceChildren();
          available.forEach(item=>handoffSelect.add(new Option(item.name||"Персонаж",item.id)));
          handoffButton.disabled=!available.length;
          handoffStatus.textContent=available.length?"Выберите одного героя. Его приватные референсы будут проверены сервером; платная генерация не запускается.":"Среди привязанных персонажей нет активных профилей.";
        }).catch(error=>{handoffSelect.replaceChildren(new Option("Библиотека недоступна",""));handoffStatus.textContent="Не удалось загрузить персонажей: "+(error.message||"ошибка");});
      }
      handoffButton.addEventListener("click",async()=>{
        const ownerId=authSession?.user?.id||null, characterId=handoffSelect.value;
        if(!ownerId||ownerId!==handoffOwner||!characterId){handoffStatus.textContent="Аккаунт изменился или персонаж не выбран. Обновите этап.";return;}
        handoffButton.disabled=true;handoffStatus.textContent="Проверяю приватные референсы…";
        try{
          const latest=movieRead().find(item=>item.id===projectId);
          if(!latest||latest.characterLinks?.ownerId!==ownerId||!latest.characterLinks.characterIds?.includes(characterId))throw new Error("Связь персонажа с проектом больше не подтверждена.");
          const refs=await apiRequest("/api/characters/"+encodeURIComponent(characterId)+"/references");
          if(authSession?.user?.id!==ownerId)throw new Error("Аккаунт изменился. Повторите передачу после обновления.");
          const allowed=(Array.isArray(refs)?refs:[]).filter(ref=>/^image\/(png|jpeg|webp|gif)$/i.test(ref.file_type||"")&&typeof ref.asset_id==="string").slice(0,8);
          if(!allowed.length)throw new Error("У выбранного персонажа нет поддерживаемых изображений-референсов. Добавьте PNG, JPEG, WebP или GIF в Библиотеке персонажей.");
          if(!window.PWAMovieGeneratorHandoff?.write({ownerId,projectId:String(projectId),characterId,referenceAssetIds:allowed.map(ref=>ref.asset_id)}))throw new Error("Не удалось сохранить временную передачу. Проверьте поддержку sessionStorage.");
          navigate("create");
          handoffStatus.textContent="✓ Персонаж передан. В генераторе проверьте выбор и параметры; генерация не запускалась.";
        }catch(error){handoffStatus.textContent="Не удалось передать персонажа: "+(error.message||"ошибка");}
        finally{handoffButton.disabled=false;}
      });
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
    const note=document.createElement("p"); note.className="movie-stage-note"; note.textContent="Генерация видео и реальный экспорт пока не подключены.";
    const back=document.createElement("button"); back.type="button"; back.className="secondary-button"; back.textContent="← К списку фильмов"; back.addEventListener("click",()=>{panel.hidden=true;});
    panel.append(head,list,note,back); panel.hidden=false; panel.removeAttribute("data-active-stage");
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
      const linkedCharacters=project.characterLinks;
      if(linkedCharacters&&authSession?.user?.id===linkedCharacters.ownerId&&Array.isArray(linkedCharacters.characterIds)&&linkedCharacters.characterIds.length){
        const heroes=document.createElement("small"); heroes.className="movie-project-characters";
        const names=Array.isArray(linkedCharacters.characterNames)?linkedCharacters.characterNames.filter(Boolean):[];
        heroes.textContent=names.length?"♙ Герои: "+names.join(", "):"♙ Персонажей из библиотеки: "+linkedCharacters.characterIds.length;
        panel.append(heroes);
      }
      const progress=document.createElement("small"); progress.className="movie-project-progress"; progress.textContent=movieProgress(project);
      const date=document.createElement("span"); date.className="movie-project-date"; date.textContent="Изменён: "+movieDate(project.updatedAt||project.createdAt);
      const actions=document.createElement("div"); actions.className="movie-project-actions";
      const makeAction=(label,style,handler)=>{const button=document.createElement("button");button.type="button";button.className=style;button.textContent=label;button.addEventListener("click",handler);return button;};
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
        latest.unshift(clone); if(movieWrite(latest)){activeMovieId=clone.id;renderMovieProjects();$("#movieFeedback").textContent="Копия создана. Оригинальный фильм не изменён.";}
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
          const restore=makeAction("Восстановить эту версию","primary-button",()=>{
            if(!window.confirm("Восстановить версию от "+movieDate(entry.savedAt)+"? Текущая версия будет сохранена в истории перед заменой."))return;
            const latest=movieRead(); const live=latest.find(item=>item.id===project.id); if(!live)return;
            const restored=versions[selectedIndex].data;
            if(!restored || typeof restored!=="object" || Array.isArray(restored)){
              $("#movieFeedback").textContent="Не удалось восстановить эту версию: снимок повреждён.";
              return;
            }
            addMovieVersion(live); const keepVersions=live.versions;
            const restoredProject={...restored,id:live.id,versions:keepVersions,updatedAt:new Date().toISOString()};
            latest[latest.findIndex(item=>item.id===project.id)]=restoredProject;
            const workflowPanel=$("#movieWorkflowPanel");
            const wasWorkbenchVisible=!!workflowPanel&&!workflowPanel.hidden;
            const previousView=workflowPanel?.getAttribute("data-active-stage")||"";
            if(movieWrite(latest)){
              activeMovieId=live.id; editingMovieId=live.id;
              overlay.remove();renderMovieProjects();updateMovieStageCards();
              if(wasWorkbenchVisible){
                if(previousView==="details")openMovieDetailsStage(live.id);
                else if(previousView==="overview"||previousView==="complete"||!previousView)openMovieOverview(live.id);
                else {
                  const stageIndex=movieStages.findIndex(stage=>stage.key===previousView);
                  if(stageIndex>=0)openMovieStage(live.id,stageIndex);
                  else openMovieOverview(live.id);
                }
              }
              $("#movieFeedback").textContent="Предыдущая версия восстановлена вместе со сценами и назначениями персонажей. Рабочая панель обновлена. Текущая версия сохранена в истории.";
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
      const remove=makeAction("🗑 Удалить","danger-button",()=>{
        if(!window.confirm("Удалить фильм «"+(project.name||"Без названия")+"» вместе со всей его историей версий? Это действие нельзя отменить."))return;
        const latest=movieRead().filter(item=>item.id!==project.id);
        const deletedIds=readMovieTombstones();
        if(isUuid(project.id) && !deletedIds.includes(project.id)) writeMovieTombstones([...deletedIds,project.id]);
        if(movieWrite(latest)){if(activeMovieId===project.id)activeMovieId=latest[0]?.id||null;renderMovieProjects();const workflow=$("#movieWorkflowPanel");if(workflow)workflow.hidden=true;$("#movieFeedback").textContent=authSession?.user?"Проект удалён. Удаление отправлено в облако.":"Проект удалён с этого устройства.";}
      });
      const allStagesDone=movieStages.every(stage=>(project.completedSteps||[]).includes(stage.key));
      const stageButton=makeAction((allStagesDone?"Открыть готовый проект":"Продолжить работу")+" · "+movieProgress(project), "primary-button",()=>{
        activeMovieId=project.id;
        if(allStagesDone){openMovieOverview(project.id);return;}
        const next=movieStages.findIndex(stage=>!(project.completedSteps||[]).includes(stage.key));
        openMovieStage(project.id,next<0?0:next);
      });
      actions.append(rename,edit,editDetails,copy,version,remove,stageButton); panel.append(idea,progress,date,actions);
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
      Object.assign(savedProject,{name,idea:$("#movieIdea").value.trim(),genre:$("#movieGenre").value,seriesNumber:$("#movieSeriesNumber").value?Number($("#movieSeriesNumber").value):null,versionLabel:$("#movieVersionLabel").value.trim(),duration:Number($("#movieDuration").value),frame:$("#movieFrame").value,characterLinks:window.PWAMovieCharacterSelection||savedProject.characterLinks||null,updatedAt:now});
      if(ideaChanged){savedProject.completedSteps=[];savedProject.workflowStep=0;}
      projects[existingIndex]=savedProject;
    }else{
      savedProject={id:movieId(),name,idea:$("#movieIdea").value.trim(),genre:$("#movieGenre").value,seriesNumber:$("#movieSeriesNumber").value?Number($("#movieSeriesNumber").value):null,versionLabel:$("#movieVersionLabel").value.trim(),duration:Number($("#movieDuration").value),frame:$("#movieFrame").value,characterLinks:window.PWAMovieCharacterSelection||null,createdAt:now,updatedAt:now,...(!authSession?.user?{guestExpiresAt:new Date(Date.now()+24*60*60*1000).toISOString()}:{}),workflowStep:0,completedSteps:[],story:"",storyboard:"",characters:"",voices:"",edit:"",versions:[]};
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
    const archived=authSession?.user?[]:readGuestArchive();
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
          const restored={...project,guestExpiresAt:new Date(Date.now()+24*60*60*1000).toISOString(),updatedAt:new Date().toISOString()};const nextArchive=readGuestArchive().filter(item=>item.id!==project.id);
          if(!writeGuestArchive(nextArchive))return;
          if(!movieWrite([restored,...current])){writeGuestArchive([...nextArchive,project]);return;}
          renderGuestSpace();renderMovieProjects();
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
        const valid=imported.filter(item=>item&&typeof item==="object"&&!Array.isArray(item));
        if(!valid.length)throw new Error("В файле нет проектов для импорта.");
        const current=movieRead();
        const now=new Date().toISOString();
        const used=new Set(current.map(item=>item.id));
        const restored=valid.map(item=>{
          const copy={...item};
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
          copy.completedSteps=Array.isArray(copy.completedSteps)?copy.completedSteps.filter(key=>movieStages.some(stage=>stage.key===key)):[];
          copy.versions=Array.isArray(copy.versions)?copy.versions.slice(0,20):[];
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
    const projects=movieRead(); const archivedProjects=readGuestArchive();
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
