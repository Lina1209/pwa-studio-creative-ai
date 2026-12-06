from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class MiniCinemaCharacterHandoffContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / "app.js").read_text(encoding="utf-8")
        cls.scene = cls.js.split("const renderSceneProductionCards=()=>{", 1)[1].split(
            "const renderSceneProductionCards", 1
        )[0] if "const renderSceneProductionCards=()=>{" in cls.js else cls.js

    def test_mini_cinema_uses_private_asset_id_not_legacy_image_url(self):
        image_handoff = self.js.split('const sendToImage=document.createElement("button")', 1)[1].split(
            'const sendToVideo=document.createElement("button")', 1
        )[0]
        video_handoff = self.js.split('const sendToVideo=document.createElement("button")', 1)[1].split(
            "handoffRow.append", 1
        )[0]
        self.assertIn(".find(item=>item.reference.asset_id)", image_handoff)
        self.assertIn(".find(item=>item.reference.asset_id)", video_handoff)
        self.assertNotIn("item.reference.image_url", image_handoff + video_handoff)

    def test_image_handoff_preserves_character_context(self):
        self.assertIn(
            "window.useSavedImageAsReference(firstReference.reference,firstReference.character)",
            self.js,
        )

    def test_video_handoff_preserves_character_context(self):
        self.assertIn(
            "window.useCharacterReferenceInVideo(firstReference.reference,firstReference.character)",
            self.js,
        )


if __name__ == "__main__":
    unittest.main()
