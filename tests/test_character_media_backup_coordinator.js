"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { webcrypto } = require("node:crypto");

const source = fs.readFileSync("character-media-backup-coordinator.js", "utf8");
const sandbox = { crypto: webcrypto, Blob, Map };
sandbox.globalThis = sandbox;
vm.runInNewContext(source, sandbox, { filename: "character-media-backup-coordinator.js" });
const coordinator = sandbox.PWACharacterMediaBackupCoordinator;
const owner = "11111111-1111-4111-8111-111111111111";
const localCharacter = "22222222-2222-4222-8222-222222222222";
const cloudCharacter = "33333333-3333-4333-8333-333333333333";
const reference = "44444444-4444-4444-8444-444444444444";
const asset = "55555555-5555-4555-8555-555555555555";
const blob = new Blob(["image-bytes"], { type: "image/png" });
const localItems = [{ id: localCharacter, referenceImages: [{ id: reference, name: "face.png" }] }];
const freshCloudMap = () => new Map([[localCharacter, { id: cloudCharacter, source_local_id: localCharacter, version: 1, reference_data: { referenceImages: [] } }]]);
const cloudByLocalId = freshCloudMap();
const digest = async value => Buffer.from(await webcrypto.subtle.digest("SHA-256", await value.arrayBuffer())).toString("hex");

function transfer(overrides = {}) {
  const calls = [];
  return {
    calls,
    async uploadAsset(input) {
      calls.push(["upload", input]);
      return {
        assetId: asset, characterId: cloudCharacter, localReferenceId: reference,
        sha256: await digest(blob), sizeBytes: blob.size, mimeType: blob.type,
        ...overrides.upload
      };
    },
    async waitForReady(input) {
      calls.push(["ready", input]);
      return {
        assetId: asset, characterId: cloudCharacter, localReferenceId: reference,
        sha256: await digest(blob), sizeBytes: blob.size, mimeType: blob.type, status: "ready",
        ...overrides.ready
      };
    },
    async attachAsset(input) {
      calls.push(["attach", input]);
      return {
        characterId: cloudCharacter, characterVersion: input.expectedCharacterVersion + 1,
        slotId: input.slotId, assetLocalReferenceId: input.assetLocalReferenceId,
        assetId: asset, attachmentStatus: "attached", operationId: input.operationId,
        receiptId: "88888888-8888-4888-8888-888888888888",
        ...overrides.attach
      };
    }
  };
}

