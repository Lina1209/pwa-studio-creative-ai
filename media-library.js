(() => {
  const root = document.getElementById("mediaLibraryApp");
  if (!root) return;
  const $ = (selector, scope = root) => scope.querySelector(selector);
  const grid = $("#mediaLibraryGrid");
  const status = $("#mediaLibraryStatus");
  const input = $("#mediaUploadInput");
  const loadMore = $("#mediaLoadMore");
  const detail = $("#mediaDetailPanel");
  const apiBase = () => (localStorage.getItem("pwa-studio-api-url") || "https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/, "");
  const config = window.PWA_SUPABASE_CONFIG || {};
  const client = window.supabase && config.url && config.publishableKey
    ? window.supabase.createClient(config.url, config.publishableKey)
    : null;
  const state = {session:null, items:[], offset:0, limit:100, filter:"all", query:"", sort:"newest", view:"grid", current:null, previewUrl:null, busy:false, hasMore:false, loadGeneration:0, detailGeneration:0, uploadControllers:new Set(), privateRequestControllers:new Set(), loadIdleWaiters:new Set()};
  const say = (message, error=false) => { status.textContent = message; status.dataset.state = error ? "error" : "info"; };
  const sameAccount = (a,b) => Boolean(a?.user?.id && b?.user?.id && a.user.id === b.user.id);
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const humanSize = value => {
    const n = Number(value);
    if (!Number.isFinite(n) || n < 0) return "Размер не указан";
    if (n < 1024) return n + " Б";
    if (n < 1024*1024) return (n/1024).toFixed(1) + " КБ";
    return (n/1024/1024).toFixed(1) + " МБ";
  };
  const typeOf = item => {
    const type = String(item.file_type || "").toLowerCase();
    if (type.startsWith("image/")) return "image";
    if (type.startsWith("video/")) return "video";
    if (type.startsWith("audio/")) return "audio";
    return "other";
  };
  const typeLabel = type => ({image:"Изображение",video:"Видео",audio:"Аудио",other:"Файл"}[type] || "Файл");
  const dateLabel = value => {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "Дата не указана" : date.toLocaleDateString("ru-RU",{day:"numeric",month:"short",year:"numeric"});
  };
  const metadata = item => item?.metadata && typeof item.metadata === "object" ? item.metadata : {};
  const categoryFor = item => metadata(item).category || typeOf(item);
  const previewEndpoint = id => apiBase() + "/api/media/" + encodeURIComponent(id) + "/preview";
  const request = async (path, options={}, session=state.session) => {
    if (!session?.access_token) throw new Error("Войдите в аккаунт, чтобы открыть приватную медиатеку.");
    const headers = new Headers(options.headers || {});
    headers.set("Authorization", "Bearer " + session.access_token);
    const response = await fetch(apiBase() + path, {...options, headers});
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || "Ошибка медиатеки (" + response.status + ").");
    }
    return response;
  };
  const visibleItems = () => {
    let rows = state.items.filter(item => {
      const meta = metadata(item), type = typeOf(item);
      if (state.filter === "favorite" && !meta.is_favorite) return false;
      if (state.filter === "archived" && !meta.is_archived) return false;
      if (state.filter !== "trash" && !["favorite","archived"].includes(state.filter) && meta.is_archived) return false;
      if (["image","video","audio"].includes(state.filter) && type !== state.filter) return false;
      if (state.filter.startsWith("video:") && (type !== "video" || categoryFor(item) !== state.filter.split(":")[1])) return false;
      if (state.query) {
        const haystack = [item.file_name, meta.description, meta.category, meta.collection, ...(Array.isArray(meta.tags)?meta.tags:[])].join(" ").toLowerCase();
        if (!haystack.includes(state.query)) return false;
      }
      return true;
    });
    rows.sort((a,b) => state.sort === "oldest"
      ? new Date(a.created_at)-new Date(b.created_at)
      : state.sort === "name" ? String(a.file_name).localeCompare(String(b.file_name),"ru")
      : new Date(b.created_at)-new Date(a.created_at));
    return rows;
  };
  const updateStats = () => {
    const active = state.items.filter(item => !metadata(item).is_archived);
    $("#mediaStatTotal").textContent = active.length;
    $("#mediaStatVideo").textContent = active.filter(item=>typeOf(item)==="video").length;
    $("#mediaStatAudio").textContent = active.filter(item=>typeOf(item)==="audio").length;
    $("#mediaStatImage").textContent = active.filter(item=>typeOf(item)==="image").length;
  };
  const cardMarkup = item => {
    const type = typeOf(item), meta = metadata(item);
    const icon = {image:"▧",video:"▶",audio:"♫",other:"◈"}[type];
    const tags = Array.isArray(meta.tags) ? meta.tags.slice(0,3).map(tag=>'<span>'+escapeHtml(tag)+'</span>').join("") : "";
    return '<button class="media-asset-card" type="button" data-media-open="'+escapeHtml(item.id)+'">'+
      '<span class="media-asset-art media-art-'+type+'"><i>'+icon+'</i><small>'+typeLabel(type)+'</small></span>'+
      '<span class="media-asset-card-body"><b>'+escapeHtml(item.file_name || "Без названия")+'</b>'+
      '<small>'+dateLabel(item.created_at)+' · '+humanSize(meta.size_bytes)+'</small>'+
      '<span class="media-asset-tags">'+tags+'</span></span>'+
      '<span class="media-asset-card-mark">'+(meta.is_favorite?"★":"")+'</span></button>';
  };
  const render = () => {
    const rows = visibleItems();
    grid.classList.toggle("is-list",state.view==="list");
    grid.innerHTML = rows.length ? rows.map(cardMarkup).join("") :
      '<div class="media-library-empty"><span>✧</span><b>'+(state.items.length?"Ничего не найдено":"Медиатека пока пуста")+'</b><small>'+(state.items.length?"Измените поиск или выберите другой фильтр.":"Добавьте первый файл или сохраните запись голоса — она появится здесь.")+'</small><label class="primary-button" for="mediaUploadInput">Добавить первый файл</label></div>';
    loadMore.hidden = !state.hasMore;
    updateStats();
  };
  const load = async (append=false) => {
    if (state.busy) return false;
    const generation = state.loadGeneration;
    const session = state.session;
    if (!session?.access_token) return false;
    state.busy = true;
    if (!append) {
      state.offset=0;
      state.hasMore=false;
      if (!state.items.length) grid.innerHTML='<div class="media-library-loading"><span>✦</span><b>Загружаем материалы</b><small>Получаем список ваших файлов.</small></div>';
      else say("Обновляем список материалов…");
    }
    try {
      const params = new URLSearchParams({limit:String(state.limit),offset:String(state.offset),filter:state.filter,sort:state.sort});
      if(state.query)params.set("q",state.query);
      const response = await request("/api/media?"+params.toString(),{},session);
      const data = await response.json();
      if (generation !== state.loadGeneration || !sameAccount(session,state.session)) return false;
      const items = Array.isArray(data.items) ? data.items : [];
      state.items = append ? [...state.items,...items] : items;
      state.offset += items.length;
      state.hasMore = items.length === state.limit;
      say(state.items.length ? "Загружено материалов: "+state.items.length+". Только ваши приватные файлы." : "Каталог готов. Добавьте первый материал.");
      render();
      return true;
    } catch(error) {
      if (generation !== state.loadGeneration || !sameAccount(session,state.session)) return false;
      say(error.message || "Не удалось загрузить медиатеку.",true);
      if (state.items.length) render();
      else {
        grid.innerHTML='<div class="media-library-empty"><span>!</span><b>Не удалось открыть каталог</b><small>'+escapeHtml(error.message)+'</small><button type="button" class="secondary-button" id="mediaRetry">Повторить</button></div>';
        $("#mediaRetry")?.addEventListener("click",()=>load(false));
      }
      return false;
    } finally {
      if (generation === state.loadGeneration) {
        state.busy=false;
        const waiters=[...state.loadIdleWaiters];
        state.loadIdleWaiters.clear();
        waiters.forEach(resolve=>resolve());
      }
    }
  };
  const waitForLoadIdle = () => state.busy
    ? new Promise(resolve => state.loadIdleWaiters.add(resolve))
    : Promise.resolve();
  const refreshAfterUpload = async (generation, session) => {
    let refreshed = await load(false);
    if (!refreshed && state.busy) {
      await waitForLoadIdle();
      if (generation === state.loadGeneration && sameAccount(session,state.session)) {
        refreshed = await load(false);
      }
    }
    return refreshed;
  };
  const normalizeFile = file => {
    let mime = String(file.type || "").split(";")[0].toLowerCase();
    const aliases = {"audio/x-wav":"audio/wav","audio/wave":"audio/wav","audio/mp3":"audio/mpeg","audio/x-m4a":"audio/mp4","video/quicktime":"video/quicktime"};
    mime = aliases[mime] || mime;
    const allowed = ["image/jpeg","image/png","image/webp","image/gif","audio/mpeg","audio/mp4","audio/wav","audio/ogg","audio/webm","video/mp4","video/webm","video/quicktime"];
    if (!allowed.includes(mime)) throw new Error("Формат «"+(file.type||"неизвестен")+"» пока не поддерживается. Используйте JPG, PNG, WEBP, GIF, MP3, M4A, WAV, OGG, WebM, MP4 или MOV.");
    if (file.size > 50*1024*1024) throw new Error("Файл больше 50 МБ. Выберите файл меньшего размера.");
    return mime === file.type ? file : new File([file],file.name,{type:mime,lastModified:file.lastModified});
  };
  const makeIdempotencyKey = async (file, projectId=null) => {
    // Android document providers can return different images with identical
    // names, sizes and timestamps. Include the actual bytes so the backend
    // cannot treat a newly selected file as a replay of an older upload.
    const identity = [file.name || "upload",file.size,file.lastModified || 0,file.type || "",projectId || ""].join("|");
    const content = new Uint8Array(await file.arrayBuffer());
    const prefix = new TextEncoder().encode(identity + "|");
    const bytes = new Uint8Array(prefix.length + content.length);
    bytes.set(prefix);
    bytes.set(content,prefix.length);
    if (crypto.subtle?.digest) {
      const digest = await crypto.subtle.digest("SHA-256",bytes);
      return "media-" + [...new Uint8Array(digest)].map(byte=>byte.toString(16).padStart(2,"0")).join("");
    }
    let hash=2166136261;
    for(let i=0;i<bytes.length;i++){hash^=bytes[i];hash=Math.imul(hash,16777619);}
    return "media-" + (hash>>>0).toString(16) + "-" + file.size;
  };
  const uploadFile = async (rawFile, extra={}) => {
    const file = normalizeFile(rawFile);
    const session = state.session;
    const generation = state.loadGeneration;
    if (!session?.access_token) throw new Error("Войдите в аккаунт, чтобы загружать материалы.");
    const controller = new AbortController();
    state.uploadControllers.add(controller);
    try {
      const form = new FormData();
      form.append("file",file,file.name || "media-upload");
      say("Подготавливаем «"+file.name+"» к загрузке…");
      const idempotencyKey = await makeIdempotencyKey(file, extra.projectId || null);
      if (generation !== state.loadGeneration || !sameAccount(session,state.session)) {
        throw new DOMException("Account changed during media upload.","AbortError");
      }
      say("Загружаем «"+file.name+"» в вашу приватную медиатеку…");
      const uploadUrl = "/api/media/upload" + (extra.projectId ? "?project_id=" + encodeURIComponent(extra.projectId) : "");
      const activeSession = state.session;
      const response = await request(uploadUrl,{
        method:"POST",headers:{"Idempotency-Key":idempotencyKey},body:form,signal:controller.signal
      },activeSession);
      const item = await response.json();
      if (generation !== state.loadGeneration || !sameAccount(session,state.session)) {
        throw new DOMException("Account changed during media upload.","AbortError");
      }
      if (extra.category) {
        try {
          const updated=await request("/api/media/"+encodeURIComponent(item.id),{
            method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({category:extra.category}),signal:controller.signal
          },state.session);
          Object.assign(item,await updated.json());
        } catch (error) {
          if (error?.name === "AbortError" || generation !== state.loadGeneration || !sameAccount(session,state.session)) throw error;
        }
      }
      if (generation !== state.loadGeneration || !sameAccount(session,state.session)) {
        throw new DOMException("Account changed during media upload.","AbortError");
      }
      const refreshed=await refreshAfterUpload(generation,state.session);
      if (generation === state.loadGeneration && sameAccount(session,state.session)) {
        say(refreshed
          ? "Файл «"+file.name+"» сохранён в медиатеке."
          : "Файл «"+file.name+"» сохранён, но каталог не удалось обновить. Нажмите «Повторить».",!refreshed);
      }
      return item;
    } finally {
      state.uploadControllers.delete(controller);
    }
  };
  const uploadBlob = async (blob,name,category="voice",projectId=null) => {
    const mime = String(blob.type || "audio/webm").split(";")[0];
    const file = new File([blob],name || ("voice-recording-"+new Date().toISOString().replace(/[:.]/g,"-")+".webm"),{type:mime,lastModified:0});
    const safeProjectId = typeof projectId === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(projectId) ? projectId : null;
    const item = await uploadFile(file,{category,projectId:safeProjectId});
    return item;
  };
  const revokePreview = () => { if(state.previewUrl){URL.revokeObjectURL(state.previewUrl);state.previewUrl=null;} };
  const closeDetail = () => { state.detailGeneration += 1; detail.hidden=true; state.privateRequestControllers.forEach(controller => controller.abort()); state.privateRequestControllers.clear(); revokePreview(); state.current=null; };
  const showDetail = async item => {
    const generation = ++state.detailGeneration;
    const session = state.session;
    state.current=item; detail.hidden=false;
    $("#mediaDetailTitle").textContent=item.file_name || "Материал";
    $("#mediaDetailFacts").textContent=typeLabel(typeOf(item))+" · "+humanSize(metadata(item).size_bytes)+" · "+dateLabel(item.created_at);
    $("#mediaEditName").value=item.file_name || "";
    $("#mediaEditCategory").value=categoryFor(item);
    $("#mediaEditCollection").value=metadata(item).collection || "";
    $("#mediaEditTags").value=Array.isArray(metadata(item).tags)?metadata(item).tags.join(", "):"";
    $("#mediaEditDescription").value=metadata(item).description || "";
    $("#mediaFavoriteToggle").textContent=metadata(item).is_favorite?"★ В избранном":"☆ В избранное";
    $("#mediaArchiveToggle").textContent=metadata(item).is_archived?"Вернуть из архива":"В архив";
    $("#mediaTrashToggle").textContent=state.filter==="trash"?"Восстановить из корзины":"В корзину";
    $("#mediaTrashToggle").dataset.restore=String(state.filter==="trash");
    const isTrashView=state.filter==="trash";
    $("#mediaArchiveToggle").disabled=isTrashView;
    $("#mediaDownload").disabled=isTrashView;
    $("#mediaUseInAudio").disabled=isTrashView;
    $("#mediaMetadataSave").disabled=isTrashView;
    $("#mediaFavoriteToggle").disabled=isTrashView;
    $("#mediaDetailStatus").textContent=isTrashView?"Материал находится в корзине. Восстановите его, чтобы открыть или использовать.":"Загружаем безопасный предпросмотр…";
    $("#mediaUseInAudio").textContent=typeOf(item)==="audio"?"Открыть в аудиостудии":typeOf(item)==="video"?"Открыть в видеоредакторе":"Использовать в проекте";
    $("#mediaDetailPreview").replaceChildren();
    revokePreview();
    if(isTrashView)return;
    try {
      const response=await request("/api/media/"+encodeURIComponent(item.id)+"/preview",{},session);
      const blob=await response.blob();
      if (generation !== state.detailGeneration || !sameAccount(session,state.session) || state.current?.id !== item.id) return;
      state.previewUrl=URL.createObjectURL(blob);
      let el;
      if(typeOf(item)==="image"){el=document.createElement("img");el.alt=item.file_name||"Предпросмотр изображения";}
      else if(typeOf(item)==="video"){el=document.createElement("video");el.controls=true;el.playsInline=true;}
      else if(typeOf(item)==="audio"){el=document.createElement("audio");el.controls=true;}
      else {el=document.createElement("p");el.textContent="Предпросмотр для этого типа файла недоступен.";}
      if(typeOf(item)!=="other")el.src=state.previewUrl;
      $("#mediaDetailPreview").append(el);
      $("#mediaDetailStatus").textContent="Приватный предпросмотр готов.";
    } catch(error){
      if (generation === state.detailGeneration && sameAccount(session,state.session) && state.current?.id === item.id) {
        $("#mediaDetailStatus").textContent="Предпросмотр недоступен: "+error.message;
      }
    }
  };
  const patchCurrent = async patch => {
    const current=state.current;
    const session=state.session;
    const generation=state.loadGeneration;
    const detailGeneration=state.detailGeneration;
    if(!current || !session?.access_token) return null;
    const controller=new AbortController();
    state.privateRequestControllers.add(controller);
    try {
      const response=await request("/api/media/"+encodeURIComponent(current.id),{
        method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify(patch),signal:controller.signal
      },session);
      const updated=await response.json();
      if(generation!==state.loadGeneration || session!==state.session || detailGeneration!==state.detailGeneration || state.current?.id!==current.id) return null;
      state.items=state.items.map(item=>item.id===updated.id?updated:item);
      state.current=updated; updateStats(); render();
      return updated;
    } finally {
      state.privateRequestControllers.delete(controller);
    }
  };
  input?.addEventListener("change",async()=>{
    const files=[...(input.files||[])]; input.value="";
    if(!files.length)return;
    for(let i=0;i<files.length;i++){
      try{await uploadFile(files[i]);}
      catch(error){if(error?.name!=="AbortError")say("Не удалось загрузить «"+files[i].name+"»: "+error.message,true);break;}
    }
  });
  let searchTimer=null;
  $("#mediaSearch").addEventListener("input",event=>{
    state.query=event.target.value.trim().toLowerCase();
    clearTimeout(searchTimer);
    searchTimer=setTimeout(()=>load(false),300);
  });
  $("#mediaSort").addEventListener("change",event=>{state.sort=event.target.value;load(false);});
  root.querySelectorAll("[data-media-filter]").forEach(button=>button.addEventListener("click",()=>{
    state.filter=button.dataset.mediaFilter;
    root.querySelectorAll("[data-media-filter]").forEach(item=>{const active=item===button;item.classList.toggle("active",active);item.setAttribute("aria-pressed",String(active));});
    load(false);
  }));
  root.querySelectorAll("[data-media-view]").forEach(button=>button.addEventListener("click",()=>{
    state.view=button.dataset.mediaView;
    root.querySelectorAll("[data-media-view]").forEach(item=>{const active=item===button;item.classList.toggle("active",active);item.setAttribute("aria-pressed",String(active));});
    render();
  }));
  grid.addEventListener("click",event=>{
    const button=event.target.closest("[data-media-open]");
    if(!button)return;
    const item=state.items.find(row=>row.id===button.dataset.mediaOpen);
    if(item)showDetail(item);
  });
  loadMore.addEventListener("click",()=>load(true));
  detail.addEventListener("click",event=>{if(event.target.closest("[data-media-close]"))closeDetail();});
  $("#mediaMetadataForm").addEventListener("submit",async event=>{
    event.preventDefault();const button=$("#mediaMetadataSave");button.disabled=true;
    try{
      const updated=await patchCurrent({
        file_name:$("#mediaEditName").value,
        category:$("#mediaEditCategory").value,
        collection:$("#mediaEditCollection").value,
        tags:$("#mediaEditTags").value.split(",").map(s=>s.trim()).filter(Boolean),
        description:$("#mediaEditDescription").value
      });
      if(!updated)return;
      $("#mediaDetailTitle").textContent=updated.file_name;$("#mediaDetailStatus").textContent="Изменения сохранены.";
    }catch(error){$("#mediaDetailStatus").textContent=error.message;}
    finally{button.disabled=false;}
  });
  $("#mediaFavoriteToggle").addEventListener("click",async()=>{
    const current=state.current;if(!current)return;
    try{const updated=await patchCurrent({is_favorite:!metadata(current).is_favorite});if(!updated)return;$("#mediaFavoriteToggle").textContent=updated.metadata.is_favorite?"★ В избранном":"☆ В избранное";}
    catch(error){if(error?.name!=="AbortError" && !detail.hidden)$("#mediaDetailStatus").textContent=error.message;}
  });
  $("#mediaArchiveToggle").addEventListener("click",async()=>{
    const current=state.current;if(!current)return;
    const next=!metadata(current).is_archived;
    if(next&&!window.confirm("Переместить материал в архив? Оригинал останется сохранённым."))return;
    try{const updated=await patchCurrent({is_archived:next});if(!updated)return;$("#mediaArchiveToggle").textContent=next?"Вернуть из архива":"В архив";$("#mediaDetailStatus").textContent=next?"Материал в архиве.":"Материал восстановлен.";}
    catch(error){if(error?.name!=="AbortError" && !detail.hidden)$("#mediaDetailStatus").textContent=error.message;}
  });
  $("#mediaTrashToggle").addEventListener("click",async()=>{
    const current=state.current,session=state.session,generation=state.loadGeneration,detailGeneration=state.detailGeneration;
    if(!current || !session?.access_token)return;
    const restore=$("#mediaTrashToggle").dataset.restore==="true";
    const prompt=restore?"Восстановить материал из корзины?":"Переместить материал в корзину? Файл не будет удалён окончательно.";
    if(!window.confirm(prompt))return;
    const controller=new AbortController();state.privateRequestControllers.add(controller);
    try{
      await request("/api/media/"+encodeURIComponent(current.id)+(restore?"/restore":"/trash"),{method:"POST",signal:controller.signal},session);
      if(generation!==state.loadGeneration || session!==state.session || detailGeneration!==state.detailGeneration || state.current?.id!==current.id)return;
      closeDetail();
      await load(false);
      if(generation===state.loadGeneration && session===state.session)say(restore?"Материал восстановлен.":"Материал перемещён в корзину. Оригинал сохранён.");
    }catch(error){if(error?.name!=="AbortError" && generation===state.loadGeneration && session===state.session && !detail.hidden)$("#mediaDetailStatus").textContent=error.message;}
    finally{state.privateRequestControllers.delete(controller);}
  });
  $("#mediaDownload").addEventListener("click",async()=>{
    const current=state.current,session=state.session,generation=state.loadGeneration,detailGeneration=state.detailGeneration;
    if(!current || !session?.access_token)return;
    const controller=new AbortController();state.privateRequestControllers.add(controller);
    try{
      const response=await request("/api/media/"+encodeURIComponent(current.id)+"/download",{method:"POST",signal:controller.signal},session);
      const blob=await response.blob();
      if(generation!==state.loadGeneration || session!==state.session || detailGeneration!==state.detailGeneration || state.current?.id!==current.id)return;
      const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download=current.file_name||"media";a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
      $("#mediaDetailStatus").textContent="Скачивание подготовлено.";
    }catch(error){if(error?.name!=="AbortError" && !detail.hidden)$("#mediaDetailStatus").textContent=error.message;}
    finally{state.privateRequestControllers.delete(controller);}
  });
  $("#mediaUseInAudio").addEventListener("click",async()=>{
    const item=state.current;
    const type=typeOf(item);
    if(type==="audio"){
      const session=state.session;
      const previewUrl=state.previewUrl;
      if(!item || !previewUrl || !session?.access_token){
        $("#mediaDetailStatus").textContent="Сначала дождитесь загрузки предпросмотра аудио.";
        return;
      }
      const button=$("#mediaUseInAudio");
      button.disabled=true;
      $("#mediaDetailStatus").textContent="Передаём аудио в Аудиостудию…";
      try{
        const response=await fetch(previewUrl);
        if(!response.ok)throw new Error("Не удалось прочитать предпросмотр аудио.");
        const blob=await response.blob();
        if(session!==state.session || state.current?.id!==item.id) return;
        const name=item.file_name || "Аудиозапись из медиатеки";
        closeDetail();
        document.querySelector('[data-view="voice"]')?.click();
        setTimeout(()=>{
          try{
            if(!window.PWAStudioAudioLab?.loadMediaBlob)throw new Error("Аудиостудия ещё загружается. Повторите попытку.");
            window.PWAStudioAudioLab.loadMediaBlob(blob,name);
          }catch(error){
            say(error.message || "Не удалось открыть аудио в Аудиостудии.",true);
          }
        },120);
      }catch(error){
        if(!detail.hidden)$("#mediaDetailStatus").textContent=error.message || "Не удалось передать аудио.";
      }finally{
        button.disabled=false;
      }
      return;
    }
    closeDetail();
    if(type==="video"){document.querySelector('[data-view="editor"]')?.click();}
    else if(type==="image"){document.querySelector('[data-view="characters"]')?.click();}
  });
  document.addEventListener("keydown",event=>{
    if((event.metaKey||event.ctrlKey)&&event.key.toLowerCase()==="k"&&document.getElementById("view-library")?.classList.contains("active")){event.preventDefault();$("#mediaSearch").focus();}
    if(event.key==="Escape"&&!detail.hidden)closeDetail();
  });
  window.PWAStudioMediaLibrary={uploadBlob,refresh:()=>load(false)};
  const syncSession = session => {
    const nextSession = session || null;
    // Supabase may emit INITIAL_SESSION, SIGNED_IN and TOKEN_REFRESHED for
    // the same account. Refresh the token reference without resetting the
    // private catalog or aborting uploads; only an account boundary is unsafe.
    if (sameAccount(state.session, nextSession)) {
      if (nextSession.access_token !== state.session.access_token) state.session = nextSession;
      return;
    }
    if (!state.session && !nextSession) return;
    state.loadGeneration += 1;
    state.uploadControllers.forEach(controller => controller.abort());
    state.uploadControllers.clear();
    state.privateRequestControllers.forEach(controller => controller.abort());
    state.privateRequestControllers.clear();
    state.busy = false;
    state.session=nextSession;
    state.items=[];
    state.offset=0;
    state.hasMore=false;
    closeDetail();
    updateStats();
    if(!state.session){say("Войдите в аккаунт, чтобы просматривать и сохранять приватные материалы.",true);grid.innerHTML='<div class="media-library-empty"><span>🔒</span><b>Войдите в аккаунт</b><small>Личная медиатека доступна после авторизации.</small><button type="button" class="primary-button" id="mediaOpenLogin">Войти</button></div>';$("#mediaOpenLogin")?.addEventListener("click",()=>document.getElementById("openLogin")?.click());return;}
    load(false);
  };
  if(!client){syncSession(null);}
  else{
    client.auth.getSession().then(({data})=>syncSession(data?.session||null));
    client.auth.onAuthStateChange((_event,session)=>syncSession(session));
  }
})();