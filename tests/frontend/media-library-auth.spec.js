const { test, expect } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");

test("media trash UI uses authenticated trash and restore endpoints", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  const html = fs.readFileSync(path.resolve("index.html"), "utf8");
  expect(html).toContain('data-media-filter="trash"');
  expect(html).toContain('id="mediaTrashToggle"');
  expect(source).toContain('"/restore":"/trash"');
  expect(source).toContain('method:"POST"');
  expect(source).toContain('state.filter==="trash"');
});

test("media library pins list requests to the originating session", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  expect(source).toContain('const request = async (path, options={}, session=state.session)');
  expect(source).toContain('headers.set("Authorization", "Bearer " + session.access_token)');
  const load = source.slice(source.indexOf("const load = async"), source.indexOf("const normalizeFile"));
  expect(load).toContain("const generation = state.loadGeneration;");
  expect(load).toContain("const session = state.session;");
  expect(load).toContain('request("/api/media?"+params.toString(),{},session)');
  expect(load).toContain("generation !== state.loadGeneration || !sameAccount(session,state.session)");
  expect(load).toContain("if (generation === state.loadGeneration) {");
  expect(load).toContain("state.busy=false;");
  expect(load).toContain("waiters.forEach(resolve=>resolve());");
});

test("account changes invalidate in-flight media loads and clear previous account data", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  const sync = source.slice(source.indexOf("const syncSession ="), source.indexOf("if(!client)"));
  expect(sync).toContain("state.loadGeneration += 1;");
  expect(sync).toContain("state.busy = false;");
  expect(sync).toContain("state.items=[];");
  expect(sync).toContain("closeDetail();");
  expect(sync).toContain("load(false);");
  expect(sync.indexOf("state.loadGeneration += 1;")).toBeLessThan(sync.indexOf("load(false);"));
});

test("stale media responses cannot render or display errors after a session switch", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  const load = source.slice(source.indexOf("const load = async"), source.indexOf("const normalizeFile"));
  expect(load.match(/generation !== state\.loadGeneration \|\| !sameAccount\(session,state\.session\)/g)).toHaveLength(2);
  expect(load).toContain("if (generation !== state.loadGeneration || !sameAccount(session,state.session)) return false;");
});

test("private media previews are invalidated when the detail closes or the account changes", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  expect(source).toContain("detailGeneration:0");
  const close = source.slice(source.indexOf("const closeDetail ="), source.indexOf("const showDetail ="));
  expect(close).toContain("state.detailGeneration += 1;");
  const show = source.slice(source.indexOf("const showDetail ="), source.indexOf("const patchCurrent ="));
  expect(show).toContain("const generation = ++state.detailGeneration;");
  expect(show).toContain("const session = state.session;");
  expect(show).toContain('request("/api/media/"+encodeURIComponent(item.id)+"/preview",{},session)');
  expect(show).toContain("generation !== state.detailGeneration || !sameAccount(session,state.session) || state.current?.id !== item.id");
  expect(show).toContain("generation === state.detailGeneration && sameAccount(session,state.session) && state.current?.id === item.id");
});

test("media uploads stay bound to the session that started them", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  const upload = source.slice(source.indexOf("const uploadFile ="), source.indexOf("const uploadBlob ="));
  expect(upload).toContain("const session = state.session;");
  expect(upload).toContain("const generation = state.loadGeneration;");
  expect(upload).toContain("signal:controller.signal");
  expect(upload).toContain("},activeSession);");
  expect(upload).toContain("generation !== state.loadGeneration || !sameAccount(session,state.session)");
});

test("account changes abort in-flight private media uploads", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  expect(source).toContain("uploadControllers:new Set()");
  const sync = source.slice(source.indexOf("const syncSession ="), source.indexOf("if(!client)"));
  expect(sync).toContain("state.uploadControllers.forEach(controller => controller.abort());");
  expect(sync).toContain("state.uploadControllers.clear();");
});


