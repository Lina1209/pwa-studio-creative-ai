"""Static contract tests for safe video-job recovery messaging in the UI."""
from pathlib import Path
import unittest


APP_JS = Path(__file__).resolve().parents[2] / "app.js"


class VideoRecoveryUiContractTests(unittest.TestCase):
    def test_uncertain_video_job_displays_no_retry_warning(self):
        source = APP_JS.read_text(encoding="utf-8")
        self.assertIn('job.error_code === "video_submission_unknown"', source)
        self.assertIn('job.error_code === "video_storage_retryable"', source)
        self.assertIn("Не запускайте эту генерацию повторно", source)
        self.assertIn('warning.setAttribute("role", "status")', source)

    def test_uncertain_video_job_uses_explicit_status_check_action(self):
        source = APP_JS.read_text(encoding="utf-8")
        self.assertIn('videoNeedsReconciliation ? "Проверить состояние (не перезапускать)"', source)
        self.assertIn('apiRequest("/api/generation/video/" + encodeURIComponent(job.id))', source)


if __name__ == "__main__":
    unittest.main()
