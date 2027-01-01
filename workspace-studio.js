(() => {
"use strict";
const $=id=>document.getElementById(id), SCENES="pwa-studio-storyboard-v1", PLAN="pwa-studio-edit-plan-v1";
const read=(k,d)=>{try{return JSON.parse(localStorage.getItem(k)||"null")??d}catch{return d}};
const write=(k,v)=>{try{localStorage.setItem(k,JSON.stringify(v));return true}catch{return false}};
const uid=()=>crypto.randomUUID?.()||"item-"+Date.now()+"-"+Math.random().toString(16).slice(2);
const secs=n=>{n=Math.max(0,Number(n)||0);return Math.floor(n/60)+":"+String(Math.floor(n%60)).padStart(2,"0")};
const effectiveClipDuration=clip=>{const base=Math.max(1,Math.min(3600,Number(clip?.duration)||10)),count=Math.max(1,Math.min(10,Number(clip?.repeatCount)||1)),pause=Math.max(0,Math.min(10,Number(clip?.repeatPause)||0));return Number((base*count+pause*(count-1)).toFixed(4))};
let scenes=read(SCENES,[]),plan=read(PLAN,{name:"Мой монтаж",aspect:"16:9",transition:"cut",showTitles:true,clips:[]}),assets=[],previewUrl=null,activePreviewClipId=null;
const AUDIO_START_MIGRATION="pwa-studio-audio-start-zero-v1";
if(localStorage.getItem(AUDIO_START_MIGRATION)!=="done"){
 let changed=false;
 for(const clip of plan.clips||[]){if(String(clip.kind||"").toLowerCase()==="audio"&&Number(clip.timelineStart||0)!==0){clip.timelineStart=0;changed=true}}
 if(changed)write(PLAN,plan);
 try{localStorage.setItem(AUDIO_START_MIGRATION,"done")}catch{}
}
const frameRateOf=clip=>{const value=Number(clip?.sourceFrameRate);return Number.isFinite(value)&&value>=1&&value<=240?value:null};
const frameStep=clip=>{const fps=frameRateOf(clip);return fps?Number((1/fps).toFixed(6)):0.01};
const snapToFrame=(value,fps)=>{const rate=Number(fps);const time=Number(value);if(!Number.isFinite(time))return 0;if(!Number.isFinite(rate)||rate<1||rate>240)return Number(Math.max(0,time).toFixed(2));return Number((Math.round(Math.max(0,time)*rate)/rate).toFixed(6))};
function normalizeTrimRange(startValue,endValue,durationValue,fps){
 const duration=Number(durationValue),rate=Number(fps),step=Number.isFinite(rate)&&rate>=1&&rate<=240?1/rate:0.01;
 if(!Number.isFinite(duration)||duration<=0)return null;
 let start=snapToFrame(startValue,rate),end=snapToFrame(endValue,rate);
 start=Math.max(0,Math.min(Math.max(0,duration-step),start));
 end=Math.max(start+step,Math.min(duration,end));
 if(end>duration)end=duration;
 if(!(end>start))return null;
 return {start:Number(start.toFixed(6)),end:Number(end.toFixed(6)),duration:Number((end-start).toFixed(6))};
}
async function detectClipFrameRate(clip,asset){
 if(frameRateOf(clip)||!asset?.file||!window.PWAStudioVideoExportRenderer?.loadLibrary)return frameRateOf(clip);
 let input;
 try{
  const library=await window.PWAStudioVideoExportRenderer.loadLibrary();
  input=new library.Input({formats:library.ALL_FORMATS,source:new library.BlobSource(asset.file)});
  const track=await input.getPrimaryVideoTrack();
  if(!track||typeof track.computeFrameRateMetrics!=="function")return null;
  const metrics=await track.computeFrameRateMetrics({targetPacketCount:256});
  const fps=Number(metrics?.bestGuessFrameRate);
  if(!Number.isFinite(fps)||fps<1||fps>240)return null;
  clip.sourceFrameRate=fps;asset.sourceFrameRate=fps;write(PLAN,plan);
  return fps;
 }catch{return null}finally{input?.dispose?.()}
}
const note=(id,msg)=>{const el=$(id);if(el)el.textContent=msg};
const showExportFeedback=message=>{note("editorTimelineStatus",message);if(/^Экспорт MP4 завершён\.|^Готово! Проект MP4/.test(message)){const capability=document.querySelector("[data-video-export-capability]");if(capability)capability.textContent="Экспорт MP4 успешно выполнен на этом устройстве.";}const inspector=$("editorInspector");if(!inspector)return;let box=$("editorExportFeedback");if(!box){box=document.createElement("div");box.id="editorExportFeedback";box.className="ve-export-feedback";inspector.append(box)}box.textContent=message;box.hidden=false;};
const download=(name,obj)=>{const u=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:"application/json"})),a=document.createElement("a");a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};
const persistScenes=()=>write(SCENES,scenes);
function resetForm(){ $("storySceneForm")?.reset();$("storySceneId").value="";$("storySceneDuration").value=10;$("storyFormHeading").textContent="Новая сцена";$("storySceneSubmit").textContent="＋ Добавить сцену";$("storySceneCancel").hidden=true;$("storyNextNumber").textContent=String(scenes.length+1).padStart(2,"0");}
function sceneItem(){return{id:$("storySceneId").value||uid(),title:$("storySceneTitle").value.trim(),location:$("storySceneLocation").value.trim(),duration:Math.max(1,Math.min(3600,Number($("storySceneDuration").value)||10)),action:$("storySceneAction").value.trim(),characters:$("storySceneCharacters").value.trim(),visual:$("storySceneVisual").value.trim(),dialogue:$("storySceneDialogue").value.trim()}}
function addToPlan(s){if(!plan.clips.some(c=>c.id===s.id))plan.clips.push({id:s.id,kind:"scene",title:s.title,duration:s.duration,description:s.action||""});write(PLAN,plan);renderTimeline()}
function editScene(id){const s=scenes.find(x=>x.id===id);if(!s)return;$("storySceneId").value=s.id;for(const [key,id2] of Object.entries({title:"storySceneTitle",location:"storySceneLocation",duration:"storySceneDuration",action:"storySceneAction",characters:"storySceneCharacters",visual:"storySceneVisual",dialogue:"storySceneDialogue"}))$(id2).value=s[key]??"";$("storyFormHeading").textContent="Редактировать сцену";$("storySceneSubmit").textContent="Сохранить изменения";$("storySceneCancel").hidden=false;$("storySceneForm").scrollIntoView({behavior:"smooth",block:"start"})}
function renderScenes(){
 const list=$("storySceneList");if(!list)return;
 $("storySceneCount").textContent=scenes.length;$("storyDuration").textContent=(scenes.reduce((n,s)=>n+(Number(s.duration)||0),0)/60).toFixed(1)+" мин";
 $("storyCharacterCount").textContent=new Set(scenes.flatMap(s=>(s.characters||"").split(",").map(x=>x.trim()).filter(Boolean))).size;
 $("storyNextNumber").textContent=String(scenes.length+1).padStart(2,"0");
 list.replaceChildren();if(!scenes.length){const e=document.createElement("div");e.className="studio-empty-state";e.textContent="Добавьте первую сцену.";list.append(e);return}
 scenes.forEach((s,i)=>{const card=document.createElement("article");card.className="story-card";const h=document.createElement("small");h.className="studio-muted";h.textContent="СЦЕНА "+String(i+1).padStart(2,"0");const title=document.createElement("h3");title.textContent=s.title;const meta=document.createElement("div");meta.className="story-meta";[s.location||"Локация не указана",secs(s.duration),s.characters||"Без персонажей"].forEach(v=>{const t=document.createElement("span");t.textContent=v;meta.append(t)});const desc=document.createElement("p");desc.textContent=s.action||"Описание пока не добавлено.";const actions=document.createElement("div");actions.className="story-card-actions";
 const btn=(label,fn,disabled=false)=>{const b=document.createElement("button");b.type="button";b.textContent=label;b.disabled=disabled;b.addEventListener("click",fn);actions.append(b)};
 btn("↑",()=>moveScene(i,-1),i===0);btn("↓",()=>moveScene(i,1),i===scenes.length-1);btn("Изменить",()=>editScene(s.id));btn("В монтаж",()=>{addToPlan(s);note("editorTimelineStatus","Сцена добавлена в монтажный план.")});btn("Удалить",()=>{scenes=scenes.filter(x=>x.id!==s.id);persistScenes();renderScenes();note("storySceneFeedback","Сцена удалена.")});
 card.append(h,title,meta,desc);if(s.visual){const p=document.createElement("p");p.textContent="Кадр: "+s.visual;card.append(p)}if(s.dialogue){const p=document.createElement("p");p.textContent="Звук: "+s.dialogue;card.append(p)}card.append(actions);list.append(card)});
}
function moveScene(i,d){const j=i+d;if(j<0||j>=scenes.length)return;[scenes[i],scenes[j]]=[scenes[j],scenes[i]];persistScenes();renderScenes()}
function savePlan(){plan.name=$("editorProjectName").value.trim()||"Мой монтаж";plan.aspect=$("editorAspect").value;plan.transition=$("editorTransition").value;plan.showTitles=$("editorShowTitles").checked;write(PLAN,plan)}
function renderTimeline(){
 const groups={video:$("editorVideoTrack"),audio:$("editorAudioTrack"),title:$("editorTitleTrack")};Object.values(groups).forEach(n=>n?.replaceChildren());
 const empty=(n,t)=>{if(!n)return;const s=document.createElement("span");s.className="studio-muted";s.textContent=t;n.append(s)};
 const render=(node,items,kind)=>{
  if(!node)return;
  if(!items.length){empty(node,kind==="audio"?"Аудиодорожка пока пуста":kind==="title"?"Титры появятся из названий сцен":"Добавьте сцены или видеофайлы");return}
  let cursor=0;
  items.forEach((c,i)=>{
   if(!Number.isFinite(Number(c.timelineStart))||Number(c.timelineStart)<0)c.timelineStart=cursor;
   const timelineStart=Math.max(0,Number(c.timelineStart)||0),durationValue=Math.max(1,Math.min(3600,Number(c.duration)||10)),repeatCount=Math.max(1,Math.min(10,Number(c.repeatCount)||1)),repeatPause=Math.max(0,Math.min(10,Number(c.repeatPause)||0)),effectiveDuration=effectiveClipDuration(c);
   const box=document.createElement("div");box.className="timeline-clip "+(kind==="audio"?"audio":"");
   box.style.setProperty("--clip-start",String(timelineStart));box.style.setProperty("--clip-duration",String(effectiveDuration));
   const dragHandle=document.createElement("span");dragHandle.className="timeline-drag-handle";dragHandle.textContent="⠿ Перетащить";dragHandle.setAttribute("role","button");dragHandle.setAttribute("tabindex","0");dragHandle.setAttribute("aria-label","Переместить клип "+c.title+" по временной шкале");dragHandle.addEventListener("pointerdown",event=>{if(event.button!==undefined&&event.button!==0)return;event.preventDefault();const startX=event.clientX,initialStart=timelineStart;dragHandle.setPointerCapture?.(event.pointerId);box.classList.add("is-dragging");const move=moveEvent=>{if(moveEvent.pointerId!==event.pointerId)return;const next=window.PWAStudioTimelineComposition.timelineStartFromPointer(initialStart,moveEvent.clientX-startX,12);box.style.marginLeft=(next*12)+"px"};const finish=endEvent=>{if(endEvent.pointerId!==event.pointerId)return;dragHandle.removeEventListener("pointermove",move);dragHandle.removeEventListener("pointerup",finish);dragHandle.removeEventListener("pointercancel",cancel);box.classList.remove("is-dragging");if(endEvent.type==="pointerup"){const next=window.PWAStudioTimelineComposition.timelineStartFromPointer(initialStart,endEvent.clientX-startX,12);const target=plan.clips.find(x=>x.id===c.id);if(target){target.timelineStart=next;write(PLAN,plan)}}renderTimeline()};const cancel=cancelEvent=>{if(cancelEvent.pointerId!==event.pointerId)return;dragHandle.removeEventListener("pointermove",move);dragHandle.removeEventListener("pointerup",finish);dragHandle.removeEventListener("pointercancel",cancel);box.classList.remove("is-dragging");renderTimeline()};dragHandle.addEventListener("pointermove",move);dragHandle.addEventListener("pointerup",finish);dragHandle.addEventListener("pointercancel",cancel)});dragHandle.addEventListener("keydown",event=>{if(event.key!=="ArrowLeft"&&event.key!=="ArrowRight")return;event.preventDefault();const target=plan.clips.find(x=>x.id===c.id);if(!target)return;target.timelineStart=window.PWAStudioTimelineComposition.timelineStartFromPointer(timelineStart,(event.key==="ArrowRight"?1:-1)*12,12);write(PLAN,plan);renderTimeline()});
   const b=document.createElement("b");b.textContent=c.title;
   const sm=document.createElement("small");sm.textContent=(c.kind==="scene"?"Сцена":c.kind==="audio"?"Аудио":"Видео")+" · "+secs(timelineStart)+"–"+secs(timelineStart+effectiveDuration);if(repeatCount>1)sm.textContent+=" · ×"+repeatCount+" воспроизведений";if(repeatPause>0)sm.textContent+=" · пауза "+repeatPause+" сек.";
   const positionLabel=document.createElement("label");positionLabel.className="timeline-position-control";positionLabel.textContent="Позиция, сек.";
   const position=document.createElement("input");position.type="number";position.min="0";position.max="86400";position.step="0.1";position.inputMode="decimal";position.value=String(Number(timelineStart.toFixed(2)));position.setAttribute("aria-label","Позиция на шкале: "+c.title);
   position.addEventListener("change",()=>{const target=plan.clips.find(x=>x.id===c.id);if(!target)return;target.timelineStart=Math.max(0,Math.min(86400,Number(position.value)||0));write(PLAN,plan);renderTimeline()});positionLabel.append(position);
   const durationLabel=document.createElement("label");durationLabel.className="timeline-duration-control";durationLabel.textContent="Длительность, сек.";
   const duration=document.createElement("input");duration.type="number";duration.min="1";duration.max="3600";duration.step="1";duration.inputMode="numeric";duration.setAttribute("aria-label","Длительность: "+c.title);duration.value=String(durationValue);
   duration.addEventListener("change",()=>{const next=Math.max(1,Math.min(3600,Math.round(Number(duration.value)||1)));const target=plan.clips.find(x=>x.id===c.id);if(!target)return;target.duration=next;write(PLAN,plan);renderTimeline()});durationLabel.append(duration);
   const actions=document.createElement("div");
   const mk=(t,fn,disabled=false)=>{const x=document.createElement("button");x.type="button";x.textContent=t;x.disabled=disabled;x.addEventListener("click",fn);actions.append(x)};
   mk("←",()=>moveClip(c.id,-1),i===0);mk("→",()=>moveClip(c.id,1),i===items.length-1);
   if(c.kind==="video"){
    const splitButton=document.createElement("button");splitButton.type="button";splitButton.textContent="✂ Разделить";splitButton.title="Разделить клип на две равные части";splitButton.addEventListener("click",()=>splitVideoClip(c.id));actions.append(splitButton);
    const exportButton=document.createElement("button");exportButton.type="button";exportButton.textContent="Экспорт MP4";exportButton.addEventListener("click",()=>exportVideoClip(c));actions.append(exportButton);
    const trim=document.createElement("div");trim.className="timeline-trim-controls";
    const makePoint=(label,key,fallback)=>{const wrap=document.createElement("label");wrap.textContent=label;const input=document.createElement("input");input.type="number";input.min="0";input.max=String(Number(c.sourceDuration)||3600);input.step=String(frameStep(c));input.value=String(Math.max(0,Number(c[key]??fallback)||0));input.setAttribute("aria-label",label+": "+c.title);input.addEventListener("change",()=>{const target=plan.clips.find(x=>x.id===c.id);if(!target)return;const max=Number(target.sourceDuration)||3600;const range=normalizeTrimRange(key==="trimStart"?input.value:target.trimStart,key==="trimEnd"?input.value:target.trimEnd||max,max,frameRateOf(target));if(!range){note("editorTimelineStatus","Некорректные границы фрагмента. Проверьте начало и конец.");renderTimeline();return}target.trimStart=range.start;target.trimEnd=range.end;target.duration=range.duration;write(PLAN,plan);renderTimeline()});wrap.append(input);trim.append(wrap)};
    makePoint("Начало, сек.","trimStart",0);makePoint("Конец, сек.","trimEnd",Number(c.sourceDuration)||Number(c.duration)||10);
    const rangeInfo=document.createElement("small");rangeInfo.className="timeline-trim-range";const rangeStart=Math.max(0,Number(c.trimStart)||0),rangeEnd=Number(c.trimEnd)||Number(c.sourceDuration)||Number(c.duration)||10;rangeInfo.textContent="Выбранный отрезок: "+rangeStart.toFixed(2)+"–"+rangeEnd.toFixed(2)+" сек. · "+Math.max(0,rangeEnd-rangeStart).toFixed(2)+" сек.";trim.append(rangeInfo);
    const repeatBox=document.createElement("div");repeatBox.className="timeline-repeat-controls";
    const repeatHeading=document.createElement("b");repeatHeading.textContent="Повторение";repeatBox.append(repeatHeading);
    const repeatCountLabel=document.createElement("label");repeatCountLabel.textContent="Всего воспроизведений";
    const repeatCount=document.createElement("select");repeatCount.setAttribute("aria-label","Количество воспроизведений: "+c.title);
    [[1,"1 · один раз"],[2,"2 · два раза"],[3,"3 раза"],[5,"5 раз"],[10,"10 раз"]].forEach(([value,label])=>{const option=document.createElement("option");option.value=String(value);option.textContent=label;repeatCount.append(option)});
    repeatCount.value=String(Math.max(1,Math.min(10,Number(c.repeatCount)||1)));
    repeatCount.addEventListener("change",()=>{const target=plan.clips.find(x=>x.id===c.id);if(!target)return;target.repeatCount=Number(repeatCount.value);write(PLAN,plan);renderTimeline()});repeatCountLabel.append(repeatCount);
    const repeatPauseLabel=document.createElement("label");repeatPauseLabel.textContent="Пауза между повторами, сек.";
    const repeatPause=document.createElement("input");repeatPause.type="number";repeatPause.min="0";repeatPause.max="10";repeatPause.step="0.5";repeatPause.inputMode="decimal";repeatPause.value=String(Math.max(0,Math.min(10,Number(c.repeatPause)||0)));repeatPause.setAttribute("aria-label","Пауза между повторами: "+c.title);
    repeatPause.addEventListener("change",()=>{const target=plan.clips.find(x=>x.id===c.id);if(!target)return;const value=Number(repeatPause.value);if(!Number.isFinite(value)||value<0||value>10){note("editorTimelineStatus","Пауза должна быть от 0 до 10 секунд.");renderTimeline();return}target.repeatPause=value;write(PLAN,plan);renderTimeline()});repeatPauseLabel.append(repeatPause);
    const repeatScopeLabel=document.createElement("label");repeatScopeLabel.textContent="Повторять";
    const repeatScope=document.createElement("select");repeatScope.setAttribute("aria-label","Область повторения: "+c.title);
    [["fragment","Выбранный фрагмент"],["full","Весь клип"]].forEach(([value,label])=>{const option=document.createElement("option");option.value=value;option.textContent=label;repeatScope.append(option)});
    repeatScope.value=c.repeatScope==="full"?"full":"fragment";
    repeatScope.addEventListener("change",()=>{const target=plan.clips.find(x=>x.id===c.id),asset=assets.find(x=>x.id===c.id);if(!target)return;const duration=Number(target.sourceDuration||asset?.duration)||0;if(repeatScope.value==="full"){if(!duration){note("editorTimelineStatus","Сначала дождитесь определения длительности исходного видео.");renderTimeline();return}target.trimStart=0;target.trimEnd=duration;target.duration=duration;target.repeatScope="full"}else{target.repeatScope="fragment";if(!Number.isFinite(Number(target.trimEnd))||Number(target.trimEnd)<=Number(target.trimStart||0)){target.trimStart=0;target.trimEnd=duration||Number(target.duration)||1;target.duration=target.trimEnd}}write(PLAN,plan);renderTimeline()});
    const repeatHint=document.createElement("small");repeatHint.textContent="Количество — общее число проигрываний; 0 сек. = склейка без паузы. Повторы попадут в MP4.";repeatBox.append(repeatCountLabel,repeatPauseLabel,repeatScopeLabel,repeatHint);box.append(repeatBox);
    mk("▶ Фрагмент",()=>playClipPreview(c.id),!assets.some(a=>a.id===c.id));mk("Начало ←",()=>markClipPoint(c.id,"trimStart"),!assets.some(a=>a.id===c.id));mk("Конец ←",()=>markClipPoint(c.id,"trimEnd"),!assets.some(a=>a.id===c.id));
    mk("↺ Сбросить обрезку",()=>resetClipTrim(c.id),!assets.some(a=>a.id===c.id));box.append(trim);
   }
   if(c.kind==="audio"){
    const repeatBox=document.createElement("div");repeatBox.className="timeline-repeat-controls";
    const heading=document.createElement("b");heading.textContent="Повторение аудио";repeatBox.append(heading);
    const countLabel=document.createElement("label");countLabel.textContent="Всего воспроизведений";
    const count=document.createElement("select");count.setAttribute("aria-label","Количество воспроизведений аудио: "+c.title);
    [[1,"1 · один раз"],[2,"2 · два раза"],[3,"3 раза"],[5,"5 раз"],[10,"10 раз"]].forEach(([value,label])=>{const option=document.createElement("option");option.value=String(value);option.textContent=label;count.append(option)});
    count.value=String(Math.max(1,Math.min(10,Number(c.repeatCount)||1)));
    count.addEventListener("change",()=>{const target=plan.clips.find(x=>x.id===c.id);if(!target)return;target.repeatCount=Number(count.value);write(PLAN,plan);renderTimeline()});countLabel.append(count);
    const pauseLabel=document.createElement("label");pauseLabel.textContent="Пауза между повторами, сек.";
    const pause=document.createElement("input");pause.type="number";pause.min="0";pause.max="10";pause.step="0.5";pause.inputMode="decimal";pause.value=String(Math.max(0,Math.min(10,Number(c.repeatPause)||0)));pause.setAttribute("aria-label","Пауза между повторами аудио: "+c.title);
    pause.addEventListener("change",()=>{const target=plan.clips.find(x=>x.id===c.id);if(!target)return;const value=Number(pause.value);if(!Number.isFinite(value)||value<0||value>10){note("editorTimelineStatus","Пауза должна быть от 0 до 10 секунд.");renderTimeline();return}target.repeatPause=value;write(PLAN,plan);renderTimeline()});pauseLabel.append(pause);
    const hint=document.createElement("small");hint.textContent="Звуковой материал повторится в итоговом MP4 вместе с монтажной последовательностью.";
    repeatBox.append(countLabel,pauseLabel,hint);box.append(repeatBox);
   }
   const removeButton=document.createElement("button");removeButton.type="button";removeButton.className="timeline-remove-button";removeButton.textContent="Удалить";removeButton.setAttribute("aria-label","Удалить "+c.title+" из монтажной последовательности");removeButton.addEventListener("click",()=>{plan.clips=plan.clips.filter(x=>x.id!==c.id);write(PLAN,plan);renderTimeline();renderAssets()});actions.append(removeButton);actions.className="timeline-clip-actions";
   box.append(dragHandle,b,sm,positionLabel,durationLabel,actions);node.append(box);
   cursor=Math.max(cursor,timelineStart+effectiveDuration);
  });
 };
 const video=plan.clips.filter(c=>c.kind!=="audio"),audio=plan.clips.filter(c=>c.kind==="audio"),titles=plan.clips.filter(c=>c.kind==="scene"&&c.title);
 render(groups.video,video,"video");render(groups.audio,audio,"audio");render(groups.title,titles,"title");
 const end=Math.max(0,...plan.clips.map(c=>(Number(c.timelineStart)||0)+effectiveClipDuration(c)));
 note("editorTimelineStatus",plan.clips.length+" элементов · "+secs(end)+" общей длительности. Позиции сохраняются локально.");
}
function moveClip(id,d){const i=plan.clips.findIndex(c=>c.id===id),j=i+d;if(i<0||j<0||j>=plan.clips.length)return;[plan.clips[i],plan.clips[j]]=[plan.clips[j],plan.clips[i]];write(PLAN,plan);renderTimeline()}
async function splitVideoClip(id){
 const clip=plan.clips.find(item=>item.id===id),asset=assets.find(item=>item.id===id);
 if(!clip||!asset?.file||String(clip.kind).toLowerCase()!=="video")return;
 try{
  let sourceDuration=Number(clip.sourceDuration||asset.duration)||0;
  if(!sourceDuration){
   const library=await window.PWAStudioVideoExportRenderer.loadLibrary();
   const input=new library.Input({formats:library.ALL_FORMATS,source:new library.BlobSource(asset.file)});
   try{sourceDuration=Number(await input.computeDuration())}finally{input.dispose?.()}
  }
  if(!Number.isFinite(sourceDuration)||sourceDuration<=0)throw new Error("Не удалось определить длительность видео.");
  const start=Math.max(0,Number(clip.trimStart)||0);
  const end=Number(clip.trimEnd)||sourceDuration;
  const ranges=window.PWAStudioTimelineComposition.splitClipRange(start,end);
  if(!ranges)throw new Error("Клип слишком короткий для разделения на две части.");
  const [firstRange,secondRange]=ranges;const split=firstRange.end;
  const cloneId=uid(),cloneName=asset.name.replace(/(\.[^.]+)?$/, " — часть 2$1");
  const clone={...asset,id:cloneId,name:cloneName,duration:sourceDuration,file:asset.file};
  if(!mediaStorage)throw new Error("Локальное хранилище недоступно для сохранения второй части.");
  await mediaStorage.save(cloneId,asset.file,{name:cloneName,type:asset.file.type||"video/mp4",role:"split-source"});
  const timelineStart=Math.max(0,Number(clip.timelineStart)||0);
  clip.sourceDuration=sourceDuration;clip.trimStart=firstRange.start;clip.trimEnd=firstRange.end;clip.duration=Number((firstRange.end-firstRange.start).toFixed(3));
  const second={...clip,id:cloneId,title:cloneName,trimStart:secondRange.start,trimEnd:secondRange.end,duration:Number((secondRange.end-secondRange.start).toFixed(3)),timelineStart:Number((timelineStart+firstRange.end-firstRange.start).toFixed(3))};
  assets.push(clone);plan.clips.splice(plan.clips.indexOf(clip)+1,0,second);write(PLAN,plan);renderAssets();renderTimeline();
  note("editorTimelineStatus","Готово: клип разделён на две части. Обе части можно перемещать и обрезать отдельно.");
 }catch(error){showExportFeedback(error.message||"Не удалось разделить клип.");}
}
function closeVideoGaps(){
 const videos=plan.clips
  .map((clip,index)=>({clip,index}))
  .filter(item=>String(item.clip.kind||"").toLowerCase()==="video")
  .sort((a,b)=>(Number(a.clip.timelineStart)||0)-(Number(b.clip.timelineStart)||0)||a.index-b.index);
 if(!videos.length){showExportFeedback("Сначала добавьте видео в монтажную последовательность.");return}
 let cursor=0;
 let moved=0;
 for(const {clip} of videos){
  const start=Math.max(0,Number(clip.trimStart)||0);
  const rawEnd=clip.trimEnd===undefined||clip.trimEnd===null||clip.trimEnd===""?NaN:Number(clip.trimEnd);
  const end=Number.isFinite(rawEnd)&&rawEnd>start?rawEnd:start+Math.max(0.1,Number(clip.duration)||0.1);
  const duration=Number((end-start).toFixed(3));
  const next=Number(cursor.toFixed(3));
  if(Math.abs((Number(clip.timelineStart)||0)-next)>0.001)moved++;
  clip.timelineStart=next;
  clip.duration=duration;
  cursor+=duration;
 }
 write(PLAN,plan);
 renderTimeline();
 const message=moved
  ?"Готово: "+moved+" видеоклип(а) перемещены вплотную. Музыкальная дорожка не менялась."
  :"Промежутков между видео уже нет. Музыкальная дорожка не менялась.";
 showExportFeedback(message);
}
function renderAssets(){const list=$("editorAssetList");if(!list)return;$("editorAssetCount").textContent=assets.length;list.replaceChildren();if(!assets.length){const e=document.createElement("div");e.className="studio-empty-state";e.textContent="Импортируйте видео, изображения или звук.";list.append(e);return}
 assets.forEach(a=>{const row=document.createElement("div");row.className="editor-asset";const icon=document.createElement("span");icon.textContent=a.kind==="video"?"▶":a.kind==="audio"?"♫":"▧";const copy=document.createElement("div");copy.className="editor-asset-copy";const name=document.createElement("b");name.textContent=a.name;const size=document.createElement("small");size.textContent=a.kind.toUpperCase()+" · "+Math.round(a.size/1024)+" КБ"+(a.isRendered?" · ГОТОВЫЙ ПРОЕКТ":"");copy.append(name,size);const actions=document.createElement("div");actions.className="editor-asset-actions";const preview=document.createElement("button");preview.type="button";preview.textContent="Просмотр";preview.addEventListener("click",event=>{event.preventDefault();event.stopPropagation();showAsset(a);const media=document.querySelector("#editorPreview video, #editorPreview audio");if(media){const playback=media.play();if(playback&&typeof playback.catch==="function")playback.catch(()=>{note("editorPreviewCaption",a.name+" · предпросмотр готов. Нажмите ▶ на плеере, если браузер запретил автоматический запуск.");note("editorImportStatus","Браузер не разрешил автоматическое воспроизведение. Нажмите ▶ в окне предпросмотра.")})}});const add=document.createElement("button");add.type="button";add.className="editor-asset-add";const alreadyAdded=plan.clips.some(c=>c.id===a.id);add.textContent=alreadyAdded?"✓ В монтаже":a.kind==="image"?"Изображения — следующий этап":"＋ Добавить в монтаж";add.disabled=alreadyAdded||a.kind==="image";add.title=a.kind==="image"?"Изображения уже доступны в материалах и предпросмотре; добавление изображения на монтажную шкалу появится после реализации рендера.":"";add.addEventListener("click",()=>{if(!plan.clips.some(c=>c.id===a.id)){plan.clips.push({id:a.id,kind:a.kind,title:a.name,duration:10,...(String(a.kind||"").toLowerCase()==="audio"?{timelineStart:0}:{})});write(PLAN,plan);renderAssets();renderTimeline();note("editorTimelineStatus","Материал добавлен в монтажный план.")}});actions.append(preview,add);if(a.kind==="video"){const exportButton=document.createElement("button");exportButton.type="button";exportButton.className="editor-asset-export";exportButton.textContent=a.isRendered?"↓ Скачать файл":"↓ Скачать MP4";exportButton.addEventListener("click",()=>{if(a.isRendered){const url=URL.createObjectURL(a.file),link=document.createElement("a");link.href=url;link.download=a.name;link.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}else exportVideoClip({id:a.id,title:a.name,exportButton})});actions.append(exportButton)}const deleteButton=document.createElement("button");deleteButton.type="button";deleteButton.className="editor-asset-delete";deleteButton.textContent="Удалить";deleteButton.setAttribute("aria-label","Удалить файл "+a.name+" из материалов");deleteButton.addEventListener("click",()=>removeAsset(a.id));actions.append(deleteButton);row.append(icon,copy,actions);list.append(row)})
}
async function removeAsset(id){const asset=assets.find(item=>item.id===id);if(!asset)return;if(!confirm("Удалить файл «"+asset.name+"» из материалов и локального хранилища устройства?"))return;const preview=$("editorPreview");if(preview&&previewUrl){const media=preview.querySelector("video,audio");if(media){media.pause();media.removeAttribute("src");media.load()}preview.replaceChildren();URL.revokeObjectURL(previewUrl);previewUrl=null;note("editorPreviewCaption","Файл удалён.")}activePreviewClipId=activePreviewClipId===id?null:activePreviewClipId;assets=assets.filter(item=>item.id!==id);plan.clips=plan.clips.filter(clip=>clip.id!==id);write(PLAN,plan);try{await mediaStorage?.remove(id);note("editorImportStatus","Файл удалён из материалов и локального хранилища устройства.")}catch(error){note("editorImportStatus","Файл удалён из текущего списка, но не удалось очистить локальное хранилище: "+error.message)}renderAssets();renderTimeline()}
function showAsset(a){
 const stage=$("editorPreview");
 const previousUrl=previewUrl;
 const previousMedia=stage?.querySelector("video,audio");
 if(previousMedia){previousMedia.pause();previousMedia.removeAttribute("src");previousMedia.load()}
 if(previousUrl){URL.revokeObjectURL(previousUrl);previewUrl=null}
 if(!stage)return;
 previewUrl=URL.createObjectURL(a.file);
 stage.dataset.previewAssetId=a.id;
 stage.replaceChildren();
 const el=document.createElement(a.kind==="video"?"video":a.kind==="audio"?"audio":"img");
 if(a.kind!=="image"){
  el.controls=true;
  el.preload="metadata";
  if(a.kind==="video"){el.playsInline=true;el.setAttribute("playsinline","");el.setAttribute("webkit-playsinline","")}
 }else el.alt=a.name;
 el.addEventListener("error",()=>{
  const mediaError=el.error;
  const code=mediaError?.code||0;
  const reasons={1:"воспроизведение прервано",2:"ошибка чтения локального файла",3:"ошибка декодирования видео/аудио",4:"формат или кодек не поддерживается браузером"};
  const detail=reasons[code]||"неизвестная ошибка медиаплеера";
  const message="Не удалось воспроизвести файл: "+detail+" (код "+code+").";
  note("editorPreviewCaption",a.name+" · "+message);
  note("editorImportStatus",message+" Файл остаётся только на устройстве.");
 });
 el.addEventListener("loadedmetadata",()=>{
  if(a.kind==="video"&&Number.isFinite(el.duration))a.duration=el.duration;
  note("editorPreviewCaption",a.name+" · "+(a.kind==="video"?"видео готово к воспроизведению · ":"")+"локально");
 });
 el.src=previewUrl;
 stage.append(el);
 if(a.kind!=="image")el.load();
 note("editorPreviewCaption",a.name+" · загрузка локального предпросмотра…");
}
function playClipPreview(id){
 const clip=plan.clips.find(x=>x.id===id),asset=assets.find(x=>x.id===id);
 if(!clip||!asset||asset.kind!=="video"){
  note("editorTimelineStatus","Для просмотра фрагмента сначала добавьте видео в монтаж.");
  return;
 }
 const stage=$("editorPreview");
 let video=stage?.querySelector("video");
 if(activePreviewClipId===id&&video&&!video.paused){
  activePreviewClipId=null;
  if(previewLoopTimer){clearTimeout(previewLoopTimer);previewLoopTimer=null;}
  video.pause();
  note("editorTimelineStatus","Повтор предпросмотра остановлен.");
  note("editorPreviewCaption",asset.name+" · просмотр остановлен");
  return;
 }
 activePreviewClipId=id;
 if(!video||stage.dataset.previewAssetId!==id){showAsset(asset);video=stage?.querySelector("video");}
 if(!video){note("editorTimelineStatus","Не удалось открыть видеоплеер предпросмотра.");return;}
 const start=Math.max(0,Number(clip.trimStart)||0);
 const end=Math.max(start+0.01,Number(clip.trimEnd)||Number(asset.duration)||Number(clip.sourceDuration)||Number(clip.duration)||10);
 const total=Math.max(1,Math.min(10,Math.floor(Number(clip.repeatCount)||1)));
 const pauseMs=Math.max(0,Math.min(10,Number(clip.repeatPause)||0))*1000;
 let completed=0,finished=false;
 const seek=()=>{try{video.currentTime=Math.min(start,Math.max(0,(video.duration||end)-0.05));}catch(error){note("editorTimelineStatus","Не удалось перейти к началу фрагмента: "+error.message);}};
 const finish=()=>{
  finished=true;video.pause();seek();activePreviewClipId=null;
  note("editorPreviewCaption",asset.name+" · просмотр завершён · "+completed+" из "+total+" повторов");
  note("editorTimelineStatus","Предпросмотр фрагмента завершён. Границы обрезки сохранены.");
 };
 const playNext=()=>{
  if(activePreviewClipId!==id||finished)return;
  seek();
  try{const result=video.play();if(result&&typeof result.catch==="function")result.catch(error=>{if(activePreviewClipId===id){finish();note("editorTimelineStatus","Не удалось продолжить предпросмотр: "+error.message);}});}
  catch(error){finish();note("editorTimelineStatus","Не удалось продолжить предпросмотр: "+error.message);}
 };
 const seekToStart=()=>{
  if(activePreviewClipId!==id||finished)return;
  if(Number.isFinite(video.duration)&&video.duration>0){
   asset.duration=video.duration;clip.sourceDuration=video.duration;
   if(!clip.trimEnd)clip.trimEnd=video.duration;
   write(PLAN,plan);
  }
  seek();
 };
 if(video.readyState>=1)seekToStart();else video.addEventListener("loadedmetadata",seekToStart,{once:true});
 video.ontimeupdate=()=>{
  if(activePreviewClipId!==id||finished)return;
  const stop=Math.min(Number(clip.trimEnd)||Number(asset.duration)||end,Number(video.duration)||Infinity);
  if(video.currentTime+0.015>=stop){
   completed++;video.pause();
   if(completed>=total){finish();return;}
   note("editorPreviewCaption",asset.name+" · повтор "+completed+" из "+total+" завершён");
   note("editorTimelineStatus","Следующий повтор через "+(pauseMs/1000)+" сек. …");
   if(previewLoopTimer)clearTimeout(previewLoopTimer);
   previewLoopTimer=setTimeout(()=>{previewLoopTimer=null;playNext();},pauseMs);
  }
 };
 note("editorTimelineStatus","Запускаю фрагмент "+start.toFixed(2)+"–"+end.toFixed(2)+" сек. · "+total+" повтор(а/ов) …");
 note("editorPreviewCaption",asset.name+" · запуск предпросмотра…");
 let playback;
 try{playback=video.play();}
 catch(error){activePreviewClipId=null;note("editorPreviewCaption",asset.name+" · не удалось запустить: "+error.message);note("editorTimelineStatus","Браузер не запустил видео. Проверьте поддержку формата.");return;}
 if(playback&&typeof playback.then==="function"){
  playback.then(()=>{
   if(activePreviewClipId!==id)return;
   note("editorPreviewCaption",asset.name+" · повтор 1 из "+total+" · "+start.toFixed(2)+"–"+end.toFixed(2)+" сек. · локально");
   note("editorTimelineStatus","Воспроизведение фрагмента началось.");
  }).catch(error=>{
   if(activePreviewClipId===id){activePreviewClipId=null;note("editorPreviewCaption",asset.name+" · запуск не выполнен: "+(error.name==="NotAllowedError"?"браузер заблокировал автоматическое воспроизведение":error.message));note("editorTimelineStatus","Не удалось запустить фрагмент. Нажмите ▶ в окне предпросмотра.");}
  });
 }
 detectClipFrameRate(clip,asset).then(fps=>{
  if(fps&&activePreviewClipId===id){renderTimeline();note("editorTimelineStatus","Частота исходника определена: "+fps.toFixed(3)+" кадр/с. Обрезка покадровая.");}
 });
}
async function resetClipTrim(id){
 const clip=plan.clips.find(item=>item.id===id),asset=assets.find(item=>item.id===id);
 if(!clip||!asset||String(clip.kind||"").toLowerCase()!=="video")return;
 let duration=Number(clip.sourceDuration)||Number(asset.duration)||0;
 const stage=$("editorPreview"),currentVideo=stage?.querySelector("video");
 if(!duration&&currentVideo&&stage.dataset.previewAssetId===id&&Number.isFinite(currentVideo.duration))duration=currentVideo.duration;
 if(!duration){
  let url=null,probe=null;
  try{
   url=URL.createObjectURL(asset.file);probe=document.createElement("video");probe.preload="metadata";
   duration=await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(new Error("Истекло время определения длительности видео.")),15000);
    probe.onloadedmetadata=()=>{clearTimeout(timer);resolve(Number(probe.duration)||0)};
    probe.onerror=()=>{clearTimeout(timer);reject(new Error("Не удалось прочитать длительность исходного видео."))};
    probe.src=url;probe.load();
   });
  }catch{note("editorTimelineStatus","Не удалось определить длительность исходного видео. Откройте предпросмотр и повторите сброс.");return}
  finally{if(probe){probe.pause();probe.removeAttribute("src");probe.load()}if(url)URL.revokeObjectURL(url)}
 }
 if(!Number.isFinite(duration)||duration<=0){note("editorTimelineStatus","Не удалось определить длительность исходника. Откройте предпросмотр и повторите сброс.");return}
 clip.sourceDuration=duration;asset.duration=duration;clip.trimStart=0;clip.trimEnd=duration;clip.duration=Number(duration.toFixed(6));
 write(PLAN,plan);renderTimeline();
 note("editorTimelineStatus","Обрезка сброшена: выбран весь исходный ролик от 0 до "+duration.toFixed(2)+" сек. Изменения сохранены локально.");
}
function markClipPoint(id,key){const video=$("editorPreview")?.querySelector("video"),clip=plan.clips.find(x=>x.id===id);if(!video||!clip||activePreviewClipId!==id){note("editorTimelineStatus","Сначала откройте предпросмотр этого видео. Нажмите Play, дождитесь нужного кадра, поставьте видео на паузу и только затем задайте границу.");return}const fps=frameRateOf(clip),t=snapToFrame(Math.max(0,Math.min(Number(video.duration)||3600,video.currentTime||0)),fps);const max=Number(video.duration)||Number(clip.sourceDuration)||3600;const currentStart=Number(clip.trimStart)||0,currentEnd=Number(clip.trimEnd)||max;const frame=fps?1/fps:0.01;if(key==="trimStart"&&t>=currentEnd-frame/2){note("editorTimelineStatus","Начало нельзя поставить здесь: оно должно быть раньше конца. Перемотайте видео на нужный кадр внутри фрагмента, поставьте на паузу и нажмите «Начало ←».");return}if(key==="trimEnd"&&t<=currentStart+frame/2){note("editorTimelineStatus","Конец нельзя ставить в начале видео: получится фрагмент длиной в один кадр. Воспроизведите видео до нужного места, поставьте на паузу и нажмите «Конец ←».");return}const range=normalizeTrimRange(key==="trimStart"?t:currentStart,key==="trimEnd"?t:currentEnd,max,fps);if(!range){note("editorTimelineStatus","Не удалось установить границу фрагмента.");return}clip.trimStart=range.start;clip.trimEnd=range.end;clip.sourceDuration=max;clip.duration=range.duration;write(PLAN,plan);renderTimeline();note("editorTimelineStatus",(key==="trimStart"?"Начало фрагмента установлено: ":"Конец фрагмента установлен: ")+t.toFixed(3)+" сек. · длительность "+clip.duration.toFixed(3)+" сек.")}
$("storySceneForm")?.addEventListener("submit",e=>{e.preventDefault();const s=sceneItem();if(!s.title)return;const i=scenes.findIndex(x=>x.id===s.id);if(i>=0)scenes[i]=s;else scenes.push(s);persistScenes();renderScenes();resetForm();note("storySceneFeedback","Сцена сохранена в этом браузере.")});
$("storySceneCancel")?.addEventListener("click",resetForm);
$("storyClearAll")?.addEventListener("click",()=>{if(scenes.length&&confirm("Удалить все сцены из локального сценария?")){scenes=[];persistScenes();renderScenes();resetForm();note("storySceneFeedback","Сценарий очищен.")}});
$("storySendToEditor")?.addEventListener("click",()=>{scenes.forEach(addToPlan);document.querySelector('[data-view="editor"]')?.click()});
$("storyExport")?.addEventListener("click",()=>download("pwa-studio-storyboard.json",{title:"Сценарий PWA Studio",scenes}));
async function exportVideoClip(clip){
 const asset=assets.find(item=>item.id===clip.id);
 if(!asset||asset.kind!=="video"){note("editorTimelineStatus","Исходное видео не найдено. Импортируйте его заново.");return}
 if(!window.PWAStudioVideoExportRenderer){note("editorTimelineStatus","Модуль экспорта MP4 не подключён.");return}
 const controller=new AbortController();
 const button=clip.exportButton||[...document.querySelectorAll("#editorVideoTrack button")].find(el=>el.textContent==="Экспорт MP4"&&el.closest(".timeline-clip")?.querySelector("b")?.textContent===clip.title);
 const originalButtonText=button?.textContent||"Экспорт MP4";
 if(button){button.disabled=true;button.textContent="Экспорт…"}
 const cancel=document.createElement("button");cancel.type="button";cancel.textContent="Отменить экспорт";cancel.addEventListener("click",()=>controller.abort());
 const updateExportStatus=message=>{note("editorTimelineStatus",message);const status=$("editorTimelineStatus");if(status&&!controller.signal.aborted)status.append(" ",cancel)};
 updateExportStatus("Подготовка локального MP4…");
 try{
  await window.PWAStudioVideoExportRenderer.exportClip({file:asset.file,fileName:clip.title,trimStart:clip.trimStart,trimEnd:clip.trimEnd,signal:controller.signal,onProgress:value=>updateExportStatus("Экспорт MP4: "+Math.round(value*100)+"%"),onStatus:updateExportStatus});
  note("editorTimelineStatus","MP4 сохранён на устройство. Исходник не отправлялся на сервер.");
 }catch(error){note("editorTimelineStatus",error.message||"Не удалось экспортировать MP4.");}
 finally{cancel.remove();if(button){button.disabled=false;button.textContent=originalButtonText}}
}
const mediaStorage=window.PWAStudioVideoExportStorage?.createMediaStorage();
async function restoreLocalMedia(){
 if(!mediaStorage)return;
 try{
  const records=await mediaStorage.list();
  for(const record of records){
   const stored=await mediaStorage.get(record.id);
   if(stored?.blob&&!assets.some(asset=>asset.id===stored.id)){
    assets.push({id:stored.id,name:stored.name,size:stored.size,kind:stored.type.startsWith("video/")?"video":stored.type.startsWith("audio/")?"audio":"image",file:stored.blob,isRendered:stored.role==="rendered-project"});
   }
  }
  renderAssets();
  // Timeline initially renders before IndexedDB restoration completes.
  // Re-render it after assets are restored so clip actions (including
  // "▶ Фрагмент") are enabled and bound to the restored local files.
  renderTimeline();
  if(records.length)note("editorImportStatus","Восстановлено локально: "+records.length+" файлов. Они не загружались на сервер. Управление монтажом обновлено.");
 }catch(error){note("editorImportStatus","Не удалось восстановить файлы: "+error.message);}
}
$("editorMediaInput")?.addEventListener("change",async e=>{
 const files=[...e.target.files];let saved=0,failed=0;
 for(const file of files){
  const id=uid(),kind=file.type.startsWith("video/")?"video":file.type.startsWith("audio/")?"audio":"image";
  if(mediaStorage){try{await mediaStorage.save(id,file);saved++;}catch(error){failed++;note("editorImportStatus","Не удалось сохранить "+file.name+": "+error.message);}}else failed++;
  assets.push({id,name:file.name,size:file.size,kind,file});
 }
 renderAssets();
 if(mediaStorage)note("editorImportStatus",failed?"Сохранено локально: "+saved+"; не удалось сохранить: "+failed+". Предпросмотр импортированных файлов доступен до закрытия страницы. Файлы не загружаются на сервер.":"Сохранено на устройстве: "+saved+" файлов. Файлы не загружаются на сервер.");
 else note("editorImportStatus","Файлы доступны только до обновления страницы: локальная база браузера недоступна. Файлы не загружаются на сервер.");
 e.target.value="";
});
["editorProjectName","editorAspect","editorTransition","editorShowTitles"].forEach(id=>$(id)?.addEventListener("change",savePlan));
$("editorSavePlan")?.addEventListener("click",()=>{savePlan();note("editorTimelineStatus","План сохранён локально.")});
$("editorLoadScenes")?.addEventListener("click",()=>scenes.forEach(addToPlan));
document.addEventListener("click",event=>{const button=event.target?.closest?.("#editorCloseGaps");if(!button)return;event.preventDefault();event.stopPropagation();button.disabled=true;button.textContent="Обработка…";showExportFeedback("Кнопка нажата. Соединяю видеоклипы…");try{closeVideoGaps()}catch(error){showExportFeedback("Ошибка: "+(error.message||"не удалось соединить видео"))}finally{button.disabled=false;button.textContent="Без пауз"}},true);
$("editorClearTimeline")?.addEventListener("click",()=>{if(plan.clips.length&&confirm("Очистить монтажную шкалу?")){plan.clips=[];write(PLAN,plan);renderTimeline()}});
async function normalizeTimelineSourceDurations(){
 if(!window.PWAStudioVideoExportRenderer?.loadLibrary)throw new Error("Не удалось загрузить модуль проверки длительности файлов. Обновите страницу и повторите попытку.");
 const library=await window.PWAStudioVideoExportRenderer.loadLibrary();
 const changed=[];
 for(const clip of plan.clips){
  const mediaKind=String(clip.kind||"").toLowerCase();
  if(mediaKind!=="video"&&mediaKind!=="audio")continue;
  const asset=assets.find(item=>item.id===clip.id);
  if(!asset?.file)throw new Error("Не найден исходный файл «"+(clip.title||"без названия")+"». Импортируйте его заново.");
  const input=new library.Input({formats:library.ALL_FORMATS,source:new library.BlobSource(asset.file)});
  let duration;
  try{duration=Number(await input.computeDuration())}finally{input.dispose?.()}
  if(!Number.isFinite(duration)||duration<=0)throw new Error("Не удалось определить длительность файла «"+clip.title+"».");
  asset.duration=duration;
  let start=Math.max(0,Number(clip.trimStart)||0);
  if(start>=duration)start=0;
  let end=clip.trimEnd===undefined||clip.trimEnd===null||clip.trimEnd===""?duration:Number(clip.trimEnd);
  if(!Number.isFinite(end)||end<=start||end>duration)end=duration;
  clip.sourceDuration=duration;
  clip.trimStart=Number(start.toFixed(3));
  clip.trimEnd=Number(end.toFixed(3));
  clip.duration=Number((end-start).toFixed(3));
  changed.push(clip.title);
 }
 write(PLAN,plan);
 renderTimeline();
 return changed;
}
$("editorExportProject")?.addEventListener("click",async()=>{
 const button=$("editorExportProject");if(!button||button.disabled)return;
 if(!window.PWAStudioTimelineMp4Renderer||!window.PWAStudioTimelineComposition){showExportFeedback("Модуль сборки проекта ещё не подключён.");return}
 savePlan();
 const controller=new AbortController(),original=button.textContent;
 button.disabled=true;button.textContent="Подготовка…";
 const cancel=document.createElement("button");cancel.type="button";cancel.textContent="Отменить экспорт";cancel.addEventListener("click",()=>controller.abort());
 const updateStatus=message=>{showExportFeedback(message);const status=$("editorTimelineStatus");if(status&&!controller.signal.aborted)status.append(" ",cancel)};
 try{
  button.textContent="Проверка файлов…";
  const normalized=await normalizeTimelineSourceDurations();
  button.textContent="Сборка…";
  if(normalized.length)updateStatus("Длительность исходников проверена. Подготовка видеоряда…");
  const compiled=window.PWAStudioTimelineComposition.compileTimeline(plan,assets);
  await window.PWAStudioTimelineMp4Renderer.exportTimeline({
   compiled,aspect:plan.aspect,transition:plan.transition,projectName:plan.name,fileName:plan.name,
   signal:controller.signal,onStatus:updateStatus,
   onComplete:async result=>{const id=uid(),fileName=result.fileName,blob=result.blob;let stored=false;try{if(!mediaStorage)throw new Error("Локальное хранилище недоступно");await mediaStorage.save(id,blob,{name:fileName,type:"video/mp4",role:"rendered-project"});stored=true}catch(error){showExportFeedback("MP4 создан, но не удалось сохранить его в локальной медиатеке редактора: "+error.message)}const asset={id,name:fileName,size:blob.size,kind:"video",file:blob,duration:result.duration,isRendered:true};assets.unshift(asset);renderAssets();showAsset(asset);if(stored)showExportFeedback("Готово! Проект MP4 добавлен в материалы редактора и сохранён локально. Он открыт в окне предпросмотра. Нажмите «Скачать файл», чтобы сохранить копию в Загрузки.");else showExportFeedback("Готово! Проект MP4 создан и открыт для просмотра. Сохраните его кнопкой «Скачать файл» — постоянное хранение в редакторе не удалось.");},
   onProgress:value=>updateStatus("Сборка MP4: "+Math.round(value*100)+"%")
  });
  showExportFeedback("Экспорт MP4 завершён. Готовый файл находится в материалах редактора.");
 }catch(error){showExportFeedback(error.message||"Не удалось собрать MP4 проекта.");}
 finally{cancel.remove();button.disabled=false;button.textContent=original}
});

