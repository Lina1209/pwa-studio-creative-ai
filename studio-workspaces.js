(() => {
  "use strict";
  const STORE = "pwa-studio-stage-cards-v1";
  const $ = (selector, root=document) => root.querySelector(selector);
  const $$ = (selector, root=document) => [...root.querySelectorAll(selector)];
  const uid = () => crypto.randomUUID?.() || "stage-" + Date.now() + "-" + Math.random().toString(16).slice(2);
  const spaces = {
    editor: {
      title: "Видеоредактор",
      subtitle: "Выберите конкретную операцию — для неё откроется отдельное рабочее пространство.",
      actions: [
        ["preview","Предпросмотр","Проверить выбранный видео-, аудио- или графический материал.","editor","#editorPreview","Откройте материал в панели «Материалы» и проверьте его в мониторе предпросмотра."],
        ["trim","Обрезка клипов","Точно выбрать начало и конец нужного фрагмента.","editor","#editorVideoTrack","Выберите клип на монтажной шкале и используйте покадровые поля начала и конца."],
        ["timeline","Монтажная шкала","Собрать видео и звук в последовательность.","editor","#editorVideoTrack","Добавьте поддерживаемые клипы на монтажную шкалу, переставьте их и проверьте последовательность."],
        ["sound","Аудиодорожки","Работать с музыкой и звуковыми материалами.","editor","#editorAudioTrack","Добавьте аудиофайл в материалы и включите его в монтаж. Расширенный микшер будет добавляться отдельным этапом."],
        ["export","Экспорт","Подготовить и скачать результат монтажа.","editor","#editorExportPlan","Проверьте доступные параметры экспорта. Экспорт JSON-плана и MP4 — разные операции."]
      ]
    },
    movie: {
      title: "Мини-киностудия",
      subtitle: "Путь от идеи фильма до готового монтажного проекта.",
      actions: [
        ["project","Проект фильма","Название, идея, формат и параметры будущего фильма.","movie","#movieForm","Создайте или выберите проект фильма."],
        ["script","Сценарий и библия мира","Разработать историю, правила мира и драматургию.","movie","#showFactoryOpen","Откройте сценарную мастерскую, если она доступна в текущем проекте.",true],
        ["characters","Персонажи","Закрепить героев и сохранить постоянство их образов.","characters","#characterGrid","Откройте библиотеку персонажей и выберите нужные профили."],
        ["scenes","Сцены и раскадровка","Разложить историю на отдельные сцены и кадры.","scenes","#storySceneForm","Создайте сцены, добавьте действие, локации, персонажей и визуальные заметки."],
        ["edit","Монтаж фильма","Передать подготовленные материалы в видеоредактор.","editor","#editorAssetList","Откройте видеоредактор, добавьте материалы и соберите монтаж."]
      ]
    },
    voice: {
      title: "Аудиостудия",
      subtitle: "Отдельные задачи для голоса, озвучки, музыки и звукового оформления.",
      actions: [
        ["record","Запись голоса","Записать собственную речь или голосовой материал.","voice","[data-audio-tab-go=\"my-voice\"]","Перейдите к вкладке записи голоса. Запись остаётся локальной до явного сохранения.",true],
        ["voiceover","Озвучка текста","Подготовить текст для озвучивания и проверить доступные функции.","voice","#audio-tab-speech","Выберите мастерскую озвучки. Доступность генерации зависит от подключённого сервиса.",true],
        ["music","Музыка","Подобрать и организовать музыкальную основу проекта.","voice","#audio-tab-music","Откройте музыкальную библиотеку и используйте доступные локальные материалы.",true],
        ["sfx","Звуковые эффекты","Подготовить эффекты и атмосферные звуки.","voice","#audio-tab-effects","Откройте раздел звуков. Не все каталоги и генераторы могут быть подключены.",true],
        ["mix","Сведение","Подготовить аудиоматериалы для дальнейшего монтажа.","voice","#audio-tab-mixer","Передайте сохранённые аудиофайлы в видеоредактор. Профессиональный микшер — отдельный будущий этап.",true]
      ]
    },
    create: {
      title: "Создание",
      subtitle: "Подготовка идеи, визуального материала и видео-задания.",
      actions: [
        ["idea","Идея и концепция","Сформулировать тему, формат и творческую задачу.","create","#topic","Заполните форму идеи и подготовьте черновик задания."],
        ["image","Создание изображения","Открыть параметры генерации изображения.","create","#imageGenerationForm","Проверьте доступность модели, оценку стоимости и подтверждение перед платной генерацией."],
        ["video","Подготовка видео","Сформировать и проверить задание для видео.","create","#videoPrepareForm","Проверьте доступные параметры. Подготовка задания не означает, что рендер уже запущен."]
      ]
    },
    prompts: {
      title: "AI-мастерская промтов",
      subtitle: "Подготовка, редактирование и повторное использование запросов.",
      actions: [
        ["write","Создать промт","Сформировать структурированный запрос для выбранной задачи.","prompts","#promptIdea","Опишите результат и выберите тип промта."],
        ["refine","Улучшить промт","Уточнить композицию, стиль, детали и ограничения.","prompts","#promptOutput","Сравните исходный и улучшенный варианты перед использованием."],
        ["copy","Передать в работу","Скопировать подготовленный промт в нужный инструмент.","prompts","#copyPrompt","Скопируйте промт и откройте соответствующий инструмент студии."]
      ]
    },
    scenes: {
      title: "Сценарии и сцены",
      subtitle: "Каждая сцена — отдельный управляемый этап общего проекта.",
      actions: [
        ["scene","Создать сцену","Добавить действие, место, героев и визуальное описание.","scenes","#storySceneForm","Заполните карточку сцены и сохраните её."],
        ["revise","Изменить сцену","Открыть список сцен и выбрать нужную для правки.","scenes","#storySceneList","Найдите карточку сцены и нажмите «Изменить»."],
        ["montage","Передать в монтаж","Добавить подготовленную сцену в монтажный план.","editor","#editorVideoTrack","Передача сцены создаёт монтажную запись; она ещё не является готовым видеофайлом."]
      ]
    }
  };
  const sourceIds = Object.keys(spaces);
  let accountKey = "local";
  let modal = null;
  let current = null;
  let editingStageId = null;
  const safeRead = () => { try { const v=JSON.parse(localStorage.getItem(STORE+"::"+accountKey)||"[]"); return Array.isArray(v)?v:[]; } catch { return []; } };
  const safeWrite = rows => { try { localStorage.setItem(STORE+"::"+accountKey,JSON.stringify(rows)); return true; } catch { return false; } };
  const escape = value => String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const labelFor = id => spaces[id]?.title || id;
  function navigate(view) {
    const button = $(`.nav-item[data-view="${view}"]`);
    if (button) button.click();
    else if (view === current?.source) closeWorkspace();
  }
  function stageRows(source) { return safeRead().filter(row=>row.source===source).sort((a,b)=>b.updatedAt.localeCompare(a.updatedAt)); }
  function saveStage(data) {
    const rows=safeRead(), now=new Date().toISOString();
    if (data.id) {
      const index=rows.findIndex(row=>row.id===data.id);
      if(index<0) throw new Error("Этап больше не найден.");
      rows[index]={...rows[index],title:data.title,notes:data.notes,status:data.status||rows[index].status,updatedAt:now};
    } else {
      rows.push({id:uid(),source:data.source,operation:data.operation,title:data.title,notes:data.notes,status:data.status||"В работе",createdAt:now,updatedAt:now});
    }
    if(!safeWrite(rows)) throw new Error("Не удалось сохранить этап. Проверьте свободное место в хранилище браузера.");
    renderAll();
    return rows.find(row=>row.id===(data.id||rows[rows.length-1].id));
  }
  function openWorkspace(source, actionId, stage=null) {
    const spec=spaces[source], action=spec?.actions.find(item=>item[0]===actionId);
    if(!spec||!action)return;
    current={source,actionId,target:action[3],selector:action[4],activate:Boolean(action[6])};
    editingStageId=stage?.id||null;
    const [id,title,description,target,selector,instructions,activate]=action;
    modal=document.createElement("div");modal.className="pwa-workspace-overlay";modal.id="pwaOperationWorkspace";
    modal.innerHTML=`
      <section class="pwa-workspace-window" role="dialog" aria-modal="true" aria-labelledby="pwaWorkspaceTitle">
        <header class="pwa-workspace-top"><button type="button" class="pwa-workspace-back" data-ws-back>← В ${escape(spec.title)}</button><span class="pwa-workspace-kicker">PWA STUDIO · FOCUSED WORKSPACE</span><button type="button" class="pwa-workspace-close" aria-label="Закрыть" data-ws-close>×</button></header>
        <div class="pwa-workspace-body"><div class="pwa-workspace-eyebrow">ОТДЕЛЬНОЕ РАБОЧЕЕ ПРОСТРАНСТВО</div><h2 id="pwaWorkspaceTitle">${escape(title)}</h2><p class="pwa-workspace-description">${escape(description)}</p>
          <div class="pwa-workspace-instructions"><b>Что здесь делаем</b><p>${escape(instructions)}</p></div>
          <label class="pwa-workspace-field">Название этапа<input id="pwaStageTitle" maxlength="100" value="${escape(stage?.title||title)}" placeholder="Например: Первая сцена — черновой монтаж"></label>
          <label class="pwa-workspace-field">Заметки и результат<textarea id="pwaStageNotes" maxlength="5000" rows="5" placeholder="Опишите, что подготовлено, что нужно изменить и какие материалы использовать…">${escape(stage?.notes||"")}</textarea></label>
          <label class="pwa-workspace-field">Состояние этапа<select id="pwaStageStatus"><option value="В работе">В работе</option><option value="Подготовлен">Подготовлен</option><option value="Требует доработки">Требует доработки</option></select></label>
          <div class="pwa-workspace-hint">Карточка этапа сохраняет название, заметки и переход к инструменту. Исходные файлы и результаты сохраняются штатными средствами соответствующей мастерской.</div>
          <div class="pwa-workspace-actions"><button type="button" class="pwa-workspace-primary" data-ws-save>${stage?"Сохранить изменения":"＋ Сохранить этап"}</button><button type="button" class="pwa-workspace-secondary" data-ws-tools>Открыть инструменты →</button><button type="button" class="pwa-workspace-secondary" data-ws-back>Вернуться в ${escape(spec.title)}</button></div>
          <p class="pwa-workspace-feedback" id="pwaWorkspaceFeedback" role="status" aria-live="polite"></p>
        </div>
      </section>`;
    document.body.append(modal);
    modal.addEventListener("click",event=>{if(event.target===modal)closeWorkspace();});
    $$("[data-ws-close],[data-ws-back]",modal).forEach(button=>button.addEventListener("click",closeWorkspace));
    $("[data-ws-save]",modal).addEventListener("click",()=>{
      const titleValue=$("#pwaStageTitle",modal).value.trim();
      if(!titleValue){$("#pwaWorkspaceFeedback",modal).textContent="Введите название этапа.";return;}
      try{const saved=saveStage({id:editingStageId,source,operation:id,title:titleValue,notes:$("#pwaStageNotes",modal).value.trim(),status:$("#pwaStageStatus",modal).value});editingStageId=saved.id;$("#pwaWorkspaceFeedback",modal).textContent="Этап сохранён в истории проекта."; $("[data-ws-save]",modal).textContent="Сохранить изменения";}
      catch(error){$("#pwaWorkspaceFeedback",modal).textContent=error.message;}
    });
    $("[data-ws-tools]",modal).addEventListener("click",()=>{const target=current.target,selector=current.selector,activate=current.activate;closeWorkspace();navigate(target);if(selector)setTimeout(()=>{const node=$(selector);if(activate&&node)node.click();const focusNode=selector==="#showFactoryOpen"?$("#showFactoryPanel"):node;focusNode?.scrollIntoView({behavior:"smooth",block:"center"});focusNode?.classList.add("pwa-workspace-target");setTimeout(()=>focusNode?.classList.remove("pwa-workspace-target"),1600);},260);});
    document.addEventListener("keydown",onEscape);
    $("#pwaStageStatus",modal).value=stage?.status||"В работе";
    $("#pwaStageTitle",modal).focus();
  }
  function onEscape(event){if(event.key==="Escape"&&modal)closeWorkspace();}
  function closeWorkspace(){if(!modal)return;modal.remove();modal=null;document.removeEventListener("keydown",onEscape);current=null;editingStageId=null;}
  function downloadStage(stage){const blob=new Blob([JSON.stringify({application:"PWA Studio",type:"project-stage-card",version:1,...stage},null,2)],{type:"application/json"});const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download=(stage.title||"stage").replace(/[^\p{L}\p{N}-]+/gu,"-").slice(0,60)+".json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function manageStage(stage,action){
    const rows=safeRead(),index=rows.findIndex(row=>row.id===stage.id);if(index<0)return;
    if(action==="delete"){if(!window.confirm("Удалить карточку этапа «"+stage.title+"»? Исходные материалы проекта не удаляются."))return;rows.splice(index,1);safeWrite(rows);renderAll();return;}
    if(action==="duplicate"){const copy={...stage,id:uid(),title:stage.title+" — копия",createdAt:new Date().toISOString(),updatedAt:new Date().toISOString()};rows.push(copy);safeWrite(rows);renderAll();return;}
    if(action==="download"){downloadStage(stage);return;}
    if(action==="edit"||action==="open")openWorkspace(stage.source,stage.operation,action==="edit"?stage:stage);
  }
  function renderSource(source){
    const view=$("#view-"+source);if(!view)return;
    const spec=spaces[source];let host=$(".pwa-workspace-hub",view);
    if(!host){host=document.createElement("section");host.className="pwa-workspace-hub";host.dataset.workspaceHub=source;
      const anchor=$(source==="movie"?".movie-hero":source==="editor"?".ve-page-head":source==="voice"?".audio-lab-heading":".page-heading",view);
      if(anchor?.parentNode)anchor.after(host);else view.prepend(host);
    }
    const stages=stageRows(source);
    host.innerHTML=`
      <div class="pwa-hub-heading"><div><span class="pwa-hub-eyebrow">PREMIUM WORKSPACES</span><h2>${escape(spec.title)} · рабочие пространства</h2><p>${escape(spec.subtitle)}</p></div><span class="pwa-hub-count">${stages.length} этап(ов)</span></div>
      <div class="pwa-operation-grid">${spec.actions.map(([id,title,description])=>`<button type="button" class="pwa-operation-card" data-ws-action="${escape(id)}"><span class="pwa-operation-mark">✦</span><b>${escape(title)}</b><small>${escape(description)}</small><em>Открыть пространство →</em></button>`).join("")}</div>
      <div class="pwa-stage-area"><div class="pwa-stage-heading"><div><b>Этапы проекта</b><small>Сохранённые карточки действий и их заметки</small></div><button type="button" class="pwa-stage-add" data-ws-add>＋ Добавить этап</button></div>
      <div class="pwa-stage-list">${stages.length?stages.map(stage=>`<article class="pwa-stage-card" data-stage-id="${escape(stage.id)}"><div class="pwa-stage-copy"><span>${escape(labelFor(stage.source))} · ${escape(spec.actions.find(a=>a[0]===stage.operation)?.[1]||stage.operation)}</span><b>${escape(stage.title)}</b><small>${escape(stage.status)} · ${new Date(stage.updatedAt).toLocaleString("ru-RU")}</small><p>${escape(stage.notes||"Заметки не добавлены.")}</p></div><div class="pwa-stage-actions"><button type="button" data-stage-action="open">Открыть</button><button type="button" data-stage-action="edit">Изменить</button><button type="button" data-stage-action="duplicate">Дублировать</button><button type="button" data-stage-action="download">Скачать карточку</button><button type="button" class="is-danger" data-stage-action="delete">Удалить</button></div></article>`).join(""):'<div class="pwa-stage-empty">Пока нет сохранённых этапов. Выберите действие выше и сохраните первую карточку этапа.</div>'}</div></div>`;
    $$("[data-ws-action]",host).forEach(button=>button.addEventListener("click",()=>openWorkspace(source,button.dataset.wsAction)));
    $("[data-ws-add]",host).addEventListener("click",()=>openWorkspace(source,spec.actions[0][0]));
    $$("[data-stage-id]",host).forEach(card=>{const stage=stages.find(row=>row.id===card.dataset.stageId);$$("[data-stage-action]",card).forEach(button=>button.addEventListener("click",()=>manageStage(stage,button.dataset.stageAction)));});
  }
  function renderAll(){sourceIds.forEach(renderSource);}
  function setAccount(id){const nextKey=id?"user-"+String(id).replace(/[^a-zA-Z0-9_-]/g,"").slice(0,100):"local";if(nextKey!==accountKey&&modal)closeWorkspace();accountKey=nextKey;renderAll();}
  function initAccount(){setAccount(window.PWAStudioCurrentUserId||window.PWAStudioApi?.getUserId?.()||null);window.addEventListener("pwa-studio:account-change",event=>setAccount(event.detail?.userId||null));}
  window.PWAStudioWorkspaces=Object.freeze({open:openWorkspace,close:closeWorkspace,list:()=>safeRead(),save:saveStage,render:renderAll,getAccountScope:()=>accountKey});
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",()=>{renderAll();initAccount();});else{renderAll();initAccount();}
})();