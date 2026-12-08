(() => {
  const select=document.getElementById("movieCharacterLinks");
  const hint=document.getElementById("movieCharacterLinksHint");
  const form=document.getElementById("movieForm");
  if(!select||!form)return;
  const cfg=window.PWA_SUPABASE_CONFIG||{};
  const client=window.supabase&&cfg.url&&cfg.publishableKey?window.supabase.createClient(cfg.url,cfg.publishableKey):null;
  let session=null, loadToken=0;
  const apiBase=()=>(localStorage.getItem("pwa-studio-api-url")||"https://pwa-studio-creative-ai.onrender.com").trim().replace(/\/+$/,"");
  const load=async()=>{
    const token=++loadToken;
    select.replaceChildren(new Option("Загрузка…",""));
    select.disabled=true;
    if(!session?.access_token){select.replaceChildren(new Option("Войдите в аккаунт для выбора персонажей",""));hint.textContent="Гостевые проекты можно создавать без привязки личной библиотеки.";return;}
    try{
      const response=await fetch(apiBase()+"/api/characters?limit=100",{headers:{Authorization:"Bearer "+session.access_token}});
      const data=await response.json().catch(()=>[]);
      if(!response.ok)throw new Error(data.detail||"Ошибка API ("+response.status+").");
      if(token!==loadToken)return;
      const characters=(Array.isArray(data)?data:[]).filter(item=>!item.is_archived);
      select.replaceChildren();
      characters.forEach(character=>select.add(new Option(character.name,character.id)));
      if(!characters.length)select.add(new Option("В библиотеке пока нет персонажей",""));
      select.disabled=!characters.length;
      hint.textContent=characters.length
        ?"Выберите одного или нескольких героев. Связь будет сохранена в проекте только для текущего аккаунта."
        :"Сначала добавьте персонажей в разделе «Библиотека персонажей».";
    }catch(error){
      if(token===loadToken){select.replaceChildren(new Option("Библиотека временно недоступна",""));hint.textContent="Не удалось загрузить персонажей: "+error.message;}
    }
  };
  if(client){
    client.auth.getSession().then(({data})=>{session=data?.session||null;load();});
    client.auth.onAuthStateChange((_event,next)=>{session=next||null;window.PWAMovieCharacterSelection=null;load();});
  }else{
    select.replaceChildren(new Option("Авторизация недоступна",""));
    hint.textContent="Проверьте подключение Supabase Auth.";
  }
  form.addEventListener("submit",()=>{
    window.PWAMovieCharacterSelection=session?.user?.id
      ?{ownerId:session.user.id,characterIds:Array.from(select.selectedOptions).map(option=>option.value).filter(Boolean)}
      :null;
  },true);
  form.addEventListener("reset",()=>{window.PWAMovieCharacterSelection=null;});
})();