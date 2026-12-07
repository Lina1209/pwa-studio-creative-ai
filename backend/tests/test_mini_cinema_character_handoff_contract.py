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

    def test_reopening_saved_movie_restores_its_workflow_from_saved_project_data(self):
        projects = self.js.split("const renderMovieProjects = () => {", 1)[1].split(
            '$("#movieStart").addEventListener', 1
        )[0]
        self.assertIn('const stageButton=makeAction', projects)
        self.assertIn("openMovieStage(project.id,next<0?0:next)", projects)
        self.assertIn("openMovieOverview(project.id)", projects)
        self.assertIn('toggle.addEventListener("click"', projects)
        self.assertIn("activeMovieId=project.id;updateMovieStageCards()", projects)

    def test_private_preview_fetch_is_authenticated_and_uses_asset_id(self):
        preview = self.js.split("const fetchPrivateMediaPreview = async assetId => {", 1)[1].split(
            "\\n\\n  // Shared bridge for Audio", 1
        )[0]
        self.assertIn('"/api/media/assets/" + encodeURIComponent(assetId) + "/content"', preview)
        self.assertIn('"Authorization": "Bearer " + token', preview)
        self.assertIn('cache: "no-store"', preview)
        self.assertIn("authSession?.user?.id !== userId", preview)

    def test_image_and_video_character_reference_loaders_use_private_asset_id(self):
        image_loader = self.js.split("window.useSavedImageAsReference = async", 1)[1].split(
            "const imageRequestPayload", 1
        )[0]
        video_loader = self.js.split("window.useCharacterReferenceInVideo = async", 1)[1].split(
            "const videoRequestPayload", 1
        )[0]
        self.assertIn("fetchPrivateMediaPreview(asset.asset_id)", image_loader)
        self.assertIn("fetchPrivateMediaPreview(reference.asset_id)", video_loader)
        self.assertNotIn("image_url", image_loader + video_loader)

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
