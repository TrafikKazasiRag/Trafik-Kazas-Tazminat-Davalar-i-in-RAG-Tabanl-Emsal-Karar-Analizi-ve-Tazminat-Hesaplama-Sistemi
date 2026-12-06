"""Kök dizindeki .env dosyasını ortam değişkenlerine yükler (python-dotenv gerekmez).

Zaten tanımlı değişkenlerin üzerine yazmaz; boş değerleri atlar.
"""
import os
from pathlib import Path

ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


def load_env_file(path: Path = ROOT_ENV) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if key.strip() and value:
            os.environ.setdefault(key.strip(), value)