(async () => {
  const good = transfer();
  const result = await coordinator.backupCharacterMedia({
    ownerId: owner, localItems, cloudByLocalId, getLocalBlob: async (id, ownerId) => {
      assert.equal(id, reference); assert.equal(ownerId, owner); return blob;
    }, mediaTransfer: good, isCurrent: () => true
  });
  assert.equal(result.uploadedAndVerified, 1);
  assert.equal(result.results[0].cloudAssetId, asset);
  assert.equal(result.attached, 1);
  assert.equal(result.results[0].status, "attached");
  assert.equal(cloudByLocalId.get(localCharacter).version, 2);
  assert.deepEqual(good.calls.map(x => x[0]), ["upload", "ready", "attach"]);
  console.log("PASS uploads, verifies, and atomically attaches local Blob with version increment");

  const stagedBlobId = "66666666-6666-4666-8666-666666666666";
  const stableSlotId = "77777777-7777-4777-8777-777777777777";
  const restoredTransfer = transfer();
  const restored = await coordinator.backupCharacterMedia({
    ownerId: owner,
    localItems: [{ id: localCharacter, referenceImages: [{
      id: stagedBlobId, slotId: stableSlotId, assetLocalReferenceId: reference, name: "restored.png"
    }]}],
    cloudByLocalId: freshCloudMap(),
    getLocalBlob: async (id, ownerId) => {
      assert.equal(id, stagedBlobId, "restored Blob must be read by its staged IndexedDB key");
      assert.equal(ownerId, owner);
      return blob;
    },
    mediaTransfer: restoredTransfer,
    isCurrent: () => true
  });
  assert.equal(restored.uploadedAndVerified, 1);
  assert.equal(restored.results[0].localBlobId, stagedBlobId);
  assert.equal(restored.results[0].slotId, stableSlotId);
  assert.equal(restored.results[0].localReferenceId, reference);
  assert.equal(restoredTransfer.calls[0][1].localReferenceId, reference, "upload must retain the immutable cloud identity");
  console.log("PASS restored Blob key remains local while upload preserves stable slot and cloud asset identity");

  let uploadCalls = 0, current = true;
  await assert.rejects(() => coordinator.backupCharacterMedia({
    ownerId: owner, localItems, cloudByLocalId: freshCloudMap(),
    getLocalBlob: async () => { current = false; return blob; },
    mediaTransfer: { async uploadAsset() { uploadCalls++; }, async waitForReady() {}, async attachAsset() {} },
    isCurrent: () => current
  }), /Account changed/);
  assert.equal(uploadCalls, 0);
  console.log("PASS account switch after local read prevents cloud upload");

  let missingUploadCalls = 0;
  await assert.rejects(() => coordinator.backupCharacterMedia({
    ownerId: owner, localItems, cloudByLocalId: freshCloudMap(), getLocalBlob: async () => null,
    mediaTransfer: { async uploadAsset() { missingUploadCalls++; }, async waitForReady() {}, async attachAsset() {} },
    isCurrent: () => true
  }), /Blob is missing/);
  assert.equal(missingUploadCalls, 0);
  console.log("PASS missing or foreign-owner Blob fails closed before upload");

  const wrongAck = transfer({ upload: { sha256: "0".repeat(64) } });
  await assert.rejects(() => coordinator.backupCharacterMedia({
    ownerId: owner, localItems, cloudByLocalId: freshCloudMap(), getLocalBlob: async () => blob,
    mediaTransfer: wrongAck, isCurrent: () => true
  }), /acknowledgement does not match/);
  assert.equal(wrongAck.calls.length, 1);
  console.log("PASS mismatched upload acknowledgement is rejected before readiness polling");

  const notReady = transfer({ ready: { status: "object_uploaded" } });
  await assert.rejects(() => coordinator.backupCharacterMedia({
    ownerId: owner, localItems, cloudByLocalId: freshCloudMap(), getLocalBlob: async () => blob,
    mediaTransfer: notReady, isCurrent: () => true
  }), /did not reach the exact verified ready state/);
  console.log("PASS non-ready cloud asset is never reported as backed up");

  await assert.rejects(() => coordinator.backupCharacterMedia({
    ownerId: owner, localItems,
    cloudByLocalId: new Map([[localCharacter, { id: cloudCharacter, source_local_id: "66666666-6666-4666-8666-666666666666", version: 1, reference_data: { referenceImages: [] } }]]),
    getLocalBlob: async () => blob, mediaTransfer: transfer(), isCurrent: () => true
  }), /mapping is missing or does not match/);
  console.log("PASS cloud/local character identity mismatch is rejected");

  const alreadyAttachedCloud = { id: cloudCharacter, source_local_id: localCharacter, version: 2,
    reference_data: { referenceImages: [{ slot_id: reference, asset_local_reference_id: reference, name: "face.png", type: "image/png" }] } };
  const retryTransfer = transfer();
  const retry = await coordinator.backupCharacterMedia({
    ownerId: owner, localItems, cloudByLocalId: new Map([[localCharacter, alreadyAttachedCloud]]),
    getLocalBlob: async () => { throw new Error("already attached reference must not be read or uploaded again"); },
    mediaTransfer: retryTransfer, isCurrent: () => true
  });
  assert.equal(retry.attached, 0);
  assert.equal(retry.skippedAlreadyAttached, 1);
  assert.equal(retryTransfer.calls.length, 0);
  console.log("PASS retry skips an image already attached in the refreshed cloud manifest");

  const fullManifest = [
    "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
    "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2",
    "cccccccc-cccc-4ccc-8ccc-ccccccccccc3",
    "dddddddd-dddd-4ddd-8ddd-ddddddddddd4",
    "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee5"
  ].map(id => ({id,name:"existing.png",type:"image/png"}));
  let limitBlobReads = 0;
  const limitTransfer = transfer();
  await assert.rejects(() => coordinator.backupCharacterMedia({
    ownerId: owner,
    localItems: [{id:localCharacter,referenceImages:[
      {id:"11111111-1111-4111-8111-111111111111",name:"new-one.png"},
      {id:"22222222-2222-4222-8222-222222222222",name:"new-two.png"}
    ]}],
    cloudByLocalId: new Map([[localCharacter,{id:cloudCharacter,source_local_id:localCharacter,version:6,reference_data:{referenceImages:fullManifest}}]]),
    getLocalBlob: async () => { limitBlobReads++; return blob; },
    mediaTransfer: limitTransfer,
    isCurrent: () => true
  }), /limit is six images/);
  assert.equal(limitBlobReads,0);
  assert.equal(limitTransfer.calls.length,0);
  console.log("PASS six-image manifest limit is checked before any Blob read or cloud upload");

  const noRefs = await coordinator.backupCharacterMedia({
    ownerId: owner, localItems: [{ id: localCharacter, referenceImages: [] }],
    cloudByLocalId, getLocalBlob: async () => null, mediaTransfer: transfer(), isCurrent: () => true
  });
  assert.equal(noRefs.uploadedAndVerified, 0);
  assert.equal(noRefs.skippedWithoutLocalReferences, 1);
  console.log("PASS empty reference list is a safe no-op");

  console.log("All character media backup coordinator tests passed.");
})().catch(error => { console.error(error); process.exitCode = 1; });
