const { test } = require("node:test");
const assert = require("node:assert/strict");
const { create, KEY, TTL_MS } = require("../movie-generator-handoff.js");
function memory() { const values = new Map(); return { getItem:k=>values.get(k)||null, setItem:(k,v)=>values.set(k,v), removeItem:k=>values.delete(k), values }; }
const sample = now => ({ ownerId:"user-1", projectId:"project-1", characterId:"character-1", referenceAssetIds:["asset-1","asset-2"], createdAt:now, expiresAt:now+TTL_MS });

test("writes only minimal owner-scoped IDs and reads them for the same owner", () => {
  const storage=memory(), handoff=create(storage), now=1000;
  assert.equal(handoff.write({...sample(now), privateUrl:"https://private.invalid", base64:"secret"},now),true);
  const value=handoff.read("user-1",now+1);
  assert.deepEqual(value,sample(now));
  assert.equal(JSON.stringify(value).includes("private"),false);
});
test("clears payload on owner mismatch", () => {
  const storage=memory(), handoff=create(storage);
  handoff.write(sample(1000),1000);
  assert.equal(handoff.read("user-2",1001),null);
  assert.equal(storage.getItem(KEY),null);
});
test("clears expired and malformed payloads", () => {
  const storage=memory(), handoff=create(storage);
  handoff.write(sample(1000),1000);
  assert.equal(handoff.read("user-1",1000+TTL_MS),null);
  storage.setItem(KEY,"{broken");
  assert.equal(handoff.read("user-1",1001),null);
});
test("rejects more than eight references, invalid IDs, duplicates are normalized", () => {
  const storage=memory(), handoff=create(storage);
  assert.equal(handoff.write({...sample(1000),referenceAssetIds:Array.from({length:9},(_,i)=>"asset-"+i)},1000),false);
  assert.equal(handoff.write({...sample(1000),referenceAssetIds:["asset-1","bad/id"]},1000),false);
  assert.equal(handoff.write({...sample(1000),referenceAssetIds:["asset-1","asset-1"]},1000),true);
  assert.deepEqual(handoff.read("user-1",1001).referenceAssetIds,["asset-1"]);
});
test("clear removes the handoff for account changes", () => {
  const storage=memory(), handoff=create(storage);
  handoff.write(sample(1000),1000); handoff.clear();
  assert.equal(storage.getItem(KEY),null);
});