test("an in-flight upload is canceled on account switch and cannot overwrite the new account UI", async ({ page }) => {
  await page.setContent(`
    <div id="mediaLibraryApp">
      <div id="mediaLibraryStatus"></div>
      <input id="mediaUploadInput" type="file" />
      <button id="mediaLoadMore"></button>
      <div id="mediaLibraryGrid"></div>
      <div id="mediaStatTotal"></div><div id="mediaStatVideo"></div>
      <div id="mediaStatAudio"></div><div id="mediaStatImage"></div>
      <input id="mediaSearch" /><select id="mediaSort"><option value="newest">newest</option></select>
      <aside id="mediaDetailPanel" hidden>
        <div id="mediaDetailTitle"></div><div id="mediaDetailFacts"></div>
        <div id="mediaDetailPreview"></div><div id="mediaDetailStatus"></div>
        <form id="mediaMetadataForm">
          <input id="mediaEditName" /><select id="mediaEditCategory"></select>
          <input id="mediaEditCollection" /><input id="mediaEditTags" />
          <textarea id="mediaEditDescription"></textarea><button id="mediaMetadataSave"></button>
        </form>
        <button id="mediaFavoriteToggle"></button><button id="mediaArchiveToggle"></button><button id="mediaTrashToggle"></button>
        <button id="mediaDownload"></button><button id="mediaUseInAudio"></button>
      </aside>
    </div>
  `);
  await page.evaluate(() => {
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: { getItem: () => null, setItem() {}, removeItem() {} }
    });
    const sessionA = { access_token: "token-account-a", user: { id: "account-a" } };
    window.__sessionCallback = null;
    window.PWA_SUPABASE_CONFIG = { url: "https://supabase.example", publishableKey: "public-test-key" };
    window.supabase = {
      createClient: () => ({
        auth: {
          getSession: async () => ({ data: { session: sessionA } }),
          onAuthStateChange: callback => { window.__sessionCallback = callback; return { data: { subscription: { unsubscribe() {} } } }; }
        }
      })
    };
    window.__uploadAuth = null;
    window.__listAuth = [];
    window.__uploadAborted = false;
    window.fetch = (url, options = {}) => {
      const headers = new Headers(options.headers || {});
      if (String(url).includes("/api/media/upload")) {
        window.__uploadAuth = headers.get("Authorization");
        return new Promise((resolve, reject) => {
          options.signal.addEventListener("abort", () => {
            window.__uploadAborted = true;
            reject(new DOMException("Upload aborted after account change", "AbortError"));
          }, { once: true });
        });
      }
      if (String(url).includes("/api/media?")) {
        window.__listAuth.push(headers.get("Authorization"));
        return Promise.resolve(new Response(JSON.stringify({ items: [] }), {
          status: 200, headers: { "Content-Type": "application/json" }
        }));
      }
      return Promise.resolve(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
    };
  });
  await page.addScriptTag({ path: path.resolve("media-library.js") });
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Каталог готов");
  await page.locator("#mediaUploadInput").setInputFiles({
    name: "private-sample.png",
    mimeType: "image/png",
    buffer: Buffer.from("sample-image-bytes")
  });
  await expect.poll(() => page.evaluate(() => window.__uploadAuth)).toBe("Bearer token-account-a");

  await page.evaluate(() => {
    window.__sessionCallback("SIGNED_IN", {
      access_token: "token-account-b",
      user: { id: "account-b" }
    });
  });

  await expect.poll(() => page.evaluate(() => window.__uploadAborted)).toBe(true);
  await expect.poll(() => page.evaluate(() => window.__listAuth.includes("Bearer token-account-b"))).toBe(true);
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Каталог готов");
  await expect(page.locator("#mediaLibraryStatus")).not.toContainText("Не удалось загрузить");
});


