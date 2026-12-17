from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class AssistantHistoryAccountSwitchContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / "app.js").read_text(encoding="utf-8")
        cls.refresh = cls.js.split("const refreshAuthUI = session => {", 1)[1].split(
            "const user =", 1
        )[0]
        cls.history = cls.js.split("const renderAssistantHistory = async () => {", 1)[1].split(
            "const startAssistantConversation = async () => {", 1
        )[0]
        cls.start = cls.js.split("const startAssistantConversation = async () => {", 1)[1].split(
            '$("#assistantNewChat")', 1
        )[0]

    def test_account_change_releases_only_old_history_busy_gate(self):
        self.assertIn("authContextVersion += 1;", self.refresh)
        self.assertIn("assistantHistoryBusyVersion = null;", self.refresh)
        self.assertIn("let assistantHistoryBusyVersion = null;", self.js)

    def test_history_request_is_scoped_to_captured_user_and_auth_generation(self):
        self.assertIn("const initialUserId = authSession.user.id;", self.history)
        self.assertIn("const initialAuthVersion = authContextVersion;", self.history)
        self.assertIn("const requestUserId = initialUserId;", self.history)
        self.assertIn("const requestVersion = initialAuthVersion;", self.history)
        self.assertIn("const requestSpaceVersion = assistantSpaceVersion;", self.history)
        self.assertIn("authContextVersion === requestVersion && assistantSpaceVersion === requestSpaceVersion", self.history)
        self.assertIn('.eq("user_id", requestUserId)', self.history)

    def test_stale_history_response_and_errors_cannot_update_current_ui(self):
        self.assertIn("if (!requestIsCurrent()) return;", self.history)
        self.assertIn("if (requestIsCurrent()) setAssistantStatus(", self.history)
        self.assertIn("const requestKey = String(requestVersion) + \":\" + String(requestSpaceVersion);", self.history)
        self.assertIn("if (assistantHistoryBusyVersion === requestKey) assistantHistoryBusyVersion = null;", self.history)

    def test_rename_is_pinned_to_originating_user_and_checks_session_after_await(self):
        self.assertIn('.update({ title: cleanTitle }).eq("id", conversation.id).eq("user_id", requestUserId)', self.history)
        self.assertIn("if (!requestIsCurrent()) return;\n          if (updateError)", self.history)

    def test_new_conversation_does_not_switch_active_chat_after_account_change(self):
        self.assertIn("const requestUserId = authSession.user.id;", self.start)
        self.assertIn("user_id: requestUserId", self.start)
        self.assertIn("const requestSpaceVersion = assistantSpaceVersion;", self.start)
        self.assertIn("assistantSpaceVersion !== requestSpaceVersion", self.start)


if __name__ == "__main__":
    unittest.main()
