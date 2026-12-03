"""Provider-neutral capability and usage contracts.

This module is deliberately inert: it performs no network calls, reads no
credentials, persists no jobs, and never enables a provider. Runtime wiring
must remain behind separately reviewed admission and feature-flag controls.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping


class ProviderContractError(ValueError):
    """Provider metadata or reported usage violates the shared contract."""


class ProviderUnavailable(RuntimeError):
    """A provider/model is not explicitly enabled in the registry."""


class Modality(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    SPEECH = "speech"
    VIDEO = "video"
    MUSIC = "music"
    MODEL_2D = "2d"
    MODEL_3D = "3d"


class UsageUnit(str, Enum):
    INPUT_TOKENS = "input_tokens"
    CACHED_INPUT_TOKENS = "cached_input_tokens"
    OUTPUT_TOKENS = "output_tokens"
    IMAGES = "images"
    AUDIO_SECONDS = "audio_seconds"
    VIDEO_SECONDS = "video_seconds"
    CHARACTERS = "characters"
    JOBS = "jobs"


@dataclass(frozen=True, slots=True)
class ProviderModel:
    provider: str
    model: str
    modality: Modality
    version: str
    enabled: bool = False
    asynchronous: bool = False
    supports_cancel: bool = False
    supports_idempotency: bool = False
    supports_status_lookup: bool = False
    reports_usage: bool = False
    usage_units: tuple[UsageUnit, ...] = ()

    def __post_init__(self) -> None:
        for name in ("provider", "model", "version"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ProviderContractError(f"{name} must be a non-empty trimmed string")
            if len(value) > 128:
                raise ProviderContractError(f"{name} is too long")
        if not isinstance(self.modality, Modality):
            raise ProviderContractError("modality must be a supported Modality")
        if len(set(self.usage_units)) != len(self.usage_units):
            raise ProviderContractError("usage_units cannot contain duplicates")
        if any(not isinstance(unit, UsageUnit) for unit in self.usage_units):
            raise ProviderContractError("usage_units contains an unsupported unit")
        if self.supports_cancel and not self.asynchronous:
            raise ProviderContractError("cancellation is only meaningful for asynchronous jobs")
        if self.supports_status_lookup and not self.asynchronous:
            raise ProviderContractError("status lookup is only meaningful for asynchronous jobs")
        if self.asynchronous and not self.supports_status_lookup:
            raise ProviderContractError("asynchronous models must support status lookup")
        if self.reports_usage and not self.usage_units:
            raise ProviderContractError("reports_usage requires declared usage_units")


@dataclass(frozen=True, slots=True)
class UsageMeasurement:
    """Typed provider usage; units stay modality-specific and integer-valued."""

    values: Mapping[UsageUnit, int]
    source: str
    is_estimated: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or not self.source.strip():
            raise ProviderContractError("usage source is required")
        if not self.values:
            raise ProviderContractError("at least one usage measurement is required")
        for unit, value in self.values.items():
            if not isinstance(unit, UsageUnit):
                raise ProviderContractError("usage contains an unsupported unit")
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ProviderContractError(f"{unit.value} must be a non-negative integer")
        if UsageUnit.CACHED_INPUT_TOKENS in self.values:
            input_tokens = self.values.get(UsageUnit.INPUT_TOKENS)
            if input_tokens is None:
                raise ProviderContractError("cached input requires input token count")
            if self.values[UsageUnit.CACHED_INPUT_TOKENS] > input_tokens:
                raise ProviderContractError("cached input cannot exceed input tokens")


class ProviderRegistry:
    """In-memory, explicit allowlist; not a persistence or secret store."""

    def __init__(self, models: tuple[ProviderModel, ...] = ()) -> None:
        self._models: dict[tuple[str, str], ProviderModel] = {}
        for model in models:
            self.register(model)

    def register(self, model: ProviderModel) -> None:
        if not isinstance(model, ProviderModel):
            raise ProviderContractError("only ProviderModel entries can be registered")
        key = (model.provider, model.model)
        if key in self._models:
            raise ProviderContractError("provider/model pair is already registered")
        self._models[key] = model

    def resolve(self, provider: str, model: str) -> ProviderModel:
        entry = self._models.get((provider, model))
        if entry is None or not entry.enabled:
            raise ProviderUnavailable("provider/model is not enabled")
        return entry

    def public_capabilities(self) -> tuple[ProviderModel, ...]:
        """Return only enabled, non-secret metadata for UI capability discovery."""
        return tuple(sorted(
            (entry for entry in self._models.values() if entry.enabled),
            key=lambda item: (item.provider, item.model),
        ))
