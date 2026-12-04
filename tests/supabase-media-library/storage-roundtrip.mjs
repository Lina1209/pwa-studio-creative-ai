import assert from "node:assert/strict";

const api = process.env.API_URL;
const anonKey = process.env.ANON_KEY;
const serviceKey = process.env.SERVICE_ROLE_KEY;
for (const [name, value] of Object.entries({ API_URL: api, ANON_KEY: anonKey, SERVICE_ROLE_KEY: serviceKey })) {
  assert.ok(value, `Missing required local Supabase value: ${name}`);
}

const password = "Local-CI-only-Password-123!";
const headers = (key, token) => ({
  apikey: key,
  Authorization: `Bearer ${token}`,
});

async function request(path, options = {}) {
  return fetch(`${api}${path}`, options);
}

async function createUser(email) {
  const response = await request("/auth/v1/admin/users", {
    method: "POST",
    headers: { ...headers(serviceKey, serviceKey), "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, email_confirm: true }),
  });
  const body = await response.json();
  assert.equal(response.status, 200, `Admin create user failed: ${response.status} ${JSON.stringify(body)}`);
  return body;
}

async function signIn(email) {
  const response = await request("/auth/v1/token?grant_type=password", {
    method: "POST",
    headers: { apikey: anonKey, "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const body = await response.json();
  assert.equal(response.status, 200, `Password sign-in failed: ${response.status} ${JSON.stringify(body)}`);
  return body;
}

async function rest(path, token, method = "GET", body, prefer) {
  const h = { ...headers(anonKey, token), "Content-Type": "application/json" };
  if (prefer) h.Prefer = prefer;
  const response = await request(path, {
    method,
    headers: h,
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  const raw = await response.text();
  let parsed;
  try { parsed = raw ? JSON.parse(raw) : null; } catch { parsed = raw; }
  return { response, body: parsed };
}

const stamp = Date.now();
const userA = await createUser(`media-owner-a-${stamp}@example.test`);
const userB = await createUser(`media-owner-b-${stamp}@example.test`);
const sessionA = await signIn(userA.email);
const sessionB = await signIn(userB.email);
const idA = userA.id;
const idB = userB.id;

const projectResult = await rest("/rest/v1/projects?select=id,owner_id", sessionA.access_token, "POST", {
  owner_id: idA, title: "Disposable media test", project_type: "movie",
}, "return=representation");
assert.equal(projectResult.response.status, 201, `Project insert failed: ${JSON.stringify(projectResult.body)}`);
const project = projectResult.body[0];

const objectPath = `${idA}/roundtrip-${stamp}.txt`;
const payload = "PWA Studio isolated Storage round-trip";
const upload = await request(`/storage/v1/object/studio-media/${objectPath}`, {
  method: "POST",
  headers: { ...headers(anonKey, sessionA.access_token), "Content-Type": "text/plain", "x-upsert": "false" },
  body: payload,
});
assert.ok(upload.status === 200 || upload.status === 201, `Owner upload failed: ${upload.status} ${await upload.text()}`);

const assetResult = await rest("/rest/v1/media_assets?select=id,owner_id,storage_path", sessionA.access_token, "POST", {
  owner_id: idA,
  project_id: project.id,
  file_name: `roundtrip-${stamp}.txt`,
  file_type: "text/plain",
  storage_path: objectPath,
  bucket_id: "studio-media",
  asset_kind: "document",
  source_kind: "upload",
  metadata: { test: true },
}, "return=representation");
assert.equal(assetResult.response.status, 201, `Asset insert failed: ${JSON.stringify(assetResult.body)}`);
const asset = assetResult.body[0];

const ownerDownload = await request(`/storage/v1/object/authenticated/studio-media/${objectPath}`, {
  headers: headers(anonKey, sessionA.access_token),
});
assert.equal(ownerDownload.status, 200, "Owner could not download private object");
assert.equal(await ownerDownload.text(), payload, "Downloaded bytes differ from uploaded bytes");

const otherDownload = await request(`/storage/v1/object/authenticated/studio-media/${objectPath}`, {
  headers: headers(anonKey, sessionB.access_token),
});
assert.ok([400, 403, 404].includes(otherDownload.status), `Other owner unexpectedly accessed private object: ${otherDownload.status}`);

const otherAsset = await rest(`/rest/v1/media_assets?id=eq.${asset.id}&select=id`, sessionB.access_token);
assert.equal(otherAsset.response.status, 200);
assert.deepEqual(otherAsset.body, [], "RLS exposed owner A media asset to owner B");

const signed = await request(`/storage/v1/object/sign/studio-media/${objectPath}`, {
  method: "POST",
  headers: { ...headers(anonKey, sessionA.access_token), "Content-Type": "application/json" },
  body: JSON.stringify({ expiresIn: 60 }),
});
const signedBody = await signed.json();
assert.equal(signed.status, 200, `Signed URL creation failed: ${JSON.stringify(signedBody)}`);
const signedPath = signedBody.signedURL ?? signedBody.signedUrl;
assert.ok(signedPath, "Storage did not return a signed URL");
const signedUrl = signedPath.startsWith("http")
  ? signedPath
  : `${api}/storage/v1${signedPath.startsWith("/") ? signedPath : `/${signedPath}`}`;
const signedDownload = await fetch(signedUrl);
assert.equal(signedDownload.status, 200, "Signed download URL did not work");
assert.equal(await signedDownload.text(), payload, "Signed download bytes differ");

const archiveAt = new Date().toISOString();
const archived = await rest(`/rest/v1/media_assets?id=eq.${asset.id}`, sessionA.access_token, "PATCH", {
  archived_at: archiveAt,
}, "return=representation");
assert.equal(archived.response.status, 200, `Archive metadata update failed: ${JSON.stringify(archived.body)}`);
assert.ok(archived.body[0]?.archived_at, "Asset was not marked archived");

const objectAfterArchive = await request(`/storage/v1/object/authenticated/studio-media/${objectPath}`, {
  headers: headers(anonKey, sessionA.access_token),
});
assert.equal(objectAfterArchive.status, 200, "Archiving unexpectedly removed or hid the Storage object");

const restored = await rest(`/rest/v1/media_assets?id=eq.${asset.id}`, sessionA.access_token, "PATCH", {
  archived_at: null,
}, "return=representation");
assert.equal(restored.response.status, 200, `Restore metadata update failed: ${JSON.stringify(restored.body)}`);
assert.equal(restored.body[0]?.archived_at, null, "Asset was not restored");

const publicAttempt = await request(`/storage/v1/object/public/studio-media/${objectPath}`, { headers: { apikey: anonKey } });
assert.ok([400, 401, 403, 404].includes(publicAttempt.status), `Private object was publicly accessible: ${publicAttempt.status}`);

console.log("Supabase Auth + private Storage + PostgREST round-trip passed", {
  ownerA: idA,
  ownerB: idB,
  assetId: asset.id,
  checks: ["Auth users", "owner upload", "owner download", "cross-owner Storage denial", "PostgREST RLS", "signed URL", "archive preserves object", "restore", "private bucket"],
});
