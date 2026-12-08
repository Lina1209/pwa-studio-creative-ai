(() => {
  const choices=document.getElementById("movieCharacterChoices");
  const hint=document.getElementById("movieCharacterLinksHint");
  const form=document.getElementById("movieForm");
  if(!choices||!form)return;
  const cfg=window.PWA_SUPABASE_CONFIG||{};
  const client=window.supabase&&cfg.url&&cfg.publishableKey?window.supabase.createClient(cfg.url,cfg.publishableKey):null;
  let session=null, loadToken=0;
  const apiBase=()=>(localStorage.getItem("pwa-studio-api-url")||"https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/,"");
  const note=message=>{const small=document.createElement("small");small.textContent=message;choices.replaceChildren(small);};
  const load=async()=>{
    const token=++loadToken;
    note("Загрузка библиотеки персонажей…");
    if(!session?.access_token){note("Войдите в аккаунт, чтобы выбрать сохранённых персонажей.");hint.textContent="Гостевые проекты можно создавать без привязки личной библиотеки.";return;}
    try{
      const response=await fetch(apiBase()+"/api/characters?limit=100",{headers:{Authorization:"Bearer "+session.access_token}});
      const data=await response.json().catch(()=>[]);
      if(!response.ok)throw new Error(data.detail||"Ошибка API ("+response.status+").");
      if(token!==loadToken)return;
      const characters=(Array.isArray(data)?data:[]).filter(item=>!item.is_archived);
      choices.replaceChildren();
      characters.forEach(character=>{
        const label=document.createElement("label");label.className="movie-character-choice";
        const checkbox=document.createElement("input");checkbox.type="checkbox";checkbox.value=character.id;
        const name=document.createElement("span");name.textContent=character.name;
        label.append(checkbox,name);choices.append(label);
      });
      if(!characters.length)note("В библиотеке пока нет персонажей.");
      hint.textContent=characters.length
        ?"Отметьте одного или нескольких героев. Связь сохранится в проекте только для текущего аккаунта."
        :"Сначала добавьте персонажей в разделе «Библиотека персонажей».";
    }catch(error){
      if(token===loadToken){note("Библиотека временно недоступна.");hint.textContent="Не удалось загрузить персонажей: "+error.message;}
    }
  };
  if(client){
    client.auth.getSession().then(({data})=>{session=data?.session||null;load();});
    client.auth.onAuthStateChange((_event,next)=>{session=next||null;window.PWAMovieCharacterSelection=null;load();});
  }else{note("Авторизация недоступна.");hint.textContent="Проверьте подключение Supabase Auth.";}
  form.addEventListener("submit",()=>{
    const ids=Array.from(choices.querySelectorAll('input[type="checkbox"]:checked')).map(input=>input.value);
    const characterNames=Array.from(choices.querySelectorAll('input[type="checkbox"]:checked'))
      .map(input=>input.parentElement?.querySelector("span")?.textContent?.trim()||"Персонаж");
    window.PWAMovieCharacterSelection=session?.user?.id&&ids.length
      ?{ownerId:session.user.id,characterIds:ids,characterNames}
      :null;
  },true);
  form.addEventListener("reset",()=>{window.PWAMovieCharacterSelection=null;});
})();