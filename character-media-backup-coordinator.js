/* Isolated, retry-safe Character Library media backup coordinator.
 * Metadata passports must already exist in the cloud. This module uploads only
 * local image Blobs; it never edits metadata, deletes remote assets, or activates UI.
 */
(() => {
  "use strict";
  const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
  const LOCAL_REFERENCE = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}(-[a-z0-9_-]{8,80})?$/i;
  const MIME = new Set(["image/png", "image/jpeg", "image/webp"]);
  const MAX_BYTES = 8 * 1024 * 1024;
  const fail = message => { throw new Error(message); };
  const current = (isCurrent, ownerId) => {
    if (typeof isCurrent !== "function" || isCurrent(ownerId) !== true)
      fail("Account changed or is no longer current; media backup stopped.");
  };
  const sha256 = async blob => {
    if (!(blob instanceof Blob) || blob.size < 1 || blob.size > MAX_BYTES || !MIME.has(blob.type))
      fail("Local image is missing or outside the supported size/MIME limits.");
    if (!globalThis.crypto?.subtle) fail("SHA-256 is unavailable in this browser.");
    const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
  };

  async function backupCharacterMedia({ ownerId, localItems, cloudByLocalId, getLocalBlob, mediaTransfer, isCurrent = () => true }) {
    if (typeof ownerId !== "string" || !UUID.test(ownerId)) fail("A valid signed-in owner ID is required.");
    if (!Array.isArray(localItems) || localItems.length > 100) fail("Local character inventory is invalid.");
    if (!(cloudByLocalId instanceof Map)) fail("Cloud character identity map is required.");
    if (typeof getLocalBlob !== "function") fail("Owner-scoped local Blob reader is required.");
    if (!mediaTransfer || typeof mediaTransfer.uploadAsset !== "function" || typeof mediaTransfer.waitForReady !== "function" || typeof mediaTransfer.attachAsset !== "function")
      fail("Verified cloud media transfer and atomic attachment adapter is incomplete.");
    current(isCurrent, ownerId);

    const seenCharacters = new Set();
    const seenReferences = new Set();
    const results = [];
    let skippedWithoutLocalReferences = 0;
    let skippedAlreadyAttached = 0;

    for (const local of localItems) {
      current(isCurrent, ownerId);
      if (!local || typeof local.id !== "string" || !UUID.test(local.id) || seenCharacters.has(local.id))
        fail("Local character identity is invalid or duplicated.");
      seenCharacters.add(local.id);
      const cloud = cloudByLocalId.get(local.id);
      if (!cloud || typeof cloud.id !== "string" || !UUID.test(cloud.id) || cloud.source_local_id !== local.id)
        fail("Cloud passport mapping is missing or does not match the local character.");
      if (!Number.isSafeInteger(cloud.version) || cloud.version < 1) fail("Cloud character version is invalid.");
      let existingManifest = cloud.reference_data?.referenceImages === undefined ? [] : cloud.reference_data.referenceImages;
      if (!Array.isArray(existingManifest) || existingManifest.length > 6) fail("Cloud reference manifest is invalid.");
      const attachedBySlot = new Map(), attachedAssets = new Set();
      for (const item of existingManifest) {
        const slot = item?.slot_id ?? item?.slotId ?? item?.id;
        const assetIdentity = item?.asset_local_reference_id ?? item?.assetLocalReferenceId ?? item?.id;
        if (typeof slot !== "string" || !LOCAL_REFERENCE.test(slot) || typeof assetIdentity !== "string" || !LOCAL_REFERENCE.test(assetIdentity) || attachedBySlot.has(slot) || attachedAssets.has(assetIdentity))
          fail("Cloud reference manifest contains invalid or duplicate identities.");
        attachedBySlot.set(slot, assetIdentity); attachedAssets.add(assetIdentity);
      }
      const refs = Array.isArray(local.referenceImages) ? local.referenceImages : [];
      if (refs.length > 6) fail("A character contains more than six local references.");
      if (!refs.length) { skippedWithoutLocalReferences++; continue; }

      // Preflight the complete resulting manifest before uploading any bytes.
      // The database transaction allows at most six total reference slots.
      const plannedSlots = new Set(), plannedAssets = new Set();
      for (const ref of refs) {
        const slot = ref?.slotId ?? ref?.slot_id ?? ref?.id;
        const assetIdentity = ref?.assetLocalReferenceId ?? ref?.asset_local_reference_id ?? ref?.id;
        if (typeof slot !== "string" || !LOCAL_REFERENCE.test(slot) ||
            typeof assetIdentity !== "string" || !LOCAL_REFERENCE.test(assetIdentity))
          fail("Local reference identity is invalid.");
        if (plannedSlots.has(slot) || plannedAssets.has(assetIdentity))
          fail("Local reference slots or immutable asset identities are duplicated.");
        plannedSlots.add(slot); plannedAssets.add(assetIdentity);
        if (attachedBySlot.has(slot)) {
          if (attachedBySlot.get(slot) !== assetIdentity) fail("Cloud reference slot is already bound to a different immutable asset.");
          continue;
        }
        if (attachedAssets.has(assetIdentity)) fail("Cloud immutable asset identity is already attached to another slot.");
      }
      const additionsCount = [...plannedSlots].filter(slot => !attachedBySlot.has(slot)).length;
      if (existingManifest.length + additionsCount > 6)
        fail("Character reference limit is six images; no cloud upload was started.");

      const seenLocalIds = new Set();
      const seenSlots = new Set();
      const seenAssetIdentities = new Set();
      for (const ref of refs) {
        current(isCurrent, ownerId);
        const localBlobId = ref?.id;
        const slotId = ref?.slotId ?? ref?.slot_id ?? localBlobId;
        const localReferenceId = ref?.assetLocalReferenceId ?? ref?.asset_local_reference_id ?? localBlobId;
        if (typeof localBlobId !== "string" || !LOCAL_REFERENCE.test(localBlobId) || seenLocalIds.has(localBlobId) ||
            typeof slotId !== "string" || !LOCAL_REFERENCE.test(slotId) || seenSlots.has(slotId) ||
            typeof localReferenceId !== "string" || !LOCAL_REFERENCE.test(localReferenceId) || seenAssetIdentities.has(localReferenceId))
          fail("Local Blob, logical slot, or immutable cloud reference identity is invalid or duplicated.");
        seenLocalIds.add(localBlobId);
        seenSlots.add(slotId);
        seenAssetIdentities.add(localReferenceId);
        const pairKey = cloud.id + ":" + slotId;
        if (seenReferences.has(pairKey)) fail("Duplicate cloud character/reference pair.");
        seenReferences.add(pairKey);
        if (attachedBySlot.has(slotId)) {
          if (attachedBySlot.get(slotId) !== localReferenceId) fail("Cloud reference slot is already bound to a different immutable asset.");
          skippedAlreadyAttached++;
          continue;
        }
        if (attachedAssets.has(localReferenceId)) fail("Cloud immutable asset identity is already attached to another slot.");
        const fileName = typeof ref.name === "string" && ref.name.trim() ? ref.name.trim().slice(0, 255) : "reference-image";
        // The local IndexedDB key and immutable cloud upload identity may differ
        // after restore. Read by the former; bind the upload by the latter.
        const blob = await getLocalBlob(localBlobId, ownerId);
        current(isCurrent, ownerId);
        if (!(blob instanceof Blob)) fail("A local reference Blob is missing or belongs to another owner.");
        const digest = await sha256(blob);
        current(isCurrent, ownerId);

        // The transfer adapter derives a stable idempotency key from owner,
        // cloud character, immutable local reference ID and content digest.
        const uploaded = await mediaTransfer.uploadAsset({
          characterId: cloud.id,
          localReferenceId,
          fileName,
          blob
        });
        current(isCurrent, ownerId);
        if (!uploaded || uploaded.characterId !== cloud.id || uploaded.localReferenceId !== localReferenceId ||
            typeof uploaded.assetId !== "string" || !UUID.test(uploaded.assetId) ||
            uploaded.sha256 !== digest || uploaded.sizeBytes !== blob.size || uploaded.mimeType !== blob.type)
          fail("Cloud upload acknowledgement does not match the exact local image.");

        const ready = await mediaTransfer.waitForReady({
          characterId: cloud.id,
          assetId: uploaded.assetId,
          localReferenceId,
          expectedSha256: digest,
          expectedSizeBytes: blob.size,
          expectedMimeType: blob.type
        });
        current(isCurrent, ownerId);
        if (!ready || ready.status !== "ready" || ready.assetId !== uploaded.assetId ||
            ready.characterId !== cloud.id || ready.localReferenceId !== localReferenceId ||
            ready.sha256 !== digest || ready.sizeBytes !== blob.size || ready.mimeType !== blob.type)
          fail("Cloud media asset did not reach the exact verified ready state.");

        const operationId = globalThis.crypto?.randomUUID?.();
        if (typeof operationId !== "string" || !UUID.test(operationId)) fail("Secure attachment operation ID is unavailable.");
        const attached = await mediaTransfer.attachAsset({
          characterId: cloud.id,
          expectedCharacterVersion: cloud.version,
          slotId,
          assetLocalReferenceId: localReferenceId,
          operationId,
          expectedSha256: digest,
          expectedSizeBytes: blob.size,
          expectedMimeType: blob.type,
          displayName: fileName.slice(0, 120)
        });
        current(isCurrent, ownerId);
        if (!attached || attached.characterId !== cloud.id || attached.characterVersion !== cloud.version + 1 ||
            attached.slotId !== slotId || attached.assetLocalReferenceId !== localReferenceId ||
            attached.attachmentStatus !== "attached" || attached.operationId !== operationId ||
            typeof attached.assetId !== "string" || !UUID.test(attached.assetId) ||
            typeof attached.receiptId !== "string" || !UUID.test(attached.receiptId))
          fail("Atomic cloud attachment acknowledgement does not match the exact reference operation.");
        cloud.version = attached.characterVersion;
        cloud.reference_data = cloud.reference_data && typeof cloud.reference_data === "object" ? cloud.reference_data : {};
        existingManifest = [...existingManifest, {
          slot_id: slotId, asset_local_reference_id: localReferenceId,
          name: fileName.slice(0, 120), type: blob.type
        }];
        cloud.reference_data.referenceImages = existingManifest;
        attachedBySlot.set(slotId, localReferenceId);
        attachedAssets.add(localReferenceId);
        results.push(Object.freeze({
          localCharacterId: local.id,
          cloudCharacterId: cloud.id,
          localBlobId,
          slotId,
          localReferenceId,
          cloudAssetId: uploaded.assetId,
          sha256: digest,
          sizeBytes: blob.size,
          mimeType: blob.type,
          status: "attached",
          characterVersion: attached.characterVersion,
          receiptId: attached.receiptId
        }));
      }
    }
    current(isCurrent, ownerId);
    return Object.freeze({
      ownerId,
      uploadedAndVerified: results.length,
      attached: results.length,
      skippedAlreadyAttached,
      skippedWithoutLocalReferences,
      results: Object.freeze(results)
    });
  }

  globalThis.PWACharacterMediaBackupCoordinator = Object.freeze({ backupCharacterMedia });
})();