async function mountMediaLibraryForDetailRace(page, actionPath, mediaType = "image/png", mediaName = "private.png") {
  await page.setContent(`
    <div id="mediaLibraryApp">
      <div id="mediaLibraryStatus"></div>
      <input id="mediaUploadInput" type="file" />
      <button id="mediaLoadMore"></button>
      <div id="mediaLibraryGrid"></div>
      <div id="mediaStatTotal"></div><div id="mediaStatVideo"></div>
      <div id="mediaStatAudio"></div><div id="mediaStatImage"></div>
      <input id="mediaSearch" /><select id="mediaSort"><option value="newest">newest</option></select>
      <aside id="mediaDetailPanel" hidden>
        <div id="mediaDetailTitle"></div><div id="mediaDetailFacts"></div>
        <div id="mediaDetailPreview"></div><div id="mediaDetailStatus"></div>
        <form id="mediaMetadataForm">
          <input id="mediaEditName" /><select id="mediaEditCategory"><option value="image">image</option></select>
          <input id="mediaEditCollection" /><input id="mediaEditTags" />
          <textarea id="mediaEditDescription"></textarea><button id="mediaMetadataSave"></button>
        </form>
        <button id="mediaFavoriteToggle"></button><button id="mediaArchiveToggle"></button><button id="mediaTrashToggle"></button>
        <button id="mediaDownload"></button><button id="mediaUseInAudio"></button>
      </aside>
    </div>
  `);
  await page.evaluate(({ actionPath: path, mediaType, mediaName }) => {
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      value: { getItem: () => null, setItem() {}, removeItem() {} }
    });
    const sessionA = { access_token: "token-account-a", user: { id: "account-a" } };
    window.__sessionCallback = null;
    window.__detailActionStarted = false;
    window.__detailActionAborted = false;
    window.__downloadClicks = 0;
    window.PWA_SUPABASE_CONFIG = { url: "https://supabase.example", publishableKey: "public-test-key" };
    window.supabase = {
      createClient: () => ({
        auth: {
          getSession: async () => ({ data: { session: sessionA } }),
          onAuthStateChange: callback => { window.__sessionCallback = callback; return { data: { subscription: { unsubscribe() {} } } }; }
        }
      })
    };
    window.URL.createObjectURL = () => "blob:private-test";
    window.URL.revokeObjectURL = () => {};
    window.HTMLAnchorElement.prototype.click = function () { window.__downloadClicks += 1; };
    window.fetch = (url, options = {}) => {
      const headers = new Headers(options.headers || {});
      if (String(url).includes("/api/media?")) {
        return Promise.resolve(new Response(JSON.stringify({
          items: [{
            id: "asset-a", file_name: mediaName, file_type: mediaType,
            created_at: "2026-12-18T00:00:00Z", metadata: { size_bytes: 12 }
          }]
        }), { status: 200, headers: { "Content-Type": "application/json" } }));
      }
      if (String(url).includes("/preview")) {
        return Promise.resolve(new Response(new Blob(["preview-audio-bytes"], { type: mediaType }), { status: 200 }));
      }
      if (String(url).startsWith("blob:")) {
        return Promise.resolve(new Response(new Blob(["preview-audio-bytes"], { type: mediaType }), { status: 200 }));
      }
      if (String(url).includes(path)) {
        window.__detailActionStarted = headers.get("Authorization") === "Bearer token-account-a";
        return new Promise((resolve, reject) => {
          options.signal.addEventListener("abort", () => {
            window.__detailActionAborted = true;
            reject(new DOMException("Private action aborted after account switch", "AbortError"));
          }, { once: true });
        });
      }
      return Promise.resolve(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
    };
  }, { actionPath, mediaType, mediaName });
  await page.addScriptTag({ path: path.resolve("media-library.js") });
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Загружено материалов: 1");
  await page.locator('[data-media-open="asset-a"]').click();
  await expect(page.locator("#mediaDetailStatus")).toContainText("Приватный предпросмотр готов");
}

test("trash and restore actions are aborted on account switch", async ({ page }) => {
  await mountMediaLibraryForDetailRace(page, "/api/media/asset-a/trash");
  page.on("dialog", dialog => dialog.accept());
  await page.locator("#mediaTrashToggle").click();
  await expect.poll(() => page.evaluate(() => window.__detailActionStarted)).toBe(true);
  await page.evaluate(() => window.__sessionCallback("SIGNED_IN", {
    access_token: "token-account-b", user: { id: "account-b" }
  }));
  await expect.poll(() => page.evaluate(() => window.__detailActionAborted)).toBe(true);
  await expect(page.locator("#mediaDetailPanel")).toBeHidden();
  await expect.poll(() => page.evaluate(() => window.__downloadClicks)).toBe(0);
});

test("metadata updates are aborted and cannot cross an account switch", async ({ page }) => {
  await mountMediaLibraryForDetailRace(page, "/api/media/asset-a");
  await page.locator("#mediaFavoriteToggle").click();
  await expect.poll(() => page.evaluate(() => window.__detailActionStarted)).toBe(true);
  await page.evaluate(() => window.__sessionCallback("SIGNED_IN", {
    access_token: "token-account-b", user: { id: "account-b" }
  }));
  await expect.poll(() => page.evaluate(() => window.__detailActionAborted)).toBe(true);
  await expect(page.locator("#mediaDetailPanel")).toBeHidden();
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Загружено материалов: 1");
});

