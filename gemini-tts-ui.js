(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const text = $("geminiTtsText"), estimateBtn = $("geminiTtsEstimate"), generateBtn = $("geminiTtsGenerate"), status = $("geminiTtsFeedback");
  if (!text || !estimateBtn || !generateBtn || !status) return;
  const api = () => (localStorage.getItem("pwa-studio-api-url") || "https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/, "");
  const cfg = window.PWA_SUPABASE_CONFIG || {};
  const client = window.supabase && cfg.url && cfg.publishableKey ? window.supabase.createClient(cfg.url, cfg.publishableKey) : null;
  let session = null, quote = null, previewUrl = null;
  const say = (s, error=false) => { status.textContent=s; status.dataset.state=error?"error":"info"; };
  const headers = () => session?.access_token ? {Authorization:"Bearer "+session.access_token} : {};
  const post = async (path, body) => {
    if (!session?.access_token) throw new Error("Войдите в аккаунт, чтобы использовать Gemini TTS.");
    const r=await fetch(api()+path,{method:"POST",headers:{"Content-Type":"application/json",...headers()},body:JSON.stringify(body)});
    const d=await r.json().catch(()=>({}));
    if(!r.ok) throw new Error(d.detail||"Ошибка API ("+r.status+").");
    return d;
  };
  const payload = () => ({text:text.value.trim(),voice:$("geminiTtsVoice")?.value||"Kore",style:$("geminiTtsStyle")?.value.trim()||null});
  const clearQuote = () => {quote=null;generateBtn.disabled=true;};
  text.addEventListener("input",()=>{$("geminiTtsCount").textContent=text.value.length.toLocaleString("ru-RU")+" / 20 000";clearQuote();});
  $("geminiTtsVoice")?.addEventListener("change",clearQuote);
  $("geminiTtsStyle")?.addEventListener("input",clearQuote);
  estimateBtn.addEventListener("click",async()=>{
    clearQuote();
    if(!session?.access_token){say("Сначала войдите в аккаунт.",true);return;}
    if(!text.value.trim()){say("Введите текст для озвучивания.",true);return;}
    estimateBtn.disabled=true;say("Рассчитываем предварительную стоимость…");
    try{
      quote=await post("/api/generation/speech/estimate",payload());
      const owner=quote.owner_credit_exempt?"Внутренние кредиты владельца не применяются.":"Внутренние кредиты учитываются по правилам аккаунта.";
      const credits = quote.owner_credit_exempt ? "внутренние кредиты: 0" : "кредитов: "+quote.estimated_credits;
      say("Оценка: $"+quote.estimated_cost_usd+" · "+credits+". "+owner+" Оценка действует 5 минут.");
      generateBtn.disabled=!quote.can_generate;
      if(!quote.can_generate)say("Недостаточно внутренних кредитов. "+owner,true);
    }catch(e){say(e.message,true);}finally{estimateBtn.disabled=false;}
  });
  generateBtn.addEventListener("click",async()=>{
    if(!quote?.quote_id||!session?.access_token)return;
    if(!window.confirm("Подтвердить отправку текста в Google Gemini через Vertex AI?\nПредварительная стоимость: $"+quote.estimated_cost_usd+"\nРезерв провайдера будет проверен до запроса; итоговая сумма может отличаться."))return;
    generateBtn.disabled=true;estimateBtn.disabled=true;say("Отправляем один запрос в Google. Не закрывайте страницу…");
    try{
      const result=await post("/api/generation/speech",{...payload(),quote_id:quote.quote_id,confirm_provider_charge:true});
      quote=null;$("geminiTtsResult").hidden=false;
      say("✓ Озвучка сохранена в приватной медиатеке. Задание: "+result.job_id);
      const r=await fetch(api()+"/api/media/"+encodeURIComponent(result.asset_id)+"/preview",{headers:headers()});
      if(!r.ok)throw new Error("Файл сохранён, но предпрослушивание пока недоступно. Откройте медиатеку.");
      const blob=await r.blob();if(previewUrl)URL.revokeObjectURL(previewUrl);
      previewUrl=URL.createObjectURL(blob);$("geminiTtsPreview").src=previewUrl;$("geminiTtsPreview").load();
    }catch(e){say(e.message,true);}finally{estimateBtn.disabled=false;generateBtn.disabled=true;}
  });
  const update = s => {session=s||null;clearQuote();say(session?"Введите текст и получите оценку. Отправка в Google потребует отдельного подтверждения.":"Войдите в аккаунт. Озвучивание доступно только авторизованным пользователям.");};
  if(client){client.auth.getSession().then(({data})=>update(data?.session));client.auth.onAuthStateChange((_event,s)=>update(s));}
  else {update(null);say("Не удалось подключить авторизацию Supabase.",true);}
  window.addEventListener("beforeunload",()=>{if(previewUrl)URL.revokeObjectURL(previewUrl);});
})();