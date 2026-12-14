from pydantic import ValidationError
import pytest

from app.services.pixel_workspace_context import PixelWorkspaceContext, build_pixel_workspace_context


def test_pixel_context_maps_active_workspace_to_fixed_capabilities():
    result = build_pixel_workspace_context(PixelWorkspaceContext(workspace_id="editor", action="check"))
    assert result["workspace_title"] == "Видеоредактор"
    assert "проверить настройки экспорта" in result["available_guidance"]
    assert result["requested_action"] == "check"


def test_pixel_context_never_grants_execution_or_data_access():
    result = build_pixel_workspace_context(
        PixelWorkspaceContext(workspace_id="library", user_goal="Организуй мои файлы")
    )
    assert result["execution_enabled"] is False
    assert result["file_access_enabled"] is False
    assert result["database_write_enabled"] is False
    assert result["external_calls_enabled"] is False
    assert result["user_goal_is_untrusted"] is True


def test_pixel_context_rejects_unknown_workspace_and_action():
    with pytest.raises(ValidationError):
        PixelWorkspaceContext(workspace_id="admin")
    with pytest.raises(ValidationError):
        PixelWorkspaceContext(workspace_id="editor", action="deploy")


def test_pixel_context_bounds_user_goal():
    with pytest.raises(ValidationError):
        PixelWorkspaceContext(workspace_id="create", user_goal="x" * 1001)
