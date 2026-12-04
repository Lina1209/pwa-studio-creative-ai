(function(root,factory){const api=factory();if(typeof module==="object"&&module.exports)module.exports=api;root.PWAGuestBackup=api;})(typeof globalThis!=="undefined"?globalThis:this,function(){
  const stripCharacters=items=>Array.isArray(items)?items.map(item=>{if(!item||typeof item!=="object"||Array.isArray(item))return item;const {reference_asset_ids,...safe}=item;return safe;}):items;
  const makeProjectBackup=(project,now=new Date().toISOString())=>({format:"PWA Studio guest project",schemaVersion:1,exportedAt:now,project});
  const makeWorkspaceBackup=(projects,archivedProjects,now=new Date().toISOString())=>{const ids=new Set(projects.map(p=>p.id));return {format:"PWA Studio guest workspace",schemaVersion:2,exportedAt:now,projects,archivedProjects:archivedProjects.filter(p=>!ids.has(p.id))};};
  const restoreProjects=(data,{currentProjects=[],stages=[],makeId,now=new Date().toISOString(),expiresAt=new Date(Date.parse(now)+86400000).toISOString()}={})=>{
    const imported=[...(Array.isArray(data?.projects)?data.projects:[]),...(Array.isArray(data?.archivedProjects)?data.archivedProjects:[]),...(data?.project?[data.project]:[])];
    if(!["PWA Studio guest project","PWA Studio guest workspace"].includes(data?.format)||!imported.length)throw new Error("Это не резервная копия PWA Studio.");
    if(![1,2].includes(Number(data.schemaVersion)))throw new Error("Версия формата резервной копии не поддерживается.");
    const valid=imported.filter(x=>x&&typeof x==="object"&&!Array.isArray(x)&&typeof x.name==="string"&&x.name.trim());
    if(!valid.length)throw new Error("В файле нет корректных проектов для импорта.");
    if(typeof makeId!=="function")throw new Error("Не задан генератор идентификаторов.");
    const used=new Set(currentProjects.map(x=>x.id));
    return valid.map(item=>{
      const {cloudConflict,cloudConflictAt,cloudUpdatedAt,owner_id,ownerId,project_id,storage_path,media_links,...portable}=item;
      const copy={...portable};copy.id=makeId();while(used.has(copy.id))copy.id=makeId();used.add(copy.id);
      copy.name=String(copy.name||"Импортированный фильм").slice(0,160);
      copy.idea=String(copy.idea||copy.story||"").slice(0,20000);copy.story=String(copy.story||copy.idea||"").slice(0,30000);
      for(const key of ["storyboard","characters","voices","edit"])copy[key]=String(copy[key]||"").slice(0,30000);
      if(Array.isArray(copy.charactersData))copy.charactersData=stripCharacters(copy.charactersData);
      copy.completedSteps=Array.isArray(copy.completedSteps)?copy.completedSteps.filter(key=>stages.includes(key)):[];
      copy.versions=Array.isArray(copy.versions)?copy.versions.slice(0,20).filter(v=>v&&typeof v==="object"&&!Array.isArray(v)).map(v=>!v.data||typeof v.data!=="object"||Array.isArray(v.data)?v:{...v,data:{...v.data,...(Array.isArray(v.data.charactersData)?{charactersData:stripCharacters(v.data.charactersData)}:{})}}):[];
      copy.createdAt=now;copy.updatedAt=now;copy.guestExpiresAt=expiresAt;copy.workflowStep=Math.max(0,Math.min(3,Number(copy.workflowStep)||0));
      return copy;
    });
  };
  const persistImportedProjects=(restored,currentProjects,write)=>{if(typeof write!=="function")throw new Error("Не задано сохранение проектов.");try{return write([...restored,...currentProjects])===true;}catch(_){return false;}};
  const restoreArchivedProject=(project,currentProjects,archiveProjects,{writeActive,writeArchive,now=new Date().toISOString(),expiresAt=new Date(Date.parse(now)+86400000).toISOString()}={})=>{
    if(currentProjects.some(item=>item.id===project.id))return {restored:false,reason:"already-active",archiveCleaned:false};
    const restored={...project,guestExpiresAt:expiresAt,updatedAt:now};
    if(typeof writeActive!=="function"||writeActive([restored,...currentProjects])!==true)return {restored:false,reason:"active-write-failed",archiveCleaned:false};
    const nextArchive=archiveProjects.filter(item=>item.id!==project.id);
    const archiveCleaned=typeof writeArchive==="function"&&writeArchive(nextArchive)===true;
    return {restored:true,project:restored,archiveCleaned,nextArchive:archiveCleaned?nextArchive:archiveProjects};
  };
  const prepareVersionRestore=(version,currentVersions=[])=>{
    if(!version||!version.data||typeof version.data!=="object"||Array.isArray(version.data))return null;
    try{
      const restored=typeof structuredClone==="function"?structuredClone(version.data):JSON.parse(JSON.stringify(version.data));
      delete restored.versions;
      restored.versions=Array.isArray(currentVersions)?currentVersions.slice(0,20):[];
      return restored;
    }catch(_){return null;}
  };
  const canApplyVersionRestore=({currentUpdatedAt,expectedUpdatedAt,currentAuthVersion,expectedAuthVersion,currentUserId,expectedUserId})=>currentUpdatedAt===expectedUpdatedAt&&currentAuthVersion===expectedAuthVersion&&(currentUserId||null)===(expectedUserId||null);
  return {makeProjectBackup,makeWorkspaceBackup,restoreProjects,persistImportedProjects,restoreArchivedProject,prepareVersionRestore,canApplyVersionRestore};
});