test("private downloads are aborted and never delivered after an account switch", async ({ page }) => {
  await mountMediaLibraryForDetailRace(page, "/api/media/asset-a/download");
  await page.locator("#mediaDownload").click();
  await expect.poll(() => page.evaluate(() => window.__detailActionStarted)).toBe(true);
  await page.evaluate(() => window.__sessionCallback("SIGNED_IN", {
    access_token: "token-account-b", user: { id: "account-b" }
  }));
  await expect.poll(() => page.evaluate(() => window.__detailActionAborted)).toBe(true);
  await expect.poll(() => page.evaluate(() => window.__downloadClicks)).toBe(0);
  await expect(page.locator("#mediaDetailPanel")).toBeHidden();
});

test("media archive can be restored without deleting the original asset", async ({ page }) => {
  await mountMediaLibraryForDetailRace(page, "/unused-action");
  await page.evaluate(() => {
    window.__archivePatches = [];
    const asset = {
      id: "asset-a",
      file_name: "private.png",
      file_type: "image/png",
      created_at: "2026-12-18T00:00:00Z",
      metadata: { size_bytes: 12, is_archived: false }
    };
    window.fetch = async (url, options = {}) => {
      if (String(url).includes("/api/media/asset-a") && options.method === "PATCH") {
        const patch = JSON.parse(options.body);
        window.__archivePatches.push(patch);
        asset.metadata = { ...asset.metadata, ...patch };
        return new Response(JSON.stringify({ ...asset, metadata: { ...asset.metadata } }), {
          status: 200,
          headers: { "Content-Type": "application/json" }
        });
      }
      if (String(url).includes("/api/media?")) {
        return new Response(JSON.stringify({ items: [{ ...asset, metadata: { ...asset.metadata } }] }), {
          status: 200,
          headers: { "Content-Type": "application/json" }
        });
      }
      if (String(url).includes("/preview")) {
        return new Response(new Blob(["preview"], { type: "image/png" }), { status: 200 });
      }
      return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
    };
  });

  page.on("dialog", dialog => dialog.accept());
  await page.locator("#mediaArchiveToggle").click();
  await expect.poll(() => page.evaluate(() => window.__archivePatches.length)).toBe(1);
  await expect.poll(() => page.evaluate(() => window.__archivePatches[0].is_archived)).toBe(true);
  await expect(page.locator("#mediaArchiveToggle")).toHaveText("Вернуть из архива");
  await expect(page.locator("#mediaDetailStatus")).toHaveText("Материал в архиве.");

  await page.locator("#mediaArchiveToggle").click();
  await expect.poll(() => page.evaluate(() => window.__archivePatches.length)).toBe(2);
  await expect.poll(() => page.evaluate(() => window.__archivePatches[1].is_archived)).toBe(false);
  await expect(page.locator("#mediaArchiveToggle")).toHaveText("В архив");
  await expect(page.locator("#mediaDetailStatus")).toHaveText("Материал восстановлен.");
  await expect.poll(() => page.evaluate(() => window.__archivePatches.length)).toBe(2);
});


test("audio media opens in the audio studio as a local Blob without re-uploading", async ({ page }) => {
  await mountMediaLibraryForDetailRace(page, "/unused-action", "audio/webm", "voice-take.webm");
  await page.evaluate(() => {
    window.__audioHandoff = null;
    window.PWAStudioAudioLab = {
      loadMediaBlob(blob, name) {
        window.__audioHandoff = {
          isBlob: blob instanceof Blob,
          type: blob.type,
          size: blob.size,
          name
        };
      }
    };
  });
  await page.locator("#mediaUseInAudio").click();
  await expect.poll(() => page.evaluate(() => window.__audioHandoff)).toEqual({
    isBlob: true,
    type: "audio/webm",
    size: 19,
    name: "voice-take.webm"
  });
  await expect(page.locator("#mediaDetailPanel")).toBeHidden();
});


test("media upload idempotency distinguishes files with identical metadata but different bytes", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  const key = source.slice(source.indexOf("const makeIdempotencyKey ="), source.indexOf("const uploadFile ="));
  expect(key).toContain("await file.arrayBuffer()");
  expect(key).toContain("bytes.set(content,prefix.length)");
  expect(key).toContain('crypto.subtle.digest("SHA-256",bytes)');
});


