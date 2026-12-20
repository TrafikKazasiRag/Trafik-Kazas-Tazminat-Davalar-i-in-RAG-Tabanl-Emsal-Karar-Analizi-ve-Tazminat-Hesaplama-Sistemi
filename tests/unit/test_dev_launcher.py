"""Tek terminal başlatıcısı (scripts/dev.py) ve statik ön yüz sunumu için birim testleri."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

from trafikrag.api.main import app

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "dev.py"


def _load_dev_module():
    spec = importlib.util.spec_from_file_location("trafikrag_dev_launcher", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ensure_env_file_copies_example(tmp_path: Path) -> None:
    dev = _load_dev_module()
    (tmp_path / ".env.example").write_text("APP_CONFIG=configs/default.yaml\n", encoding="utf-8")

    created = dev.ensure_env_file(tmp_path)
    assert created is True
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "APP_CONFIG=configs/default.yaml\n"

    # İkinci çağrıda var olan .env üzerine yazmamalı
    (tmp_path / ".env").write_text("APP_CONFIG=configs/mvp.yaml\n", encoding="utf-8")
    created_again = dev.ensure_env_file(tmp_path)
    assert created_again is False
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "APP_CONFIG=configs/mvp.yaml\n"


def test_parse_db_host_port() -> None:
    dev = _load_dev_module()
    assert dev.parse_db_host_port(None) == ("127.0.0.1", 5432)
    assert dev.parse_db_host_port("postgresql+psycopg://trafik:trafik@localhost:5433/trafikrag") == (
        "localhost",
        5433,
    )
    assert dev.parse_db_host_port("postgresql://user:pass@127.0.0.1/db") == ("127.0.0.1", 5432)


def test_build_commands_and_parse_args() -> None:
    dev = _load_dev_module()
    args = dev.parse_args(["--no-db", "--no-reload", "--api-port", "8100"])
    assert args.no_db is True
    assert args.no_reload is True
    assert args.api_port == 8100

    api_cmd = dev.build_api_command("127.0.0.1", 8100, reload=False)
    assert "uvicorn" in api_cmd
    assert "trafikrag.api.main:app" in api_cmd
    assert "--reload" not in api_cmd

    api_cmd_reload = dev.build_api_command("127.0.0.1", 8000, reload=True)
    assert "--reload" in api_cmd_reload


def test_fastapi_serves_bootstrap_frontend_and_api() -> None:
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    index = client.get("/")
    assert index.status_code == 200
    assert "bootstrap@5.3.3" in index.text
    assert "/js/app.js" in index.text

    css = client.get("/css/styles.css")
    assert css.status_code == 200
    assert "--accent-solid" in css.text

    js = client.get("/js/app.js")
    assert js.status_code == 200
    assert "streamAnalysis" in js.text
