from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class AgentPlanRequest(BaseModel):
    task_type: Literal["feature_design", "security_review", "release_readiness", "technical_planning"]


class AgentAcceptanceCriterion(BaseModel):
    criterion_id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    description: str = Field(min_length=3, max_length=300)


class AgentTestEvidence(BaseModel):
    criterion_id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    status: Literal["passed", "failed", "not_run"]
    evidence_type: Literal["automated_test", "manual_test", "user_flow"]
    reference: str = Field(min_length=1, max_length=500)
    note: str | None = Field(default=None, max_length=500)


class AgentReviewRequest(BaseModel):
    artifact: str = Field(min_length=1, max_length=8000)
    acceptance_criteria: list[AgentAcceptanceCriterion] = Field(default_factory=list, max_length=10)
    test_evidence: list[AgentTestEvidence] = Field(default_factory=list, max_length=30)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class PixelWorkspaceContext(BaseModel):
    workspace_id: Literal[
        "home", "create", "movie", "editor", "prompts", "library",
        "showcase", "characters", "account", "voice", "scenes",
        "assistant", "guide", "rules", "settings", "about", "guestspace",
    ]
    action: Literal["explain", "create", "edit", "check", "organize"] = "explain"
    user_goal: str | None = Field(default=None, max_length=1000)


class PixelPreviewRequest(PixelWorkspaceContext):
    """Validated request for a non-executing Pixel task preview."""


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    workspace_context: PixelWorkspaceContext | None = None
    assistant_id: Literal["kati", "pixel"] | None = None


class ChatResponse(BaseModel):
    reply: str
    provider: str
    model: str
    specialist_plan: dict | None = None


class PromptRequest(BaseModel):
    idea: str = Field(min_length=1, max_length=8000)
    purpose: str = Field(default="video", max_length=80)
    language: str = Field(default="English", max_length=40)
    style: str | None = Field(default=None, max_length=300)


class PromptResponse(BaseModel):
    prompt: str
    provider: str
    model: str


class ShowFactoryBible(BaseModel):
    logline: str = Field(default="", max_length=1500)
    world: str = Field(default="", max_length=5000)
    rules: str = Field(default="", max_length=5000)
    visual_style: str = Field(default="", max_length=2000)
    story_arcs: str = Field(default="", max_length=3000)


class ShowFactoryWritersRoomRequest(BaseModel):
    brief: str = Field(min_length=10, max_length=8000)
    bible: ShowFactoryBible = Field(default_factory=ShowFactoryBible)
    characters: list[dict] = Field(default_factory=list, max_length=20)
    scenes: list[dict] = Field(default_factory=list, max_length=40)
    format: Literal["film", "series", "short"] = "film"
    episode_count: int = Field(default=1, ge=1, le=12)
    target_minutes: int = Field(default=5, ge=1, le=180)
    language: str = Field(default="Russian", min_length=2, max_length=40)


class ReportCreateRequest(BaseModel):
    category: str = Field(pattern=r"^(harassment|impersonation|spam|copyright|unsafe_content|privacy|other)$")
    description: str = Field(min_length=10, max_length=4000)
    reported_user_id: str | None = Field(default=None, max_length=64)
    content_reference: str | None = Field(default=None, max_length=500)


class ReportResponse(BaseModel):
    id: str
    status: str
    created_at: str


class ReportListItem(BaseModel):
    id: str
    reporter_user_id: str
    reported_user_id: str | None = None
    category: str
    description: str
    content_reference: str | None = None
    status: str
    moderator_note: str | None = None
    created_at: str


class ReportReviewRequest(BaseModel):
    status: str = Field(pattern=r"^(reviewing|resolved|rejected)$")
    moderator_note: str | None = Field(default=None, max_length=2000)


class SuspensionCreateRequest(BaseModel):
    user_id: str = Field(min_length=36, max_length=36)
    reason: str = Field(min_length=5, max_length=1000)
    scope: str = Field(default="platform", pattern=r"^(platform|assistant|community)$")
    expires_at: str | None = Field(default=None, max_length=40)


class SuspensionResponse(BaseModel):
    id: str
    user_id: str
    reason: str
    scope: str
    expires_at: str | None = None
    created_at: str


class SuspensionRevokeRequest(BaseModel):
    suspension_id: str = Field(min_length=36, max_length=36)


class NotificationResponse(BaseModel):
    id: str
    type: str
    title: str
    body: str
    data: dict = Field(default_factory=dict)
    read_at: str | None = None
    created_at: str


class DirectMessageCreateRequest(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class DirectMessageEditRequest(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class UserBlockRequest(BaseModel):
    user_id: str = Field(min_length=36, max_length=36)


class ProfileUpdateRequest(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=24, pattern=r"^[A-Za-z0-9_.]+$")
    display_name: str | None = Field(default=None, min_length=2, max_length=40)
    bio: str | None = Field(default=None, max_length=500)
    visibility: str | None = Field(default=None, pattern=r"^(public|private)$")
    show_in_directory: bool | None = None


class CharacterCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)
    appearance_notes: str = Field(default="", max_length=2000)


class CharacterUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    appearance_notes: str | None = Field(default=None, max_length=2000)
    is_archived: bool | None = None


class ImageEstimateRequest(BaseModel):
    prompt: str = Field(min_length=10, max_length=3000)
    aspect_ratio: Literal["1:1", "3:4", "4:3", "9:16", "16:9"] = "1:1"
    image_size: Literal["1K", "2K"] = "1K"
    reference_image_base64: str | None = Field(default=None, max_length=7_000_000)
    reference_image_mime: Literal["image/png", "image/jpeg", "image/webp"] | None = None


class ImageGenerateRequest(ImageEstimateRequest):
    project_id: UUID | None = None
    quote_id: str = Field(min_length=36, max_length=36)
    confirm_provider_charge: bool = False


class VideoGenerationPrepareRequest(BaseModel):
    """Provider-neutral video brief. This model never starts a paid provider job."""

    project_id: UUID | None = None
    prompt: str = Field(min_length=10, max_length=5000)
    storyboard: str | None = Field(default=None, max_length=12000)
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = "16:9"
    duration_seconds: int = Field(default=5, ge=1, le=30)
    resolution: Literal["720p", "1080p"] = "720p"
    frame_rate: Literal[24, 25, 30, 50, 60] | None = None
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=8)
    character_id: str | None = Field(default=None, min_length=36, max_length=36)
    uses_real_person: bool = False
    likeness_consent_confirmed: bool = False
    voice_profile_id: str | None = Field(default=None, max_length=128)
    voice_consent_confirmed: bool = False
    rights_confirmed: bool = False


class SpeechEstimateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    voice: str = Field(default="Kore", min_length=1, max_length=80)
    style: str | None = Field(default=None, max_length=1000)
    project_id: UUID | None = None


class SpeechGenerateRequest(SpeechEstimateRequest):
    quote_id: str = Field(min_length=36, max_length=36)
    confirm_provider_charge: bool = False
