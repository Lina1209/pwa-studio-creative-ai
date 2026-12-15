from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class BlockedUsersAccountSwitchIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / "app.js").read_text(encoding="utf-8")
        cls.refresh = cls.js.split("const refreshAuthUI = session => {", 1)[1].split(
            "const user =", 1
        )[0]
        cls.blocked = cls.js.split("const loadBlockedUsers = async () => {", 1)[1].split(
            '$("#messagesRefresh")', 1
        )[0]

    def test_blocked_list_is_cleared_when_identity_changes(self):
        self.assertIn('const blockedUsersList = $("#blockedUsersList"); if (blockedUsersList) blockedUsersList.replaceChildren();', self.refresh)

    def test_unblock_actions_capture_and_check_the_original_viewer(self):
        self.assertIn("const version=authContextVersion,userId=authSession.user.id;", self.blocked)
        self.assertIn("const isBlockedUsersRequestCurrent=()=>version===authContextVersion&&authSession?.user?.id===userId;", self.blocked)
        self.assertIn("if(!isBlockedUsersRequestCurrent())return false;", self.blocked)

    def test_single_unblock_does_not_update_new_account_ui(self):
        self.assertIn("if(!isBlockedUsersRequestCurrent())return;", self.blocked)
        self.assertIn('catch(error){if(isBlockedUsersRequestCurrent())messagesFeedback("Не удалось разблокировать пользователя: "+error.message);}', self.blocked)

    def test_bulk_unblock_stops_after_account_switch(self):
        self.assertIn("for(const row of targets){\n          if(!isBlockedUsersRequestCurrent())return;", self.blocked)
        self.assertIn("if(!isBlockedUsersRequestCurrent())return;\n        if(!list.querySelector", self.blocked)

    def test_profile_callback_is_bound_to_original_viewer_and_connected_row(self):
        self.assertIn("if(isBlockedUsersRequestCurrent()&&item.isConnected)label.textContent=messageDisplayName(row.blocked_id);", self.blocked)


if __name__ == "__main__":
    unittest.main()
