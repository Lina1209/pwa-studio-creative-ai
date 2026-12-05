import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app.core.config import Settings

OWNER = "00000000-0000-0000-0000-000000000001"
JOB = "00000000-0000-0000-0000-000000000002"

class Response:
    status_code = 200
    content = b"ok"
    def __init__(self, payload=None):
        self.payload = payload or {"signedURL": "/object/sign/studio-media/test?token=x"}
    def raise_for_status(self): pass
    def json(self): return self.payload

class StorageClient:
    instances = []
    def __init__(self, *args, **kwargs):
        self.posts, self.deletes = [], []
        type(self).instances.append(self)
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        return Response() if "/sign/" in url else Response({"Key": "uploaded"})
    def delete(self, url, **kwargs):
        self.deletes.append((url, kwargs))
        return Response()

from app.services.music_provider import GeneratedMusic
from app.services.music_service import estimate_music, generate_and_store_music

MP3 = b"ID3" + b"test-mp3-payload"

class MusicStorageRoundtripTests(unittest.TestCase):
    def setUp(self):
        StorageClient.instances.clear()
        self.settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-role", gemini_api_tier="paid")
        self.prompt = "A cinematic instrumental theme with warm piano and strings."
        self.quote = estimate_music(self.settings, self.prompt, "lyria-3.5")["quote_id"]

    def rest_stub(self, asset_result=None):
        calls = []
        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "POST" and path == "media_assets":
                return [{"id":"asset"}] if asset_result is None else asset_result
            return True
        return calls, rest

    @patch("app.services.music_service.httpx.Client", StorageClient)
    @patch("app.services.music_service.create_job_with_quota", return_value={"id": JOB})
    @patch("app.services.music_service.generate_lyria_music", return_value=GeneratedMusic(MP3,"audio/mpeg","lyria-3.5"))
    @patch("app.services.music_service._rest")
    def test_success_upload_asset_signed_url_and_job(self, rest_mock, provider, quota):
        calls, rest = self.rest_stub()
        rest_mock.side_effect = rest
        result = generate_and_store_music(self.settings, OWNER, prompt=self.prompt, model="lyria-3.5", quote_id=self.quote)
        uploads = [(u,k) for c in StorageClient.instances for u,k in c.posts if "/sign/" not in u]
        self.assertEqual(len(uploads),1)
        url, kw = uploads[0]
        self.assertIn(f"/{OWNER}/music/",url); self.assertTrue(url.endswith(".mp3"))
        self.assertEqual(kw["headers"]["Content-Type"],"audio/mpeg")
        asset = next(k["json_body"] for m,p,k in calls if m=="POST" and p=="media_assets")
        self.assertEqual((asset["owner_id"],asset["generation_job_id"],asset["bucket_id"],asset["mime_type"],asset["file_size_bytes"]),
            (OWNER,JOB,"studio-media","audio/mpeg",len(MP3)))
        self.assertIn("/object/sign/studio-media/",result["audio_url"])
        self.assertIn("token=",result["audio_url"])
        self.assertEqual(result["actual_cost_usd"], 0.08)
        self.assertTrue(any(k["json_body"].get("actual_cost_usd") == 0.08 for m,p,k in calls if m=="PATCH"))
        self.assertTrue(any(k["json_body"].get("status")=="succeeded" for m,p,k in calls if m=="PATCH"))

    @patch("app.services.music_service.httpx.Client", StorageClient)
    @patch("app.services.music_service.create_job_with_quota", return_value={"id": JOB})
    @patch("app.services.music_service.generate_lyria_music", return_value=GeneratedMusic(MP3,"audio/mpeg","lyria-3.5"))
    @patch("app.services.music_service._rest")
    def test_temporary_actual_cost_write_failure_does_not_discard_generated_music(self, rest_mock, provider, quota):
        calls, rest = self.rest_stub()
        failed_once = {"value": False}
        def flaky_rest(_settings, method, path, **kwargs):
            body = kwargs.get("json_body", {})
            if method == "PATCH" and "actual_cost_usd" in body and not failed_once["value"]:
                failed_once["value"] = True
                raise RuntimeError("temporary accounting write failure")
            return rest(_settings, method, path, **kwargs)
        rest_mock.side_effect = flaky_rest
        result = generate_and_store_music(self.settings, OWNER, prompt=self.prompt,
                                          model="lyria-3.5", quote_id=self.quote)
        self.assertTrue(failed_once["value"])
        self.assertEqual(result["actual_cost_usd"], 0.08)
        terminal = [k["json_body"] for m,p,k in calls
                    if m == "PATCH" and k["json_body"].get("status") == "succeeded"]
        self.assertTrue(terminal)
        self.assertEqual(terminal[-1]["actual_cost_usd"], 0.08)

    @patch("app.services.music_service.httpx.Client", StorageClient)
    @patch("app.services.music_service.create_job_with_quota", return_value={"id": JOB})
    @patch("app.services.music_service.generate_lyria_music", return_value=GeneratedMusic(MP3,"audio/mpeg","lyria-3.5"))
    @patch("app.services.music_service._rest")
    def test_cleanup_after_asset_registration_failure(self, rest_mock, provider, quota):
        calls, rest = self.rest_stub([])
        rest_mock.side_effect = rest
        with self.assertRaises(HTTPException):
            generate_and_store_music(self.settings, OWNER, prompt=self.prompt, model="lyria-3.5", quote_id=self.quote)
        deletes=[x for c in StorageClient.instances for x in c.deletes]
        self.assertEqual(len(deletes),1); self.assertIn(f"/{OWNER}/music/",deletes[0][0])
        self.assertTrue(any(k["json_body"].get("status")=="failed" for m,p,k in calls if m=="PATCH"))
        self.assertTrue(any(k["json_body"].get("actual_cost_usd") == 0.08 for m,p,k in calls if m=="PATCH"))

    @patch("app.services.music_service.httpx.Client", StorageClient)
    @patch("app.services.music_service.create_job_with_quota", return_value={"id": JOB})
    @patch("app.services.music_service.generate_lyria_music")
    @patch("app.services.music_service._rest")
    def test_processing_update_failure_marks_job_failed_without_upload(self, rest_mock, provider, quota):
        calls = []
        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "PATCH" and kwargs.get("json_body", {}).get("status") == "processing":
                raise HTTPException(status_code=502, detail="temporary database failure")
            return True
        rest_mock.side_effect = rest
        with self.assertRaises(HTTPException):
            generate_and_store_music(self.settings, OWNER, prompt=self.prompt, model="lyria-3.5", quote_id=self.quote)
        self.assertFalse(provider.called)
        self.assertFalse(any("/object/studio-media/" in u for c in StorageClient.instances for u,k in c.posts))
        self.assertTrue(any(k["json_body"].get("status") == "failed" for m,p,k in calls if m == "PATCH"))

    @patch("app.services.music_service.httpx.Client", StorageClient)
    @patch("app.services.music_service.create_job_with_quota", return_value={"id": JOB})
    @patch("app.services.music_service.generate_lyria_music", return_value=GeneratedMusic(b"bad","audio/mpeg","lyria-3.5"))
    @patch("app.services.music_service._rest")
    def test_rejects_bad_mp3_before_upload(self, rest_mock, provider, quota):
        calls, rest = self.rest_stub(); rest_mock.side_effect=rest
        with self.assertRaises(HTTPException):
            generate_and_store_music(self.settings, OWNER, prompt=self.prompt, model="lyria-3.5", quote_id=self.quote)
        self.assertFalse(any("/object/studio-media/" in u for c in StorageClient.instances for u,k in c.posts))
        self.assertFalse(any(m=="POST" and p=="media_assets" for m,p,k in calls))
        self.assertTrue(any(k["json_body"].get("actual_cost_usd") == 0.08
                            for m,p,k in calls if m == "PATCH"))


    @patch("app.services.music_service.httpx.Client", StorageClient)
    @patch("app.services.music_service.create_job_with_quota", return_value={"id": JOB, "settings": {"model": "lyria-3.5"}})
    @patch("app.services.music_service.generate_lyria_music", return_value=GeneratedMusic(MP3,"audio/mpeg","lyria-3.5"))
    @patch("app.services.music_service._rest")
    def test_storage_delete_http_error_persists_cleanup_marker(self, rest_mock, provider, quota):
        calls, rest = self.rest_stub([])
        rest_mock.side_effect = rest
        original_delete = StorageClient.delete
        def failed_delete(self, url, **kwargs):
            self.deletes.append((url, kwargs))
            class FailedResponse(Response):
                status_code = 500
                def raise_for_status(self):
                    import httpx
                    request = httpx.Request("DELETE", url)
                    response = httpx.Response(500, request=request)
                    raise httpx.HTTPStatusError("storage delete failed", request=request, response=response)
            return FailedResponse()
        with patch.object(StorageClient, "delete", failed_delete):
            with self.assertRaises(HTTPException):
                generate_and_store_music(self.settings, OWNER, prompt=self.prompt, model="lyria-3.5", quote_id=self.quote)
        failed_updates = [k["json_body"] for m,p,k in calls if m=="PATCH" and k["json_body"].get("status")=="failed"]
        self.assertTrue(failed_updates)
        marker = failed_updates[-1]
        self.assertEqual(marker["error_code"], "music_cleanup_pending")
        self.assertTrue(marker["settings"]["storage_cleanup"]["object_cleanup_pending"])
        self.assertTrue(marker["settings"]["storage_cleanup"]["object_path"].startswith(f"{OWNER}/music/"))


    @patch("app.services.music_service.httpx.Client", StorageClient)
    @patch("app.services.music_service.create_job_with_quota", return_value={"id": JOB, "settings": {"model": "lyria-3.5"}})
    @patch("app.services.music_service.generate_lyria_music", return_value=GeneratedMusic(MP3,"audio/mpeg","lyria-3.5"))
    @patch("app.services.music_service._rest")
    def test_metadata_delete_failure_persists_asset_cleanup_marker(self, rest_mock, provider, quota):
        calls = []
        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "POST" and path == "media_assets":
                return [{"id": kwargs["json_body"]["id"]}]
            if method == "PATCH" and kwargs.get("json_body", {}).get("status") == "succeeded":
                raise HTTPException(status_code=502, detail="job update failed")
            if method == "DELETE" and path == "media_assets":
                raise HTTPException(status_code=502, detail="metadata delete failed")
            return True
        rest_mock.side_effect = rest
        with self.assertRaises(HTTPException):
            generate_and_store_music(self.settings, OWNER, prompt=self.prompt, model="lyria-3.5", quote_id=self.quote)
        failed = [k["json_body"] for m,p,k in calls if m == "PATCH" and k["json_body"].get("status") == "failed"]
        self.assertTrue(failed)
        marker = failed[-1]["settings"]["storage_cleanup"]
        self.assertTrue(marker["metadata_cleanup_pending"])
        self.assertFalse(marker["object_cleanup_pending"])
        asset_id = next(k["json_body"]["id"] for m, p, k in calls if m == "POST" and p == "media_assets")
        self.assertEqual(marker["media_asset_id"], asset_id)

if __name__ == "__main__": unittest.main()
