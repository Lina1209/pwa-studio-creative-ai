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

from app.services.speech_provider import SpeechAudio
from app.services.speech_service import estimate_speech, generate_and_store_speech

WAV = b"RIFF" + b"0"*4 + b"WAVE" + b"0"*36

class SpeechStorageRoundtripTests(unittest.TestCase):
    def setUp(self):
        StorageClient.instances.clear()
        self.settings=Settings(gemini_api_key="test",supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-role",gemini_api_tier="paid",gemini_tts_model="gemini-3.8-flash-tts")
        self.text="Привет, я Кати. Рада помочь тебе сегодня."
        self.voice,self.style,self.language="Kore","friendly","ru-RU"
        self.quote=estimate_speech(self.settings,self.text,self.voice,self.style,self.language)["quote_id"]

    def rest_stub(self, asset_result=None):
        calls=[]
        def rest(_settings,method,path,**kwargs):
            calls.append((method,path,kwargs))
            if method=="POST" and path=="media_assets": return [{"id":"asset"}] if asset_result is None else asset_result
            return True
        return calls,rest

    def generate(self):
        return generate_and_store_speech(self.settings,OWNER,text=self.text,voice=self.voice,style=self.style,
            language_code=self.language,quote_id=self.quote)

    @patch("app.services.speech_service.httpx.Client",StorageClient)
    @patch("app.services.speech_service.create_job_with_quota",return_value={"id":JOB})
    @patch("app.services.speech_service.generate_gemini_speech",return_value=SpeechAudio(WAV,"audio/wav","gemini-3.8-flash-tts"))
    @patch("app.services.speech_service._rest")
    def test_success_upload_asset_signed_url_and_job(self,rest_mock,provider,quota):
        calls,rest=self.rest_stub(); rest_mock.side_effect=rest
        result=self.generate()
        uploads=[(u,k) for c in StorageClient.instances for u,k in c.posts if "/sign/" not in u]
        self.assertEqual(len(uploads),1)
        url,kw=uploads[0]
        self.assertIn(f"/{OWNER}/speech/",url); self.assertTrue(url.endswith(".wav"))
        self.assertEqual(kw["headers"]["Content-Type"],"audio/wav")
        asset=next(k["json_body"] for m,p,k in calls if m=="POST" and p=="media_assets")
        self.assertEqual((asset["owner_id"],asset["generation_job_id"],asset["bucket_id"],asset["mime_type"],asset["file_size_bytes"]),
            (OWNER,JOB,"studio-media","audio/wav",len(WAV)))
        self.assertIn("/object/sign/studio-media/",result["audio_url"])
        self.assertIn("token=",result["audio_url"])
        self.assertTrue(any(k["json_body"].get("status")=="succeeded" for m,p,k in calls if m=="PATCH"))

    @patch("app.services.speech_service.httpx.Client",StorageClient)
    @patch("app.services.speech_service.create_job_with_quota",return_value={"id":JOB})
    @patch("app.services.speech_service.generate_gemini_speech")
    @patch("app.services.speech_service._rest")
    def test_temporary_actual_cost_write_failure_does_not_discard_generated_audio(self,rest_mock,provider,quota):
        usage = {
            "total_input_tokens": 10,
            "total_output_tokens": 250,
            "total_thought_tokens": 0,
            "output_tokens_by_modality": [{"modality": "audio", "tokens": 250}],
        }
        provider.return_value = SpeechAudio(WAV,"audio/wav","gemini-3.8-flash-tts",usage)
        calls,rest=self.rest_stub()
        failed_once={"value":False}
        def flaky_rest(_settings,method,path,**kwargs):
            body=kwargs.get("json_body",{})
            if method=="PATCH" and "actual_cost_usd" in body and not failed_once["value"]:
                failed_once["value"]=True
                raise RuntimeError("temporary accounting write failure")
            return rest(_settings,method,path,**kwargs)
        rest_mock.side_effect=flaky_rest
        result=self.generate()
        self.assertTrue(failed_once["value"])
        self.assertEqual(result["actual_cost_usd"],0.002255)
        terminal=[k["json_body"] for m,p,k in calls if m=="PATCH" and k["json_body"].get("status")=="succeeded"]
        self.assertTrue(terminal)
        self.assertEqual(terminal[-1]["actual_cost_usd"],0.002255)

    @patch("app.services.speech_service.httpx.Client",StorageClient)
    @patch("app.services.speech_service.create_job_with_quota",return_value={"id":JOB})
    @patch("app.services.speech_service.generate_gemini_speech",return_value=SpeechAudio(WAV,"audio/wav","gemini-3.8-flash-tts"))
    @patch("app.services.speech_service._rest")
    def test_cleanup_after_asset_registration_failure(self,rest_mock,provider,quota):
        calls,rest=self.rest_stub([]); rest_mock.side_effect=rest
        with self.assertRaises(HTTPException): self.generate()
        deletes=[x for c in StorageClient.instances for x in c.deletes]
        self.assertEqual(len(deletes),1); self.assertIn(f"/{OWNER}/speech/",deletes[0][0])
        self.assertTrue(any(k["json_body"].get("status")=="failed" for m,p,k in calls if m=="PATCH"))

    @patch("app.services.speech_service.httpx.Client",StorageClient)
    @patch("app.services.speech_service.create_job_with_quota",return_value={"id":JOB})
    @patch("app.services.speech_service.generate_gemini_speech")
    @patch("app.services.speech_service._rest")
    def test_processing_update_failure_marks_job_failed_without_upload(self,rest_mock,provider,quota):
        calls=[]
        def rest(_settings,method,path,**kwargs):
            calls.append((method,path,kwargs))
            if method=="PATCH" and kwargs.get("json_body",{}).get("status")=="processing":
                raise HTTPException(status_code=502,detail="temporary database failure")
            return True
        rest_mock.side_effect=rest
        with self.assertRaises(HTTPException): self.generate()
        self.assertFalse(provider.called)
        self.assertFalse(any("/object/studio-media/" in u for c in StorageClient.instances for u,k in c.posts))
        self.assertTrue(any(k["json_body"].get("status")=="failed" for m,p,k in calls if m=="PATCH"))

    @patch("app.services.speech_service.httpx.Client",StorageClient)
    @patch("app.services.speech_service.create_job_with_quota",return_value={"id":JOB})
    @patch("app.services.speech_service.generate_gemini_speech",return_value=SpeechAudio(b"bad","audio/wav","gemini-3.8-flash-tts"))
    @patch("app.services.speech_service._rest")
    def test_rejects_bad_wav_before_upload(self,rest_mock,provider,quota):
        calls,rest=self.rest_stub(); rest_mock.side_effect=rest
        with self.assertRaises(HTTPException): self.generate()
        self.assertFalse(any("/object/studio-media/" in u for c in StorageClient.instances for u,k in c.posts))
        self.assertFalse(any(m=="POST" and p=="media_assets" for m,p,k in calls))


    @patch("app.services.speech_service.httpx.Client",StorageClient)
    @patch("app.services.speech_service.create_job_with_quota",return_value={"id":JOB,"settings":{"voice":"Kore"}})
    @patch("app.services.speech_service.generate_gemini_speech",return_value=SpeechAudio(WAV,"audio/wav","gemini-3.8-flash-tts"))
    @patch("app.services.speech_service._rest")
    def test_storage_delete_http_error_persists_cleanup_marker(self,rest_mock,provider,quota):
        calls,rest=self.rest_stub([]); rest_mock.side_effect=rest
        def failed_delete(self,url,**kwargs):
            self.deletes.append((url,kwargs))
            class FailedResponse(Response):
                status_code=500
                def raise_for_status(self):
                    import httpx
                    request=httpx.Request("DELETE",url)
                    response=httpx.Response(500,request=request)
                    raise httpx.HTTPStatusError("storage delete failed",request=request,response=response)
            return FailedResponse()
        with patch.object(StorageClient,"delete",failed_delete):
            with self.assertRaises(HTTPException): self.generate()
        failed_updates=[k["json_body"] for m,p,k in calls if m=="PATCH" and k["json_body"].get("status")=="failed"]
        self.assertTrue(failed_updates)
        marker=failed_updates[-1]
        self.assertEqual(marker["error_code"],"speech_cleanup_pending")
        self.assertTrue(marker["settings"]["storage_cleanup"]["object_cleanup_pending"])
        self.assertTrue(marker["settings"]["storage_cleanup"]["object_path"].startswith(f"{OWNER}/speech/"))


    @patch("app.services.speech_service.httpx.Client",StorageClient)
    @patch("app.services.speech_service.create_job_with_quota",return_value={"id":JOB,"settings":{"voice":"Kore"}})
    @patch("app.services.speech_service.generate_gemini_speech",return_value=SpeechAudio(WAV,"audio/wav","gemini-3.8-flash-tts"))
    @patch("app.services.speech_service._rest")
    def test_metadata_delete_failure_persists_asset_cleanup_marker(self,rest_mock,provider,quota):
        calls=[]
        def rest(_settings,method,path,**kwargs):
            calls.append((method,path,kwargs))
            if method=="POST" and path=="media_assets": return [{"id":kwargs["json_body"]["id"]}]
            if method=="PATCH" and kwargs.get("json_body",{}).get("status")=="succeeded":
                raise HTTPException(status_code=502,detail="job update failed")
            if method=="DELETE" and path=="media_assets":
                raise HTTPException(status_code=502,detail="metadata delete failed")
            return True
        rest_mock.side_effect=rest
        with self.assertRaises(HTTPException): self.generate()
        failed=[k["json_body"] for m,p,k in calls if m=="PATCH" and k["json_body"].get("status")=="failed"]
        self.assertTrue(failed)
        marker=failed[-1]["settings"]["storage_cleanup"]
        self.assertTrue(marker["metadata_cleanup_pending"])
        self.assertFalse(marker["object_cleanup_pending"])
        asset_id=next(k["json_body"]["id"] for m,p,k in calls if m=="POST" and p=="media_assets")
        self.assertEqual(marker["media_asset_id"],asset_id)

if __name__ == "__main__": unittest.main()
