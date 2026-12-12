from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class AssistantMemoryNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Literal["project", "workflow", "preference", "other"]
    content: str = Field(min_length=1, max_length=300)

    @field_validator("content", mode="before")
    @classmethod
    def trim_content(cls, value):
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("Memory note cannot be blank.")
        return value


class MemoryConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class AccountantChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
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
    quote_id: str = Field(min_length=36, max_length=36)
    confirm_provider_charge: bool = False
