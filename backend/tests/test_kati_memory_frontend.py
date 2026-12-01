import unittest
from pathlib import Path


APP_JS = Path(__file__).resolve().parents[2] / "app.js"
SOURCE = APP_JS.read_text(encoding="utf-8")


class KatiMemoryFrontendIsolationTests(unittest.TestCase):
    def test_account_switch_releases_controls_locked_by_previous_account(self):
        reset_start = SOURCE.index("assistantUserId = nextUserId;")
        reset_end = SOURCE.index("authSession = session;", reset_start)
        reset = SOURCE[reset_start:reset_end]

        self.assertIn('memoryToggle.disabled = !nextUserId', reset)
        self.assertIn('memorySave.disabled = false', reset)
        self.assertIn('memoryConfirm.disabled = false', reset)
        self.assertIn('memoryClear.disabled = false', reset)

    def test_saved_memory_queries_are_scoped_to_captured_owner(self):
        start = SOURCE.index("const loadKatiMemoryNotes = async")
        end = SOURCE.index("const loadKatiMemorySettings", start)
        loader = SOURCE[start:end]

        self.assertIn('.eq("user_id",userId)', loader)
        self.assertIn('authSession?.user?.id!==userId', loader)
        self.assertIn('authContextVersion!==version', loader)
        self.assertIn('katiMemoryVersion!==memoryVersion', loader)

    def test_memory_is_attached_only_after_request_context_checks(self):
        start = SOURCE.index('$("#assistantForm").addEventListener("submit"')
        end = SOURCE.index('setTimeout(() => renderAssistantHistory()', start)
        submit = SOURCE[start:end]

        self.assertIn('const requestUserId = authSession.user.id', submit)
        self.assertIn('const requestVersion = authContextVersion', submit)
        self.assertIn('const requestMemoryVersion = katiMemoryVersion', submit)
        self.assertIn('if (!contextIsCurrent()) return;', submit)
        self.assertIn('getKatiMemoryForRequest(requestUserId, requestVersion, requestMemoryVersion)', submit)
        self.assertIn('if (requestMemoryEnabled) chatPayload.memory = memory;', submit)
        self.assertNotIn('if (katiMemoryEnabled) chatPayload.memory = memory;', submit)

    def test_memory_preference_is_per_account(self):
        self.assertIn('"pwa-kati-memory-enabled:" + (authSession?.user?.id || "signed-out")', SOURCE)


if __name__ == "__main__":
    unittest.main()
