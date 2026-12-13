(()=>{"use strict";
 const $=(s,r=document)=>r.querySelector(s), core=window.PWAShowFactoryCore;
 if(!core)return;
 let activeId=null,state=null,dirty=false,libraryCharacters=[],libraryLoadToken=0;
 const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const bridge=()=>window.PWAStudioShowFactoryBridge;
 function mount(){
   const hero=$(".movie-hero-actions");if(!hero||$("#showFactoryOpen"))return;
   const button=document.createElement("button");button.id="showFactoryOpen";button.type="button";button.className="secondary-button";button.textContent="✦ ShowFactory";button.addEventListener("click",open);
   hero.append(button);
 }
 function open(){
   let panel=$("#showFactoryPanel");
   if(!panel){panel=document.createElement("section");panel.id="showFactoryPanel";panel.className="showfactory panel";const workbench=$(".movie-workbench");(workbench||$(".movie-view")).after(panel);}
   render(panel);panel.hidden=false;panel.scrollIntoView({behavior:"smooth",block:"start"});
 }
 function render(panel){
   const projects=bridge()?.listProjects?.()||[];
   if(!projects.length){panel.innerHTML='<div class="sf-head"><div><div class="eyebrow">SHOWFACTORY · WRITERS ROOM</div><h2>Сначала создайте проект фильма</h2><p>ShowFactory встроен в проект Миникиностудии. Создайте фильм, затем откройте его Show Bible.</p></div><button type="button" class="sf-close" aria-label="Закрыть">×</button></div>';panel.querySelector(".sf-close").onclick=()=>panel.hidden=true;return;}
   if(!activeId||!projects.some(p=>p.id===activeId))activeId=projects[0].id;
   const project=bridge().getProject(activeId);state=core.normalize(project?.showFactory);
   panel.innerHTML=`<div class="sf-head"><div><div class="eyebrow">SHOWFACTORY · CREATIVE PRODUCTION WORKBENCH</div><h2>Show Bible <span class="gradient-text">и Writers’ Room</span></h2><p>Единая база мира, персонажей, сцен и производственных решений — внутри выбранного проекта.</p></div><button type="button" class="sf-close" aria-label="Закрыть">×</button></div>
   <div class="sf-toolbar"><label>Проект<select id="sfProject">${projects.map(p=>`<option value="${esc(p.id)}" ${p.id===activeId?"selected":""}>${esc(p.name)}</option>`).join("")}</select></label><span id="sfStatus" role="status">Изменения сохраняются в проект фильма</span><button type="button" class="secondary-button" id="sfExport">Экспорт JSON</button><label class="sf-import">Импорт JSON<input id="sfImport" type="file" accept="application/json,.json"></label></div>
   <div class="sf-tabs" role="tablist"><button class="active" data-tab="bible">Show Bible</button><button data-tab="writers">Writers’ Room</button><button data-tab="characters">Character Lock</button><button data-tab="scenes">Сцены и blocking</button><button data-tab="production">Рендер-план</button></div>
   <div id="sfContent"></div><div class="sf-footer"><small>Локальное редактирование внутри проекта · облачная синхронизация использует существующий механизм проекта, если он доступен.</small><button type="button" class="primary-button" id="sfSave">Сохранить в проект</button></div>`;
   panel.querySelector(".sf-close").onclick=()=>panel.hidden=true;
   $("#sfProject",panel).onchange=e=>{activeId=e.target.value;render(panel);};
   panel.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>{collect(panel);panel.querySelectorAll("[data-tab]").forEach(x=>x.classList.toggle("active",x===b));drawTab(panel,b.dataset.tab);if(b.dataset.tab==="characters")loadLibraryCharacters(panel);});
   $("#sfSave",panel).onclick=()=>save(panel);
   $("#sfExport",panel).onclick=()=>{collect(panel);download(core.exportProject({...bridge().getProject(activeId),showFactory:state}),"showfactory-"+activeId+".json","application/json");};
   $("#sfImport",panel).onchange=async e=>{const file=e.target.files?.[0];if(!file)return;if(file.size>1024*1024){status(panel,"Файл больше 1 МБ.",true);return;}try{state=core.importProject(await file.text());panel.querySelectorAll("[data-tab]").forEach(b=>b.classList.toggle("active",b.dataset.tab==="bible"));drawTab(panel,"bible");status(panel,"Импортирован черновик. Нажмите «Сохранить в проект».");}catch(err){status(panel,err.message,true);}e.target.value="";};
   drawTab(panel,"bible");
 }
 function status(panel,msg,error=false){const el=$("#sfStatus",panel);if(el){el.textContent=msg;el.dataset.error=error?"true":"false";}}
 function val(id,panel){return $("#"+id,panel)?.value?.trim()||"";}
 const apiBase=()=>((localStorage.getItem("pwa-studio-api-url")||"https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/,""));
 async function loadLibraryCharacters(panel){
   const token=++libraryLoadToken,cfg=window.PWA_SUPABASE_CONFIG||{};
   const client=window.supabase&&cfg.url&&cfg.publishableKey?window.supabase.createClient(cfg.url,cfg.publishableKey):null;
   if(!client){libraryCharacters=[];status(panel,"Подключение библиотеки недоступно. Проверьте авторизацию.",true);drawTab(panel,"characters");return;}
   try{
     const {data}=await client.auth.getSession(),session=data?.session;
     if(!session?.access_token){libraryCharacters=[];if(token===libraryLoadToken){drawTab(panel,"characters");status(panel,"Войдите в аккаунт, чтобы связать героя с приватной библиотекой.",true);}return;}
     const response=await fetch(apiBase()+"/api/characters?limit=100",{headers:{Authorization:"Bearer "+session.access_token}});
     const rows=await response.json().catch(()=>[]);
     if(!response.ok)throw new Error(rows.detail||"Ошибка API ("+response.status+").");
     if(token!==libraryLoadToken)return;
     libraryCharacters=Array.isArray(rows)?rows.filter(x=>!x.is_archived):[];
     drawTab(panel,"characters");
     status(panel,libraryCharacters.length?"Библиотека персонажей загружена. Выберите героя для связи с Character Lock.":"В библиотеке пока нет активных персонажей.");
   }catch(error){if(token===libraryLoadToken){libraryCharacters=[];drawTab(panel,"characters");status(panel,"Не удалось загрузить библиотеку: "+(error.message||"ошибка"),true);}}
 }
 function drawTab(panel,tab){
   const c=$("#sfContent",panel);if(!c)return;
   const field=(id,label,value,placeholder="",area=true)=>`<label class="sf-field">${label}${area?`<textarea id="${id}" maxlength="12000" rows="3" placeholder="${placeholder}">${esc(value)}</textarea>`:`<input id="${id}" maxlength="300" value="${esc(value)}" placeholder="${placeholder}">`}</label>`;
   if(tab==="bible")c.innerHTML=`<div class="sf-grid">${field("sfLogline","Логлайн — история в одном предложении",state.bible.logline,"Кто герой, чего хочет и что ему мешает?",false)}${field("sfWorld","Мир и сеттинг",state.bible.world,"Эпоха, география, атмосфера, устройство мира")}${field("sfRules","Правила мира и канон",state.bible.rules,"Что неизменно? Что возможно и невозможно?")}${field("sfStyle","Визуальный стиль",state.bible.visualStyle,"Палитра, свет, фактуры, оптика, художественный стиль")}${field("sfArcs","Арки истории и сезонов",state.bible.storyArcs,"Главные линии, конфликты, развитие серий")}</div>`;
   if(tab==="writers")c.innerHTML=`<div class="sf-grid">${field("sfBrief","Комната сценаристов — исходный замысел",state.writersRoom.brief,"Опишите идею, конфликт, аудиторию и желаемый финал")}</div><div class="sf-inline"><button type="button" class="secondary-button" id="sfBeats">Черновые сюжетные beats</button><button type="button" class="primary-button" id="sfAiWrite">✦ Написать с помощью AI</button><label class="sf-field">Язык сценария<select id="sfLanguage"><option value="Russian">Русский</option><option value="English">English</option><option value="Kazakh">Қазақша</option></select></label><span>AI-запрос проходит проверку безопасности и резервирование кредитов до обращения к провайдеру.</span></div><ol class="sf-beats" id="sfBeatList">${state.writersRoom.beats.map(x=>`<li>${esc(x)}</li>`).join("")}</ol><label class="sf-field sf-draft-label">Сценарная разработка — можно редактировать<textarea id="sfDraft" rows="18" maxlength="30000" placeholder="Здесь появится сценарная разработка...">${esc(state.writersRoom.draft)}</textarea></label>`;
   if(tab==="characters")c.innerHTML=`<div class="sf-inline"><p>Свяжите образ с приватной Библиотекой персонажей. ID остаётся ссылкой на оригинал — изображения не копируются и не открываются публично.</p><button type="button" class="secondary-button" id="sfAddCharacter">＋ Добавить профиль</button></div><div class="sf-cards" id="sfCharacters">${state.characters.map((x,i)=>characterCard(x,i)).join("")||'<p class="sf-empty">Пока нет закреплённых образов. Добавьте героя.</p>'}</div><p class="sf-note" id="sfLibraryHint">${libraryCharacters.length?"Выберите сохранённого героя в карточке ниже.":"Загружаем приватную библиотеку персонажей…"}</p>`;
   if(tab==="scenes")c.innerHTML=`<div class="sf-inline"><p>Сценовый blocking: действие, место, камера, длительность и continuity.</p><button type="button" class="secondary-button" id="sfAddScene">＋ Новая сцена</button></div><div class="sf-cards" id="sfScenes">${state.scenes.map((x,i)=>sceneCard(x,i)).join("")||'<p class="sf-empty">Добавьте первую сцену, чтобы начать раскадровку.</p>'}</div>`;
   if(tab==="production")c.innerHTML=`<div class="sf-grid"><label class="sf-field">Режим<select id="sfMode"><option value="economy">Экономичный — меньше вариантов и перегенераций</option><option value="standard">Стандартный — сбалансированный план</option><option value="cinematic">Кинематографичный — больше контрольных кадров</option></select></label><label class="sf-field">Формат<select id="sfRatio"><option>16:9</option><option>9:16</option><option>1:1</option></select></label><label class="sf-field">Длительность, минут<input id="sfMinutes" type="number" min="1" max="180"></label></div><p class="sf-note">Это производственный план, а не запуск генерации. ShowFactory не вызывает платные API и не обещает готовый MP4. Подключение рендеров и смета появятся после проверки провайдеров, кредитного списания и очереди задач.</p>`;
   if(tab==="production"){$("#sfMode",panel).value=state.production.mode;$("#sfRatio",panel).value=state.production.aspectRatio;$("#sfMinutes",panel).value=state.production.targetMinutes;}
   if(tab==="writers"){$("#sfBeats",panel).onclick=()=>{try{state.writersRoom.brief=val("sfBrief",panel);state.writersRoom.beats=core.beatsFromBrief(state.writersRoom.brief);drawTab(panel,"writers");status(panel,"Локальный каркас готов. Для полноценной разработки используйте AI-сценариста.");}catch(e){status(panel,e.message,true);}};$("#sfAiWrite",panel).onclick=async()=>{try{collect(panel);const button=$("#sfAiWrite",panel);button.disabled=true;button.textContent="Сценарист работает…";status(panel,"Проверяем доступ и резервируем кредиты…");const project=bridge().getProject(activeId)||{};const result=await bridge().generateWritersRoom({brief:state.writersRoom.brief,bible:{logline:state.bible.logline,world:state.bible.world,rules:state.bible.rules,visual_style:state.bible.visualStyle,story_arcs:state.bible.storyArcs},characters:state.characters,scenes:state.scenes,format:"film",episode_count:1,target_minutes:state.production.targetMinutes,language:$("#sfLanguage",panel).value});state.writersRoom.draft=String(result.draft||"");drawTab(panel,"writers");status(panel,"✓ Сценарная разработка готова. Проверьте текст и сохраните его в проект.");}catch(e){status(panel,e.message||"Не удалось получить сценарий.",true);}finally{const b=$("#sfAiWrite",panel);if(b){b.disabled=false;b.textContent="✦ Написать с помощью AI";}}};}
   if(tab==="characters")$("#sfAddCharacter",panel).onclick=()=>{state.characters.push({id:"char-"+Date.now(),name:"Новый персонаж",libraryId:"",appearanceLock:"",costumeLock:"",voiceLock:"",notes:""});drawTab(panel,tab);};
   if(tab==="scenes")$("#sfAddScene",panel).onclick=()=>{state.scenes.push({id:"scene-"+Date.now(),title:"Сцена "+(state.scenes.length+1),purpose:"",location:"",action:"",camera:"",continuity:"",duration:10});drawTab(panel,tab);};
   c.querySelectorAll("[data-library-character]").forEach(select=>select.onchange=()=>{
     collect(panel);
     const index=Number(select.dataset.libraryCharacter),profile=state.characters[index];
     const linked=libraryCharacters.find(x=>x.id===select.value);
     if(!profile)return;
     profile.libraryId=linked?.id||"";
     if(linked){
       if(!profile.name||profile.name==="Новый персонаж")profile.name=linked.name||profile.name;
       const canon=[linked.description,linked.appearance_notes].filter(Boolean).join("\\n\\n").slice(0,3000);
       if(!profile.appearanceLock&&canon)profile.appearanceLock=canon;
     }
     drawTab(panel,tab);
     status(panel,linked?"Персонаж связан с приватной библиотекой.":"Связь с библиотекой снята.");
   });
   c.querySelectorAll("[data-use-character]").forEach(button=>button.onclick=()=>{
     const profile=state.characters[Number(button.dataset.useCharacter)],select=$("#imageGenerationCharacter");
     if(!profile?.libraryId){status(panel,"Сначала свяжите профиль с персонажем из библиотеки.",true);return;}
     if(!select){status(panel,"Откройте раздел «Создать изображение», чтобы использовать референс.",true);return;}
     const option=Array.from(select.options).find(x=>x.value===profile.libraryId);
     if(!option){status(panel,"Генератор ещё не загрузил референс этого персонажа. Откройте раздел генерации изображений и повторите.",true);return;}
     select.value=profile.libraryId;select.dispatchEvent(new Event("change",{bubbles:true}));
     $("#imageGenerationForm")?.scrollIntoView({behavior:"smooth",block:"start"});
     status(panel,"Референс «"+profile.name+"» выбран в генераторе изображений. Проверьте описание и стоимость перед запуском.");
   });
   c.querySelectorAll("[data-remove-character]").forEach(b=>b.onclick=()=>{state.characters.splice(Number(b.dataset.removeCharacter),1);drawTab(panel,tab);});
   c.querySelectorAll("[data-remove-scene]").forEach(b=>b.onclick=()=>{state.scenes.splice(Number(b.dataset.removeScene),1);drawTab(panel,tab);});
 }
 function characterCard(x,i){
   const options=libraryCharacters.map(item=>"<option value=\""+esc(item.id)+"\" "+(item.id===x.libraryId?"selected":"")+">"+esc(item.name||"Без имени")+"</option>").join("");
   const useButton=x.libraryId?"<div class=\"sf-inline\"><button type=\"button\" class=\"secondary-button\" data-use-character=\""+i+"\">Использовать референс в генераторе изображений</button><small>Используется оригинал из приватной библиотеки.</small></div>":"";
   return "<article class=\"sf-card\"><div class=\"sf-card-head\"><b>Персонаж "+(i+1)+"</b><button type=\"button\" data-remove-character=\""+i+"\">Удалить</button></div><div class=\"sf-grid\"><label class=\"sf-field\">Связать с персонажем библиотеки<select data-library-character=\""+i+"\"><option value=\"\">Не связан</option>"+options+"</select></label><label class=\"sf-field\">Имя<input data-char=\""+i+"\" data-key=\"name\" maxlength=\"100\" value=\""+esc(x.name)+"\"></label><label class=\"sf-field\">ID из библиотеки<input data-char=\""+i+"\" data-key=\"libraryId\" maxlength=\"80\" value=\""+esc(x.libraryId)+"\" placeholder=\"Заполняется автоматически\" readonly></label><label class=\"sf-field\">Внешность — неизменяемые признаки<textarea data-char=\""+i+"\" data-key=\"appearanceLock\" maxlength=\"3000\">"+esc(x.appearanceLock)+"</textarea></label><label class=\"sf-field\">Костюм и реквизит<textarea data-char=\""+i+"\" data-key=\"costumeLock\" maxlength=\"2000\">"+esc(x.costumeLock)+"</textarea></label><label class=\"sf-field\">Голос и манера речи<textarea data-char=\""+i+"\" data-key=\"voiceLock\" maxlength=\"1000\">"+esc(x.voiceLock)+"</textarea></label><label class=\"sf-field\">Заметки<textarea data-char=\""+i+"\" data-key=\"notes\" maxlength=\"2000\">"+esc(x.notes)+"</textarea></label></div>"+useButton+"</article>";
 }
 function sceneCard(x,i){return `<article class="sf-card"><div class="sf-card-head"><b>Сцена ${i+1}</b><button type="button" data-remove-scene="${i}">Удалить</button></div><div class="sf-grid"><label class="sf-field">Название<input data-scene="${i}" data-key="title" maxlength="160" value="${esc(x.title)}"></label><label class="sf-field">Длительность, секунд<input data-scene="${i}" data-key="duration" type="number" min="1" max="900" value="${x.duration}"></label><label class="sf-field">Задача сцены<textarea data-scene="${i}" data-key="purpose" maxlength="1500">${esc(x.purpose)}</textarea></label><label class="sf-field">Локация<textarea data-scene="${i}" data-key="location" maxlength="500">${esc(x.location)}</textarea></label><label class="sf-field">Действие и диалог<textarea data-scene="${i}" data-key="action" maxlength="3000">${esc(x.action)}</textarea></label><label class="sf-field">Камера и blocking<textarea data-scene="${i}" data-key="camera" maxlength="1500">${esc(x.camera)}</textarea></label><label class="sf-field">Continuity — что должно совпадать<textarea data-scene="${i}" data-key="continuity" maxlength="1500">${esc(x.continuity)}</textarea></label></div></article>`;}
 function collect(panel){
   const active=panel.querySelector(".sf-tabs button.active")?.dataset.tab||"bible";
   if(active==="bible")state.bible={logline:val("sfLogline",panel),world:val("sfWorld",panel),rules:val("sfRules",panel),visualStyle:val("sfStyle",panel),storyArcs:val("sfArcs",panel)};
   if(active==="writers"){state.writersRoom.brief=val("sfBrief",panel);state.writersRoom.draft=val("sfDraft",panel);}
   panel.querySelectorAll("[data-char]").forEach(el=>{const x=state.characters[Number(el.dataset.char)];if(x)x[el.dataset.key]=el.value;});
   panel.querySelectorAll("[data-scene]").forEach(el=>{const x=state.scenes[Number(el.dataset.scene)];if(x)x[el.dataset.key]=el.value;});
   if(active==="production")state.production={mode:val("sfMode",panel),aspectRatio:val("sfRatio",panel),targetMinutes:Number(val("sfMinutes",panel))||5};
   state=core.normalize(state);
 }
 function save(panel){try{collect(panel);state.updatedAt=new Date().toISOString();bridge().save(activeId,state);status(panel,"✓ Show Bible сохранён в проекте.");}catch(e){status(panel,e.message,true);}}
 function download(content,name,type){const blob=new Blob([content],{type}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 document.addEventListener("input",e=>{const panel=$("#showFactoryPanel");if(!panel||panel.hidden)return;if(e.target.matches("[data-char]")){const x=state.characters[Number(e.target.dataset.char)];if(x)x[e.target.dataset.key]=e.target.value;}if(e.target.matches("[data-scene]")){const x=state.scenes[Number(e.target.dataset.scene)];if(x)x[e.target.dataset.key]=e.target.value;}});
 document.addEventListener("DOMContentLoaded",mount);setTimeout(mount,0);
})();
