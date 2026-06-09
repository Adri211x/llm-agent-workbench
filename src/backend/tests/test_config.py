"""Tests de configuración."""

from app.config import settings


# Test: verifica que la configuración tiene valores por defecto válidos
def test_settings_defaults():
    assert settings.max_agent_iterations >= 1
    assert settings.max_upload_mb >= 1
    assert settings.max_upload_bytes == settings.max_upload_mb * 1024 * 1024


# Test: verifica que la ruta del workspace existe y es directorio
def test_workspace_path_exists():
    path = settings.workspace_path
    assert path.exists()
    assert path.is_dir()
