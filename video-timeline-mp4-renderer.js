(function (root, factory) {
"use strict";
const api=factory(root);
if(typeof module==="object"&&module.exports)module.exports=api;
if(root)root.PWAStudioTimelineMp4Renderer=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(root){
"use strict";
const FPS=24,MAX_EXPORT_SECONDS=120,AUDIO_SAMPLE_RATE=48000;
let active=false;
function checkCancelled(signal){if(signal&&signal.aborted)throw new Error("Экспорт отменён.")}
function getCore(){const core=root.PWAStudioTimelineRenderCore;if(!core)throw new Error("Не подключено ядро монтажной шкалы.");return core}
function getBaseRenderer(){const renderer=root.PWAStudioVideoExportRenderer;if(!renderer||typeof renderer.loadLibrary!=="function")throw new Error("Не подключена библиотека MP4.");return renderer}
function createFrameSchedule(plan){
 const schedule=[];
 for(let index=0;index<plan.frameCount;index++){const timestamp=index/plan.fps;schedule.push(Object.freeze({index,timestamp,layers:getCore().getVideoLayersAtTime(plan,timestamp)}))}
 return schedule;
}
function trimAudioSample(sample,clip){
 const sampleStart=Number(sample.timestamp),sampleEnd=sampleStart+Number(sample.duration);
 const overlapStart=Math.max(sampleStart,clip.sourceStart),overlapEnd=Math.min(sampleEnd,clip.sourceEnd);
 if(!(overlapEnd>overlapStart))return null;
 const rate=Number(sample.sampleRate),startFrame=Math.max(0,Math.ceil((overlapStart-sampleStart)*rate-1e-6));
 const endFrame=Math.min(sample.numberOfFrames,Math.floor((overlapEnd-sampleStart)*rate+1e-6));
 if(!(endFrame>startFrame))return null;
 const trimmed=sample.trim(startFrame,endFrame);
 trimmed.setTimestamp(clip.timelineStart+(trimmed.timestamp-clip.sourceStart));
 return trimmed;
}
async function collectAudioSamples(library,plan,signal,onStatus){
 const samples=[],segments=plan.video.concat(plan.audio);let decodedSources=0;
 try{
  for(const clip of segments){
   checkCancelled(signal);
   const input=new library.Input({formats:library.ALL_FORMATS,source:new library.BlobSource(clip.file)});
   try{
    const sourceDuration=await input.computeDuration();
    if(clip.sourceEnd>sourceDuration+0.0001)throw new Error("Границы аудио в файле «"+clip.title+"» выходят за его длительность.");
    const track=await input.getPrimaryAudioTrack();
    if(!track){if(clip.kind==="audio")throw new Error("В аудиофайле «"+clip.title+"» не найдена звуковая дорожка.");continue}
    if(!(await track.canDecode()))throw new Error("Не удалось декодировать звук файла «"+clip.title+"». Экспорт остановлен, чтобы не потерять аудио.");
    const sink=new library.AudioSampleSink(track);let sourceSamples=0;
    for await(const sample of sink.samples(clip.sourceStart,clip.sourceEnd)){
     checkCancelled(signal);let trimmed=null;
     try{trimmed=trimAudioSample(sample,clip);if(trimmed){samples.push({timestamp:trimmed.timestamp,order:samples.length,sample:trimmed});sourceSamples++}}
     finally{sample.close?.()}
    }
    if(clip.kind==="audio"&&sourceSamples===0)throw new Error("В выбранном диапазоне аудиофайла «"+clip.title+"» нет декодируемого звука.");
    decodedSources+=sourceSamples;onStatus?.("Подготовка звука: "+decodedSources+" фрагментов…");
   }finally{input.dispose?.()}
  }
  samples.sort((a,b)=>a.timestamp-b.timestamp||a.order-b.order);
  return samples.map(item=>item.sample);
 }catch(error){samples.forEach(item=>item.sample.close?.());throw error}
}
async function mixAudioSamples(samples,duration){
 const OfflineContext=root.OfflineAudioContext||root.webkitOfflineAudioContext;
 if(typeof OfflineContext!=="function"){
  samples.forEach(sample=>sample.close?.());
  throw new Error("Этот браузер не поддерживает сведение нескольких звуковых дорожек.");
 }
 const frameCount=Math.ceil(duration*AUDIO_SAMPLE_RATE);
 if(!Number.isSafeInteger(frameCount)||frameCount<1){
  samples.forEach(sample=>sample.close?.());
  throw new Error("Не удалось рассчитать длительность звуковой дорожки.");
 }
 const context=new OfflineContext(2,frameCount,AUDIO_SAMPLE_RATE);
 let index=0;
 try{
  for(;index<samples.length;index++){
   const sample=samples[index];
   const timestamp=Math.max(0,Number(sample.timestamp)||0);
   if(timestamp>=duration){sample.close?.();continue}
   const buffer=sample.toAudioBuffer();
   const source=context.createBufferSource();
   source.buffer=buffer;
   source.connect(context.destination);
   source.start(timestamp);
   sample.close?.();
  }
  return await context.startRendering();
 }catch(error){
  for(let i=index;i<samples.length;i++)samples[i].close?.();
  throw error;
 }
}
function safeFileName(value){const base=String(value||"Мой монтаж").replace(/\.[^.]+$/,"");const clean=base.replace(/[\\/:*?"<>|\u0000-\u001f]/g,"-").trim().slice(0,90);return(clean||"Мой монтаж")+".mp4"}
function downloadBlob(blob,fileName){
 const url=root.URL.createObjectURL(blob);
 try{const anchor=root.document.createElement("a");anchor.href=url;anchor.download=fileName;anchor.hidden=true;root.document.body.append(anchor);anchor.click();anchor.remove()}
 finally{root.setTimeout(()=>root.URL.revokeObjectURL(url),30000)}
}
async function exportTimeline(options){
 const opts=options||{},signal=opts.signal;
 if(active)throw new Error("Экспорт уже выполняется.");
 checkCancelled(signal);
 if(opts.transition&&opts.transition!=="cut")throw new Error("Для первого этапа экспорта доступны прямые склейки. Сначала выберите переход «Склейка».");
 const core=getCore(),compiled=opts.compiled;
 if(!compiled)throw new Error("Не удалось прочитать монтажный план. Обновите страницу и повторите экспорт.");
 const unsupported=Array.isArray(compiled.unsupported)?compiled.unsupported:[];
 if(unsupported.length){
  const details=unsupported.map(item=>String(item.title||item.id||"Материал")+" ("+String(item.reason||"неизвестная причина")+")").join("; ");
  throw new Error("Не удалось подготовить монтаж: "+details+". Удалите из плана указанные элементы или добавьте к сценам реальные медиафайлы.");
 }
 if(!compiled.timelineValid){
  const videoCount=Array.isArray(compiled.video)?compiled.video.length:0;
  throw new Error(videoCount?"Монтажный план не прошёл проверку. Проверьте видеофайлы и границы фрагментов.":"В монтажном плане нет ни одного поддерживаемого видеофрагмента. Добавьте видео и повторите экспорт.");
 }
 if(compiled.duration>MAX_EXPORT_SECONDS)throw new Error("Для надёжной работы на телефоне пока ограничена длительность одного экспорта: не более 2 минут.");
 const fps=Number(opts.fps)||FPS,portrait=String(opts.aspect||"16:9")==="9:16";
 const dimensions=core.dimensionsForAspect(opts.aspect||"16:9",portrait?720:1280);
 const plan=core.createRenderPlan(compiled,{fps,width:dimensions.width,height:dimensions.height});
 if(plan.frameCount>fps*MAX_EXPORT_SECONDS)throw new Error("Проект слишком длинный для безопасного экспорта на мобильном устройстве.");
 active=true;let output=null,videoSource=null,audioSource=null,audioSamples=[];const openedInputs=[];
 try{
  opts.onStatus?.("Загружаем локальный модуль MP4…");
  const library=await getBaseRenderer().loadLibrary();
  const required=["Input","ALL_FORMATS","BlobSource","Output","BufferTarget","Mp4OutputFormat","CanvasSource","VideoSampleSink","AudioSampleSink","AudioBufferSource","Quality"];
  const missing=required.filter(key=>!library[key]);if(missing.length)throw new Error("В модуле MP4 отсутствуют компоненты: "+missing.join(", "));
  checkCancelled(signal);
  const canvas=root.document.createElement("canvas");canvas.width=plan.width;canvas.height=plan.height;
  const context=canvas.getContext("2d",{alpha:false});if(!context)throw new Error("Браузер не смог создать холст для сборки видео.");
  const videoEntries=[];
  for(const clip of plan.video){
   checkCancelled(signal);
   const input=new library.Input({formats:library.ALL_FORMATS,source:new library.BlobSource(clip.file)});openedInputs.push(input);
   const sourceDuration=await input.computeDuration();
   if(clip.sourceEnd>sourceDuration+0.0001)throw new Error("Границы видеофрагмента «"+clip.title+"» выходят за длительность исходного файла.");
   const track=await input.getPrimaryVideoTrack();
   if(!track||!(await track.canDecode()))throw new Error("Не удалось декодировать видео «"+clip.title+"» на этом устройстве.");
   videoEntries.push({clip,sink:new library.VideoSampleSink(track)});
  }
  opts.onStatus?.("Подготавливаем звуковые дорожки…");
  audioSamples=await collectAudioSamples(library,plan,signal,opts.onStatus);const hasAudio=audioSamples.length>0;
  const mixedAudio=hasAudio?await mixAudioSamples(audioSamples,plan.duration):null;audioSamples=[];checkCancelled(signal);
  output=new library.Output({format:new library.Mp4OutputFormat(),target:new library.BufferTarget()});
  videoSource=new library.CanvasSource(canvas,{codec:"avc",quality:new library.Quality({bitrate:2500000}),latencyMode:"quality",hardwareAcceleration:"no-preference"});
  output.addVideoTrack(videoSource,{frameRate:plan.fps});
  if(hasAudio&&mixedAudio){audioSource=new library.AudioBufferSource({codec:"aac",quality:new library.Quality({bitrate:128000}),transform:{sampleRate:AUDIO_SAMPLE_RATE,numberOfChannels:2}});output.addAudioTrack(audioSource)}
  output.setMetadataTags?.({title:String(opts.projectName||"PWA Studio монтаж")});
  await output.start();
  const audioTask=(async()=>{if(!audioSource)return;checkCancelled(signal);await audioSource.add(mixedAudio);audioSource.close?.()})();
  audioTask.catch(()=>{});
  opts.onStatus?.("Собираем видеоряд: "+plan.frameCount+" кадров…");
  for(let frame=0;frame<plan.frameCount;frame++){
   checkCancelled(signal);const timestamp=frame/plan.fps;
   context.fillStyle="#000000";context.fillRect(0,0,plan.width,plan.height);
   for(const entry of videoEntries){
    const sourceTime=core.sourceTimeAt(entry.clip,timestamp);if(sourceTime===null)continue;
    const sample=await entry.sink.getSample(sourceTime);if(!sample)continue;
    try{sample.drawWithFit(context,{fit:"contain"})}finally{sample.close?.()}
   }
   await videoSource.add(timestamp,1/plan.fps);
   if(frame%Math.max(1,Math.floor(plan.fps/2))===0)opts.onProgress?.(0.15+0.7*((frame+1)/plan.frameCount));
  }
  await audioTask;checkCancelled(signal);videoSource.close?.();audioSource?.close?.();
  opts.onStatus?.("Завершаем MP4-файл…");await output.finalize();checkCancelled(signal);
  const buffer=output.target?.buffer;
  if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<16)throw new Error("MP4 не создан: выходной файл пуст.");
  if(String.fromCharCode(...new Uint8Array(buffer,4,4))!=="ftyp")throw new Error("Полученный файл не прошёл проверку MP4-контейнера.");
  const blob=new Blob([buffer],{type:"video/mp4"}),fileName=safeFileName(opts.fileName||opts.projectName);
  opts.onProgress?.(1);opts.onStatus?.("MP4 собран и проверен. Передаём его в материалы видеоредактора…");
  const result={blob,fileName,duration:plan.duration,frameCount:plan.frameCount,hasAudio};
  if(typeof opts.onComplete==="function")await opts.onComplete(result);else downloadBlob(blob,fileName);
  return result;
 }catch(error){try{await output?.cancel?.()}catch{}throw error}
 finally{audioSamples.forEach(sample=>sample.close?.());videoSource?.close?.();audioSource?.close?.();openedInputs.forEach(input=>input.dispose?.());active=false}
}
return Object.freeze({exportTimeline,createFrameSchedule,trimAudioSample,collectAudioSamples,mixAudioSamples,safeFileName,FPS,MAX_EXPORT_SECONDS});
});