$("editorExportPlan")?.addEventListener("click",()=>{savePlan();download("pwa-studio-edit-plan.json",{...plan,exportNote:"Это монтажный план в формате JSON."})});
if($("editorProjectName"))$("editorProjectName").value=plan.name||"Мой монтаж";if($("editorAspect"))$("editorAspect").value=plan.aspect||"16:9";if($("editorTransition"))$("editorTransition").value=plan.transition||"cut";if($("editorShowTitles"))$("editorShowTitles").checked=plan.showTitles!==false;

window.PWAStudioWorkspaceBridge=Object.freeze({
 async importLibraryAsset(item,file,ownerId){
  if(!item||!file||!mediaStorage)throw new Error("Локальное хранилище редактора недоступно.");
  const sourceId=String(item.id||"");
  const existing=assets.find(asset=>asset.sourceAssetId===sourceId&&asset.sourceOwnerId===ownerId);
  if(existing)return {id:existing.id,duplicate:true,kind:existing.kind};
  const mime=String(file.type||item.file_type||"").toLowerCase();
  const kind=mime.startsWith("video/")?"video":mime.startsWith("audio/")?"audio":mime.startsWith("image/")?"image":"other";
  if(kind==="other")throw new Error("Этот тип файла нельзя добавить в видеоредактор.");
  const id=uid(),name=String(item.file_name||item.name||"Материал").slice(0,180);
  await mediaStorage.save(id,file,{name,type:mime,role:"library-import"});
  assets.push({id,name,size:Number(file.size)||0,kind,file,sourceAssetId:sourceId,sourceOwnerId:String(ownerId||""),source:"private-library"});
  renderAssets();
  note("editorImportStatus","Добавлено из приватной библиотеки: "+name+". Рабочая копия сохранена только на этом устройстве.");
  return {id,duplicate:false,kind};
 },
 attachCharacter(character){
  if(!character||!character.id)throw new Error("Не удалось определить персонажа.");
  if(!Array.isArray(plan.characters))plan.characters=[];
  const existing=plan.characters.find(item=>item.id===character.id);
  if(!existing)plan.characters.push({
   id:String(character.id),
   name:String(character.name||"Без имени").slice(0,120),
   description:String(character.description||"").slice(0,1200),
   appearance_notes:String(character.appearance_notes||"").slice(0,2000),
   is_archived:Boolean(character.is_archived)
  });
  write(PLAN,plan);
  note("editorTimelineStatus","Персонаж «"+String(character.name||"Без имени")+"» прикреплён к локальному проекту как контекст, не как видеоклип.");
  return {count:plan.characters.length,duplicate:Boolean(existing)};
 },
 getProjectContext(){return {name:plan.name||"Мой монтаж",characters:(plan.characters||[]).map(item=>({...item})),assetCount:assets.length};}
});

renderScenes();renderTimeline();renderAssets();restoreLocalMedia();window.addEventListener("beforeunload",()=>{if(previewUrl)URL.revokeObjectURL(previewUrl)});
})();