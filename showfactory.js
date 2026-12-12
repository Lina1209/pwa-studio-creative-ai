(()=>{"use strict";
 const $=(s,r=document)=>r.querySelector(s), core=window.PWAShowFactoryCore;
 if(!core)return;
 let activeId=null,state=null,dirty=false;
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
   panel.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>{collect(panel);panel.querySelectorAll("[data-tab]").forEach(x=>x.classList.toggle("active",x===b));drawTab(panel,b.dataset.tab);});
   $("#sfSave",panel).onclick=()=>save(panel);
   $("#sfExport",panel).onclick=()=>{collect(panel);download(core.exportProject({...bridge().getProject(activeId),showFactory:state}),"showfactory-"+activeId+".json","application/json");};
   $("#sfImport",panel).onchange=async e=>{const file=e.target.files?.[0];if(!file)return;if(file.size>1024*1024){status(panel,"Файл больше 1 МБ.",true);return;}try{state=core.importProject(await file.text());panel.querySelectorAll("[data-tab]").forEach(b=>b.classList.toggle("active",b.dataset.tab==="bible"));drawTab(panel,"bible");status(panel,"Импортирован черновик. Нажмите «Сохранить в проект».");}catch(err){status(panel,err.message,true);}e.target.value="";};
   drawTab(panel,"bible");
 }
 function status(panel,msg,error=false){const el=$("#sfStatus",panel);if(el){el.textContent=msg;el.dataset.error=error?"true":"false";}}
 function val(id,panel){return $("#"+id,panel)?.value?.trim()||"";}
 function drawTab(panel,tab){
   const c=$("#sfContent",panel);if(!c)return;
   const field=(id,label,value,placeholder="",area=true)=>`<label class="sf-field">${label}${area?`<textarea id="${id}" maxlength="12000" rows="3" placeholder="${placeholder}">${esc(value)}</textarea>`:`<input id="${id}" maxlength="300" value="${esc(value)}" placeholder="${placeholder}">`}</label>`;
   if(tab==="bible")c.innerHTML=`<div class="sf-grid">${field("sfLogline","Логлайн — история в одном предложении",state.bible.logline,"Кто герой, чего хочет и что ему мешает?",false)}${field("sfWorld","Мир и сеттинг",state.bible.world,"Эпоха, география, атмосфера, устройство мира")}${field("sfRules","Правила мира и канон",state.bible.rules,"Что неизменно? Что возможно и невозможно?")}${field("sfStyle","Визуальный стиль",state.bible.visualStyle,"Палитра, свет, фактуры, оптика, художественный стиль")}${field("sfArcs","Арки истории и сезонов",state.bible.storyArcs,"Главные линии, конфликты, развитие серий")}</div>`;
   if(tab==="writers")c.innerHTML=`<div class="sf-grid">${field("sfBrief","Комната сценаристов — исходный замысел",state.writersRoom.brief,"Опишите идею, конфликт, аудиторию и желаемый финал")}</div><div class="sf-inline"><button type="button" class="secondary-button" id="sfBeats">Разложить на сюжетные beats</button><span>Создаёт локальный черновой каркас из вашего текста; AI-провайдер не вызывается.</span></div><ol class="sf-beats" id="sfBeatList">${state.writersRoom.beats.map(x=>`<li>${esc(x)}</li>`).join("")}</ol>`;
   if(tab==="characters")c.innerHTML=`<div class="sf-inline"><p>Character Lock хранит постоянные признаки героя. ID персонажей из библиотеки можно привязать без копирования приватных референсов.</p><button type="button" class="secondary-button" id="sfAddCharacter">＋ Добавить профиль</button></div><div class="sf-cards" id="sfCharacters">${state.characters.map((x,i)=>characterCard(x,i)).join("")||'<p class="sf-empty">Пока нет закреплённых образов. Добавьте героя.</p>'}</div>`;
   if(tab==="scenes")c.innerHTML=`<div class="sf-inline"><p>Сценовый blocking: действие, место, камера, длительность и continuity.</p><button type="button" class="secondary-button" id="sfAddScene">＋ Новая сцена</button></div><div class="sf-cards" id="sfScenes">${state.scenes.map((x,i)=>sceneCard(x,i)).join("")||'<p class="sf-empty">Добавьте первую сцену, чтобы начать раскадровку.</p>'}</div>`;
   if(tab==="production")c.innerHTML=`<div class="sf-grid"><label class="sf-field">Режим<select id="sfMode"><option value="economy">Экономичный — меньше вариантов и перегенераций</option><option value="standard">Стандартный — сбалансированный план</option><option value="cinematic">Кинематографичный — больше контрольных кадров</option></select></label><label class="sf-field">Формат<select id="sfRatio"><option>16:9</option><option>9:16</option><option>1:1</option></select></label><label class="sf-field">Длительность, минут<input id="sfMinutes" type="number" min="1" max="180"></label></div><p class="sf-note">Это производственный план, а не запуск генерации. ShowFactory не вызывает платные API и не обещает готовый MP4. Подключение рендеров и смета появятся после проверки провайдеров, кредитного списания и очереди задач.</p>`;
   if(tab==="production"){$("#sfMode",panel).value=state.production.mode;$("#sfRatio",panel).value=state.production.aspectRatio;$("#sfMinutes",panel).value=state.production.targetMinutes;}
   if(tab==="writers")$("#sfBeats",panel).onclick=()=>{try{state.writersRoom.brief=val("sfBrief",panel);state.writersRoom.beats=core.beatsFromBrief(state.writersRoom.brief);drawTab(panel,"writers");status(panel,"Черновой план готов. Сохраните его в проект.");}catch(e){status(panel,e.message,true);}};
   if(tab==="characters")$("#sfAddCharacter",panel).onclick=()=>{state.characters.push({id:"char-"+Date.now(),name:"Новый персонаж",libraryId:"",appearanceLock:"",costumeLock:"",voiceLock:"",notes:""});drawTab(panel,tab);};
   if(tab==="scenes")$("#sfAddScene",panel).onclick=()=>{state.scenes.push({id:"scene-"+Date.now(),title:"Сцена "+(state.scenes.length+1),purpose:"",location:"",action:"",camera:"",continuity:"",duration:10});drawTab(panel,tab);};
   c.querySelectorAll("[data-remove-character]").forEach(b=>b.onclick=()=>{state.characters.splice(Number(b.dataset.removeCharacter),1);drawTab(panel,tab);});
   c.querySelectorAll("[data-remove-scene]").forEach(b=>b.onclick=()=>{state.scenes.splice(Number(b.dataset.removeScene),1);drawTab(panel,tab);});
 }
 function characterCard(x,i){return `<article class="sf-card"><div class="sf-card-head"><b>Персонаж ${i+1}</b><button type="button" data-remove-character="${i}">Удалить</button></div><div class="sf-grid"><label class="sf-field">Имя<input data-char="${i}" data-key="name" maxlength="100" value="${esc(x.name)}"></label><label class="sf-field">ID из библиотеки<input data-char="${i}" data-key="libraryId" maxlength="80" value="${esc(x.libraryId)}" placeholder="Необязательно"></label><label class="sf-field">Внешность — неизменяемые признаки<textarea data-char="${i}" data-key="appearanceLock" maxlength="3000">${esc(x.appearanceLock)}</textarea></label><label class="sf-field">Костюм и реквизит<textarea data-char="${i}" data-key="costumeLock" maxlength="2000">${esc(x.costumeLock)}</textarea></label><label class="sf-field">Голос и манера речи<textarea data-char="${i}" data-key="voiceLock" maxlength="1000">${esc(x.voiceLock)}</textarea></label><label class="sf-field">Заметки<textarea data-char="${i}" data-key="notes" maxlength="2000">${esc(x.notes)}</textarea></label></div></article>`;}
 function sceneCard(x,i){return `<article class="sf-card"><div class="sf-card-head"><b>Сцена ${i+1}</b><button type="button" data-remove-scene="${i}">Удалить</button></div><div class="sf-grid"><label class="sf-field">Название<input data-scene="${i}" data-key="title" maxlength="160" value="${esc(x.title)}"></label><label class="sf-field">Длительность, секунд<input data-scene="${i}" data-key="duration" type="number" min="1" max="900" value="${x.duration}"></label><label class="sf-field">Задача сцены<textarea data-scene="${i}" data-key="purpose" maxlength="1500">${esc(x.purpose)}</textarea></label><label class="sf-field">Локация<textarea data-scene="${i}" data-key="location" maxlength="500">${esc(x.location)}</textarea></label><label class="sf-field">Действие и диалог<textarea data-scene="${i}" data-key="action" maxlength="3000">${esc(x.action)}</textarea></label><label class="sf-field">Камера и blocking<textarea data-scene="${i}" data-key="camera" maxlength="1500">${esc(x.camera)}</textarea></label><label class="sf-field">Continuity — что должно совпадать<textarea data-scene="${i}" data-key="continuity" maxlength="1500">${esc(x.continuity)}</textarea></label></div></article>`;}
 function collect(panel){
   const active=panel.querySelector(".sf-tabs button.active")?.dataset.tab||"bible";
   if(active==="bible")state.bible={logline:val("sfLogline",panel),world:val("sfWorld",panel),rules:val("sfRules",panel),visualStyle:val("sfStyle",panel),storyArcs:val("sfArcs",panel)};
   if(active==="writers"){state.writersRoom.brief=val("sfBrief",panel);}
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
