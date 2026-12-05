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


class MediaAssetListItem(BaseModel):
    id: str
    project_id: str | None = None
    file_name: str
    file_type: str | None = None
    metadata: dict = Field(default_factory=dict)
    created_at: str
    archived_at: str | None = None


class MediaUploadPrepareRequest(BaseModel):
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=3, max_length=100)
    file_size_bytes: int = Field(gt=0, le=100 * 1024 * 1024)
    project_id: str | None = Field(default=None, min_length=36, max_length=36)


class MediaUploadPrepareResponse(BaseModel):
    asset_id: str
    file_name: str
    mime_type: str
    max_bytes: int
    upload_url: str
    expires_in: int
    project_id: str | None = None


class MediaUploadCompleteRequest(BaseModel):
    asset_id: str = Field(min_length=36, max_length=36)
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=3, max_length=100)
    file_size_bytes: int = Field(gt=0, le=100 * 1024 * 1024)
    project_id: str | None = Field(default=None, min_length=36, max_length=36)


class MediaUploadCompleteResponse(BaseModel):
    id: str
    project_id: str | None = None
    file_name: str
    file_type: str | None = None
    metadata: dict = Field(default_factory=dict)
    created_at: str | None = None


class MediaAssetDownloadResponse(BaseModel):
    signed_url: str
    expires_in: int



class MediaAssetLinkCreateRequest(BaseModel):
    asset_id: str = Field(min_length=36, max_length=36)
    project_id: str | None = Field(default=None, min_length=36, max_length=36)
    workspace_key: str = Field(pattern=r"^(mini_cinema|image_studio|video_studio|audio_studio|music_studio|editor|advertising|coaching|education|social_video|afisha|script_scenes|prompt_studio|character_studio|other)$")
    relation_type: str = Field(pattern=r"^(input|reference|output|attachment|cover|soundtrack)$")
    display_order: int = Field(default=0, ge=0, le=100000)
    metadata: dict = Field(default_factory=dict)


class MediaAssetLinkResponse(BaseModel):
    id: str
    asset_id: str
    project_id: str | None = None
    workspace_key: str
    relation_type: str
    display_order: int = 0
    metadata: dict = Field(default_factory=dict)
    created_at: str


class MediaAssetLinkDeleteResponse(BaseModel):
    id: str
    unlinked: bool


class MediaAssetArchiveResponse(BaseModel):
    id: str
    archived: bool
    archived_at: str | None = None
