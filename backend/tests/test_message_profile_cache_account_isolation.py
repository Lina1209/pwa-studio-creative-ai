from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class MessageProfileCacheAccountIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / "app.js").read_text(encoding="utf-8")
        cls.refresh = cls.js.split("const refreshAuthUI = session => {", 1)[1].split(
            "const user =", 1
        )[0]
        cls.profile = cls.js.split("const messageProfileCacheKey =", 1)[1].split(
            "const messagePartnerId =", 1
        )[0]
        cls.render = cls.js.split("const renderConversations = threads => {", 1)[1].split(
            "const loadConversations =", 1
        )[0]

    def test_profile_cache_is_created_before_auth_callback_and_cleared_on_identity_change(self):
        self.assertLess(self.js.index("const messageProfileCache = new Map();"), self.js.index("const refreshAuthUI = session => {"))
        self.assertIn("messageProfileCache.clear();", self.refresh)
        self.assertIn("messageProfilePending.clear();", self.refresh)

    def test_cache_is_scoped_to_viewer_and_profile(self):
        self.assertIn('String(authSession?.user?.id || "") + ":" + String(userId || "")', self.profile)
        self.assertIn("const viewerId = authSession?.user?.id;", self.profile)
        self.assertIn("const cacheKey = viewerId + \":\" + userId;", self.profile)

    def test_stale_profile_response_cannot_populate_cache_for_new_viewer(self):
        self.assertIn("const requestVersion = authContextVersion;", self.profile)
        self.assertIn("const requestIsCurrent = () => authSession?.user?.id === viewerId && authContextVersion === requestVersion;", self.profile)
        self.assertIn("if (requestIsCurrent()) messageProfileCache.set(cacheKey, profile || {});", self.profile)
        self.assertIn("if (requestIsCurrent()) messageProfileCache.set(cacheKey, {});", self.profile)

    def test_old_pending_request_cannot_delete_new_pending_entry(self):
        self.assertIn("if (messageProfilePending.get(cacheKey) === pending) messageProfilePending.delete(cacheKey);", self.profile)

    def test_conversation_name_callback_is_fenced_after_profile_load(self):
        self.assertIn("const renderIsCurrent = () => authSession?.user?.id === renderUserId && authContextVersion === renderVersion;", self.render)
        self.assertIn("loadMessageProfile(partnerId).then(()=>{if(!renderIsCurrent())return;", self.render)


if __name__ == "__main__":
    unittest.main()
