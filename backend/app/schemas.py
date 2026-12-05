from typing import Literal

from pydantic import BaseModel, Field


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


class ChatResponse(BaseModel):
    reply: str
    provider: str
    model: str


class PromptRequest(BaseModel):
    idea: str = Field(min_length=1, max_length=8000)
    purpose: str = Field(default="video", max_length=80)
    language: str = Field(default="English", max_length=40)
    style: str | None = Field(default=None, max_length=300)


class PromptResponse(BaseModel):
    prompt: str
    provider: str
    model: str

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


class GenerationJobCreateRequest(BaseModel):
    kind: Literal["image", "video", "speech", "music", "sound_effect", "render"]
    prompt: str = Field(min_length=1, max_length=12000)
    project_id: str | None = Field(default=None, min_length=36, max_length=36)
    scene_id: str | None = Field(default=None, max_length=120)
    settings: dict = Field(default_factory=dict)


class GenerationJobResponse(BaseModel):
    id: str
    owner_id: str
    project_id: str | None = None
    scene_id: str | None = None
    kind: str
    status: str
    prompt: str
    settings: dict = Field(default_factory=dict)
    created_at: str


class SpeechEstimateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    character_id: str | None = Field(default=None, min_length=36, max_length=36)
    voice: str = Field(default="Kore", min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    style: str = Field(default="friendly, warm, clear Russian female narration", max_length=300)
    language_code: str = Field(default="ru-RU", pattern=r"^[a-z]{2,3}(?:-[A-Z]{2})?$")


class SpeechGenerateRequest(SpeechEstimateRequest):
    quote_id: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    confirm_provider_charge: bool = False


class MusicEstimateRequest(BaseModel):
    prompt: str = Field(min_length=10, max_length=3000)
    model: Literal["lyria-3.5", "lyria-3-clip-preview"] = "lyria-3.5"


class MusicGenerateRequest(MusicEstimateRequest):
    quote_id: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    confirm_provider_charge: bool = False


class ImageEstimateRequest(BaseModel):
    prompt: str = Field(min_length=10, max_length=3000)
    character_id: str | None = Field(default=None, min_length=36, max_length=36)
    aspect_ratio: Literal["1:1", "3:4", "4:3", "9:16", "16:9"] = "1:1"
    image_size: Literal["1K", "2K"] = "1K"
    reference_image_base64: str | None = Field(default=None, max_length=7_000_000)
    reference_image_mime: Literal["image/png", "image/jpeg", "image/webp"] | None = None


class ImageGenerateRequest(ImageEstimateRequest):
    quote_id: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    confirm_provider_charge: bool = False


class VideoEstimateRequest(BaseModel):
    prompt: str = Field(min_length=10, max_length=3000)
    character_id: str | None = Field(default=None, min_length=36, max_length=36)
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    duration_seconds: Literal[5, 8, 10] = 5
    reference_image_base64: str | None = Field(default=None, max_length=7_000_000)
    reference_image_mime: Literal["image/png", "image/jpeg", "image/webp"] | None = None


class VideoGenerateRequest(VideoEstimateRequest):
    quote_id: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    confirm_provider_charge: bool = False


class KatiVoiceSettingsRequest(BaseModel):
    voice_id: str = Field(min_length=1, max_length=80)
    language_code: str = Field(default="ru-RU", pattern=r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
    style: str = Field(min_length=1, max_length=300)