test("media uploads wait for an in-flight catalog load before refreshing the new asset", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  expect(source).toContain("loadIdleWaiters:new Set()");
  expect(source).toContain("const waitForLoadIdle = () => state.busy");
  expect(source).toContain("await waitForLoadIdle();");
  expect(source).toContain("refreshed = await load(false);");
  const upload = source.slice(source.indexOf("const uploadFile ="), source.indexOf("const uploadBlob ="));
  expect(upload).toContain("refreshAfterUpload(generation,state.session)");
});


test("same-account token refresh does not reset the catalog or abort a selected upload", async ({ page }) => {
  await page.setContent(`
    <div id="mediaLibraryApp">
      <div id="mediaLibraryStatus"></div><input id="mediaUploadInput" type="file" />
      <button id="mediaLoadMore"></button><div id="mediaLibraryGrid"></div>
      <div id="mediaStatTotal"></div><div id="mediaStatVideo"></div>
      <div id="mediaStatAudio"></div><div id="mediaStatImage"></div>
      <input id="mediaSearch" /><select id="mediaSort"><option value="newest">newest</option></select>
      <aside id="mediaDetailPanel" hidden><div id="mediaDetailTitle"></div><div id="mediaDetailFacts"></div>
        <div id="mediaDetailPreview"></div><div id="mediaDetailStatus"></div>
        <form id="mediaMetadataForm"><input id="mediaEditName" /><select id="mediaEditCategory"></select>
          <input id="mediaEditCollection" /><input id="mediaEditTags" /><textarea id="mediaEditDescription"></textarea>
          <button id="mediaMetadataSave"></button></form>
        <button id="mediaFavoriteToggle"></button><button id="mediaArchiveToggle"></button>
        <button id="mediaTrashToggle"></button><button id="mediaDownload"></button><button id="mediaUseInAudio"></button>
      </aside>
    </div>`);
  await page.evaluate(() => {
    Object.defineProperty(window, "localStorage", { configurable:true, value:{getItem:()=>null,setItem(){},removeItem(){}} });
    const first={access_token:"token-a",user:{id:"same-user"}};
    window.__authCallback=null; window.__uploadStarted=false; window.__uploadAborted=false; window.__listCount=0;
    window.PWA_SUPABASE_CONFIG={url:"https://supabase.example",publishableKey:"public-test-key"};
    window.supabase={createClient:()=>({auth:{
      getSession:async()=>({data:{session:first}}),
      onAuthStateChange:callback=>{window.__authCallback=callback;return {data:{subscription:{unsubscribe(){}}}};}
    }})};
    window.fetch=(url,options={})=>{
      if(String(url).includes("/api/media/upload")){
        window.__uploadStarted=true;
        return new Promise((resolve,reject)=>options.signal.addEventListener("abort",()=>{
          window.__uploadAborted=true;reject(new DOMException("aborted","AbortError"));
        },{once:true}));
      }
      if(String(url).includes("/api/media?")){
        window.__listCount++;
        return Promise.resolve(new Response(JSON.stringify({items:[]}),{status:200,headers:{"Content-Type":"application/json"}}));
      }
      return Promise.resolve(new Response("{}",{status:200,headers:{"Content-Type":"application/json"}}));
    };
  });
  await page.addScriptTag({path:path.resolve("media-library.js")});
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Каталог готов");
  await page.locator("#mediaUploadInput").setInputFiles({name:"third-photo.png",mimeType:"image/png",buffer:Buffer.from("third-photo-content")});
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Загружаем");
  await expect.poll(()=>page.evaluate(()=>window.__uploadStarted)).toBe(true);
  await page.evaluate(()=>window.__authCallback("TOKEN_REFRESHED",{
    access_token:"token-b",user:{id:"same-user"}
  }));
  await expect.poll(()=>page.evaluate(()=>window.__uploadAborted)).toBe(false);
  await expect.poll(()=>page.evaluate(()=>window.__listCount)).toBe(1);
  await expect(page.locator("#mediaLibraryStatus")).toContainText("Загружаем");
});


test("catalog refresh keeps already-rendered media cards visible while the request is pending", () => {
  const source = fs.readFileSync(path.resolve("media-library.js"), "utf8");
  const load = source.slice(source.indexOf("const load = async"), source.indexOf("const waitForLoadIdle"));
  const reset = load.slice(load.indexOf("if (!append)"), load.indexOf("try {"));
  expect(reset).not.toContain("state.items=[]");
  expect(reset).toContain("if (!state.items.length) grid.innerHTML=");
  expect(reset).toContain("Обновляем список материалов");
  expect(load).toContain("if (state.items.length) render();");
});
