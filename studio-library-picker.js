(() => {
  "use strict";
  const root = document.getElementById("editorAssetList");
  if (!root || !window.PWAStudioWorkspaceBridge) return;
  const config = window.PWA_SUPABASE_CONFIG || {};
  const apiBase = () => (localStorage.getItem("pwa-studio-api-url") || "https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/, "");
  const MAX_BYTES = 50 * 1024 * 1024;
  let client = null, session = null, generation = 0, controller = null, modal = null, activeTab = "media";
  const style = document.createElement("style");
  style.textContent = `
    .studio-library-open{width:100%;margin-top:8px}
    .studio-library-dialog{position:fixed;inset:0;z-index:10050;background:rgba(8,12,24,.72);display:grid;place-items:center;padding:14px}
    .studio-library-panel{width:min(720px,100%);max-height:min(82vh,760px);overflow:auto;background:var(--panel,#fff);color:var(--text,#182033);border:1px solid var(--border,#dce1eb);border-radius:18px;padding:16px;box-shadow:0 24px 80px #0005}
    .studio-library-head,.studio-library-tabs,.studio-library-row{display:flex;align-items:center;justify-content:space-between;gap:10px}
    .studio-library-head h3{margin:0}.studio-library-tabs{justify-content:flex-start;margin:14px 0}
    .studio-library-tabs button[aria-pressed=true]{font-weight:700;outline:2px solid var(--accent,#7764d8)}
    .studio-library-list{display:grid;gap:8px}
    .studio-library-row{padding:10px;border:1px solid var(--border,#dce1eb);border-radius:12px;text-align:left}
    .studio-library-row>div{min-width:0;display:grid;gap:4px}.studio-library-row small{opacity:.75;overflow-wrap:anywhere}
    .studio-library-status{padding:12px 0;white-space:pre-wrap}
    @media(max-width:560px){.studio-library-dialog{padding:6px}.studio-library-panel{padding:12px;border-radius:14px}.studio-library-row{align-items:flex-start;flex-direction:column}.studio-library-row button{width:100%}}
  `;
  document.head.append(style);
  const button = document.createElement("button");
  button.type = "button"; button.className = "secondary-button studio-library-open";
  button.textContent = "▧ Добавить из библиотеки";
  const importBox = root.parentElement;
  importBox?.append(button);
  const sameAccount = (a,b) => Boolean(a?.user?.id && b?.user?.id && a.user.id === b.user.id);
  const authHeaders = () => {
    if (!session?.access_token) throw new Error("Войдите в аккаунт, чтобы открыть приватную библиотеку.");
    return { Authorization: "Bearer " + session.access_token };
  };
  const request = async (path, options = {}, expected = session, token = generation) => {
    const response = await fetch(apiBase() + path, { ...options, headers: { ...authHeaders(), ...(options.headers || {}) }, signal: controller?.signal });
    if (token !== generation || !sameAccount(expected, session)) throw new DOMException("Сессия изменилась.", "AbortError");
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || "Не удалось получить материал (" + response.status + ").");
    }
    return response;
  };
  const close = () => { if (modal) modal.remove(); modal = null; };
  const status = (message) => { const node = modal?.querySelector(".studio-library-status"); if (node) node.textContent = message; };
  const node = (tag, text, cls) => { const el=document.createElement(tag); if(text!==undefined)el.textContent=text; if(cls)el.className=cls; return el; };
  const open = () => {
    if (!session?.access_token) { window.alert("Сначала войдите в аккаунт PWA Studio."); return; }
    close();
    modal=node("div",undefined,"studio-library-dialog");
    modal.setAttribute("role","presentation");
    const panel=node("section",undefined,"studio-library-panel");panel.setAttribute("role","dialog");panel.setAttribute("aria-modal","true");panel.setAttribute("aria-labelledby","studioLibraryTitle");
    const head=node("div",undefined,"studio-library-head"),title=node("h3","Добавить в проект");title.id="studioLibraryTitle";
    const closeButton=node("button","Закрыть","secondary-button");closeButton.type="button";closeButton.addEventListener("click",close);head.append(title,closeButton);
    const tabs=node("div",undefined,"studio-library-tabs");
    const mediaTab=node("button","Медиатека","secondary-button"),charactersTab=node("button","Персонажи","secondary-button");
    mediaTab.type=charactersTab.type="button";
    mediaTab.setAttribute("aria-pressed",String(activeTab==="media"));charactersTab.setAttribute("aria-pressed",String(activeTab==="characters"));
    mediaTab.addEventListener("click",()=>{activeTab="media";renderTab()});charactersTab.addEventListener("click",()=>{activeTab="characters";renderTab()});tabs.append(mediaTab,charactersTab);
    const info=node("p","Медиа импортируется в локальное хранилище редактора по вашему выбору. Персонаж прикрепляется к проекту как контекст, а не как клип.","studio-library-status");
    const list=node("div",undefined,"studio-library-list");
    panel.append(head,tabs,info,list);modal.append(panel);
    modal.addEventListener("click",event=>{if(event.target===modal)close()});
    document.addEventListener("keydown",onEscape,{once:false});document.body.append(modal);
    renderTab();
  };
  const onEscape=event=>{if(event.key==="Escape"&&modal){close();document.removeEventListener("keydown",onEscape)}};
  async function renderTab(){
    if(!modal)return;
    const list=modal.querySelector(".studio-library-list");
    list.replaceChildren(node("p","Загружаем библиотеку…"));
    modal.querySelectorAll(".studio-library-tabs button").forEach((b,i)=>b.setAttribute("aria-pressed",String((i===0?"media":"characters")===activeTab)));
    const expected=session,token=generation;
    try{
      const data=activeTab==="media"
        ? await (await request("/api/media?limit=100&offset=0&filter=all&sort=newest",{},expected,token)).json()
        : await (await request("/api/characters?limit=100",{},expected,token)).json();
      if(!modal||token!==generation||!sameAccount(expected,session))return;
      const items=Array.isArray(data)?data:(Array.isArray(data.items)?data.items:[]);
      list.replaceChildren();
      if(!items.length){list.append(node("p",activeTab==="media"?"В медиатеке пока нет материалов.":"В библиотеке пока нет персонажей."));return}
      items.forEach(item=>{
        const row=node("div",undefined,"studio-library-row"),copy=node("div");
        const name=node("b",item.file_name||item.name||"Без названия");
        const meta=item.file_type|| (item.is_archived?"В архиве":"Персонаж");
        copy.append(name,node("small",String(meta)+(item.is_archived?" · архив":"")));
        const action=node("button",activeTab==="media"?"Импортировать":"Прикрепить к проекту","primary-button");action.type="button";
        action.addEventListener("click",()=>activeTab==="media"?importMedia(item,action,expected,token):attachCharacter(item,action));
        row.append(copy,action);list.append(row);
      });
    }catch(error){if(error?.name!=="AbortError"&&modal)status(error.message||"Не удалось открыть библиотеку.");}
  }
  async function importMedia(item,action,expected,token){
    const mime=String(item.file_type||"").toLowerCase();
    if(!/^(image|audio|video)\//.test(mime)){status("Этот тип материала пока не поддерживается редактором.");return}
    if(Number(item.size_bytes||item.metadata?.size_bytes)>MAX_BYTES){status("Файл больше 50 МБ. Для безопасного импорта выберите материал меньшего размера.");return}
    action.disabled=true;action.textContent="Получаем файл…";
    try{
      const response=await request("/api/media/"+encodeURIComponent(item.id)+"/preview",{headers:{Accept:mime}},expected,token);
      const blob=await response.blob();
      if(!blob.size||blob.size>MAX_BYTES)throw new Error("Файл пустой или превышает ограничение 50 МБ.");
      const file=new File([blob],String(item.file_name||"library-media"),{type:blob.type||mime,lastModified:Date.now()});
      const result=await window.PWAStudioWorkspaceBridge.importLibraryAsset(item,file,expected.user.id);
      status(result.duplicate?"Этот материал уже добавлен в текущий проект.":"Материал добавлен в локальные материалы проекта. Вы можете отдельно добавить его в монтаж.");
      action.textContent=result.duplicate?"Уже добавлен":"Добавлено";
    }catch(error){if(error?.name!=="AbortError")status(error.message||"Не удалось импортировать файл.");action.disabled=false;action.textContent="Повторить"}
  }
  function attachCharacter(item,action){
    try{
      const result=window.PWAStudioWorkspaceBridge.attachCharacter(item);
      status(result.duplicate?"Этот персонаж уже прикреплён к проекту.":"Персонаж прикреплён к локальному проекту.");
      action.disabled=true;action.textContent="Прикреплён";
    }catch(error){status(error.message||"Не удалось прикрепить персонажа.")}
  }
  button.addEventListener("click",open);
  if(window.supabase&&config.url&&config.publishableKey){
    client=window.supabase.createClient(config.url,config.publishableKey);
    client.auth.getSession().then(({data})=>{session=data?.session||null}).catch(()=>{session=null});
    client.auth.onAuthStateChange((_event,next)=>{
      if(sameAccount(session,next)){session=next;return}
      generation++;controller?.abort();controller=new AbortController();session=next||null;
      if(modal){close();status("Сессия изменилась. Откройте библиотеку снова.")}
    });
  }
  controller=new AbortController();
  window.PWAStudioLibraryPicker=Object.freeze({open,close});
})();