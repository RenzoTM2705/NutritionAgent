"""Pruebas del renombrado NutricionAgent → NutritionAgent."""

from __future__ import annotations

from app import entorno


def _antigua(base):
    vieja = base / "NutricionAgent"
    (vieja / "data" / "vault" / "alimentos").mkdir(parents=True)
    (vieja / "data" / "vault" / "alimentos" / "arroz.md").write_text("arroz", encoding="utf-8")
    (vieja / "settings.json").write_text('{"tema": "oscuro"}', encoding="utf-8")
    (vieja / ".env").write_text("LOG_LEVEL=DEBUG\n", encoding="utf-8")
    return vieja


def _sin_redireccion(monkeypatch):
    monkeypatch.delenv("NUTRITIONAGENT_SETTINGS_DIR", raising=False)
    monkeypatch.delenv("NUTRICIONAGENT_SETTINGS_DIR", raising=False)


def test_copia_todo_si_la_carpeta_nueva_no_existe(tmp_path, monkeypatch):
    _sin_redireccion(monkeypatch)
    vieja = _antigua(tmp_path)
    copiados = entorno.migrar_carpeta_antigua(tmp_path)
    nueva = tmp_path / "NutritionAgent"
    assert set(copiados) == {"data", "settings.json", ".env"}
    assert (nueva / "data" / "vault" / "alimentos" / "arroz.md").read_text(encoding="utf-8") == "arroz"
    assert (nueva / "settings.json").exists()
    assert vieja.exists()  # nunca se mueve ni se borra


def test_respeta_lo_que_creo_el_instalador(tmp_path, monkeypatch):
    """El instalador crea la carpeta nueva con bóveda vacía y .env de plantilla."""
    _sin_redireccion(monkeypatch)
    _antigua(tmp_path)
    ejemplo = tmp_path / ".env.example"
    ejemplo.write_text("LOG_LEVEL=INFO\n", encoding="utf-8")
    nueva = tmp_path / "NutritionAgent"
    (nueva / "data" / "vault").mkdir(parents=True)
    (nueva / ".env").write_text("LOG_LEVEL=INFO\n", encoding="utf-8")
    entorno.migrar_carpeta_antigua(tmp_path, ejemplo_env=ejemplo)
    assert (nueva / ".env").read_text(encoding="utf-8") == "LOG_LEVEL=DEBUG\n"
    assert (nueva / "data" / "vault" / "alimentos" / "arroz.md").exists()


def test_no_sobrescribe_datos_nuevos(tmp_path, monkeypatch):
    _sin_redireccion(monkeypatch)
    _antigua(tmp_path)
    nueva = tmp_path / "NutritionAgent"
    (nueva / "data" / "vault").mkdir(parents=True)
    (nueva / "data" / "vault" / "perfil.md").write_text("nuevo", encoding="utf-8")
    (nueva / "settings.json").write_text('{"tema": "claro"}', encoding="utf-8")
    (nueva / ".env").write_text("PROPIO=1\n", encoding="utf-8")
    assert entorno.migrar_carpeta_antigua(tmp_path) == []
    assert (nueva / "settings.json").read_text(encoding="utf-8") == '{"tema": "claro"}'
    assert not (nueva / "data" / "vault" / "alimentos").exists()


def test_no_migra_con_carpeta_redirigida(tmp_path, monkeypatch):
    _antigua(tmp_path)
    monkeypatch.setenv("NUTRITIONAGENT_SETTINGS_DIR", str(tmp_path / "otra"))
    assert entorno.migrar_carpeta_antigua(tmp_path) == []


def test_getenv_app_prefiere_el_nombre_nuevo(monkeypatch):
    monkeypatch.setenv("NUTRICIONAGENT_DATA_DIR", "vieja")
    monkeypatch.delenv("NUTRITIONAGENT_DATA_DIR", raising=False)
    assert entorno.getenv_app("DATA_DIR") == "vieja"
    monkeypatch.setenv("NUTRITIONAGENT_DATA_DIR", "nueva")
    assert entorno.getenv_app("DATA_DIR") == "nueva"
