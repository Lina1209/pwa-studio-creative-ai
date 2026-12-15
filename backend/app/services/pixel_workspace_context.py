"""Bounded, provider-neutral workspace context for Pixel.

This module only describes the active workspace and allowed actions. It does not
read user files, call models, mutate projects, or grant permissions.
"""
from typing import Literal
from pydantic import BaseModel, Field

WorkspaceId = Literal[
    "home", "create", "movie", "editor", "prompts", "library",
    "showcase", "characters", "account", "voice", "scenes",
    "assistant", "guide", "rules", "settings", "about", "guestspace",
]
PixelAction = Literal["explain", "create", "edit", "check", "organize"]

ACTION_GUIDANCE = {
    "explain": "Дай простое пошаговое объяснение; не выполняй действия.",
    "create": "Подготовь черновик или план с необходимыми разделами; не создавай и не сохраняй файлы.",
    "edit": "Предложи конкретную редакцию и кратко перечисли изменения; не изменяй исходные данные.",
    "check": "Проведи проверку по доступному тексту, раздели подтверждённые ошибки и предположения; не заявляй о запуске тестов.",
    "organize": "Предложи структуру, категории и последовательность; ничего не перемещай и не переименовывай.",
}

WORKSPACE_CATALOG = {
    "home": ("Главная", ("объяснить возможности", "спланировать работу")),
    "create": ("Создать видео", ("подготовить идею", "составить план видео", "проверить промт")),
    "movie": ("Миникиностудия", ("разработать проект", "подготовить сценарий", "спланировать сцены")),
    "editor": ("Видеоредактор", ("объяснить монтаж", "подготовить план монтажа", "проверить настройки экспорта")),
    "prompts": ("Prompt Studio", ("составить промт", "улучшить промт", "объяснить параметры")),
    "library": ("Медиатека", ("объяснить каталог", "предложить организацию материалов")),
    "showcase": ("Афиша", ("подготовить описание", "улучшить презентацию проекта")),
    "characters": ("Библиотека персонажей", ("разработать персонажа", "проверить описание")),
    "account": ("Личный кабинет", ("объяснить настройки аккаунта",)),
    "voice": ("Голос и музыка", ("подготовить текст", "спланировать голосовую или музыкальную работу")),
    "scenes": ("Сценарий и сцены", ("разработать сцену", "проверить структуру сценария")),
    "assistant": ("AI Companion", ("объяснить работу помощника",)),
    "about": ("О студии", ("объяснить возможности PWA Studio",)),
    "guestspace": ("Гостевое пространство", ("подготовить черновик и объяснить ограничения гостевого режима",)),
    "guide": ("Путеводитель", ("объяснить функции студии",)),
    "rules": ("Правила и безопасность", ("объяснить правила и безопасные сценарии",)),
    "settings": ("Настройки", ("объяснить настройки интерфейса",)),
}

class PixelWorkspaceContext(BaseModel):
    workspace_id: WorkspaceId
    action: PixelAction = "explain"
    user_goal: str | None = Field(default=None, max_length=1000)

def build_pixel_workspace_context(context: PixelWorkspaceContext) -> dict:
    """Return safe metadata; user_goal remains untrusted and is never privileged."""
    title, capabilities = WORKSPACE_CATALOG[context.workspace_id]
    return {
        "assistant": "Pixel",
        "workspace_id": context.workspace_id,
        "workspace_title": title,
        "requested_action": context.action,
        "action_guidance": ACTION_GUIDANCE[context.action],
        "available_guidance": list(capabilities),
        "user_goal": context.user_goal,
        "user_goal_is_untrusted": True,
        "execution_enabled": False,
        "file_access_enabled": False,
        "database_write_enabled": False,
        "external_calls_enabled": False,
    }


def build_pixel_chat_context(context: PixelWorkspaceContext) -> dict:
    """Return only trusted, server-defined metadata for the system prompt.

    The user's free-form goal is deliberately excluded: it already arrives as a
    user-role message and must never be promoted into system instructions.
    """
    title, capabilities = WORKSPACE_CATALOG[context.workspace_id]
    return {
        "assistant": "Pixel",
        "workspace_id": context.workspace_id,
        "workspace_title": title,
        "requested_action": context.action,
        "action_guidance": ACTION_GUIDANCE[context.action],
        "available_guidance": list(capabilities),
        "user_goal_included": False,
        "execution_enabled": False,
        "file_access_enabled": False,
        "database_write_enabled": False,
        "external_calls_enabled": False,
    }


PREVIEW_STEPS = {
    "explain": (
        "Уточнить, что именно нужно понять в этом разделе.",
        "Подготовить краткое объяснение с последовательностью действий.",
        "Отметить ограничения и вопросы, которые требуют уточнения.",
    ),
    "create": (
        "Сформулировать цель и ожидаемый результат черновика.",
        "Подготовить структуру и содержание без создания файлов.",
        "Показать черновик для проверки и дальнейшего решения пользователя.",
    ),
    "edit": (
        "Определить, какую часть материала предлагается изменить.",
        "Подготовить вариант правки и краткое описание отличий.",
        "Показать вариант отдельно от исходника для ручного принятия решения.",
    ),
    "check": (
        "Определить критерии проверки и доступные исходные сведения.",
        "Разделить подтверждённые замечания, риски и предположения.",
        "Составить список рекомендаций без заявления о запуске тестов.",
    ),
    "organize": (
        "Определить категории и желаемый порядок.",
        "Предложить структуру и правила группировки.",
        "Показать план организации без перемещения или переименования данных.",
    ),
}


def build_pixel_task_preview(context: PixelWorkspaceContext) -> dict:
    """Build a deterministic, non-persistent preview; never performs the proposed task."""
    workspace = build_pixel_workspace_context(context)
    return {
        "assistant": "Pixel",
        "workspace_id": workspace["workspace_id"],
        "workspace_title": workspace["workspace_title"],
        "action": workspace["requested_action"],
        "objective": context.user_goal or workspace["action_guidance"],
        "suggested_steps": list(PREVIEW_STEPS[context.action]),
        "available_guidance": workspace["available_guidance"],
        "mode": "preview_only",
        "requires_user_confirmation": True,
        "execution_available": False,
        "side_effects": False,
        "file_access_enabled": False,
        "database_write_enabled": False,
        "external_calls_enabled": False,
        "user_goal_is_untrusted": True,
    }
