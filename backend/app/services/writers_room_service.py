from __future__ import annotations

import json

from fastapi import HTTPException


def build_writers_room_messages(payload) -> list[dict[str, str]]:
    """Build a bounded, canon-aware screenplay request without persisting prompt data."""
    context = {
        "logline": payload.bible.logline,
        "world": payload.bible.world,
        "canon_rules": payload.bible.rules,
        "visual_style": payload.bible.visual_style,
        "story_arcs": payload.bible.story_arcs,
        "characters": payload.characters[:20],
        "existing_scenes": payload.scenes[:40],
        "creative_brief": payload.brief,
        "format": payload.format,
        "episode_count": payload.episode_count,
        "target_minutes": payload.target_minutes,
        "language": payload.language,
    }
    encoded = json.dumps(context, ensure_ascii=False)
    if len(encoded) > 30000:
        raise HTTPException(status_code=422, detail="Контекст Writers’ Room слишком большой. Сократите описание или число сцен.")
    system = (
        "Ты — опытный сценарист и редактор Writers’ Room PWA Studio. "
        "Создавай оригинальные, драматургически цельные сценарии. Сохраняй канон мира, "
        "закреплённые особенности персонажей и непрерывность уже существующих сцен. "
        "Не меняй факты канона молча: отмечай противоречия отдельным блоком. "
        "Пиши на языке, указанном пользователем. Не утверждай, что запустил рендер или создал видео. "
        "Верни редактируемый сценарный документ с заголовками: название и логлайн; тема; "
        "арки персонажей; структура серий/актов; посценовый план с целью, действием, конфликтом, "
        "диалоговыми опорами, камерой и continuity; ключевые диалоги; кульминация и финал; "
        "вопросы/противоречия для автора. Будь конкретным и избегай общих фраз."
    )
    user = (
        "Подготовь сценарную разработку для проекта ShowFactory. Используй данные ниже как "
        "творческое задание и источник канона. Сначала продумай драматургию, затем выдай "
        "структурированный документ, который автор сможет редактировать и сохранять.\n\n"
        + encoded
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
