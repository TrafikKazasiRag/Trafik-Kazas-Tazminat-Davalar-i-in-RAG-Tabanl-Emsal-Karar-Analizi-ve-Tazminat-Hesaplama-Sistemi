"""Backend (FastAPI/uvicorn) ve Frontend (Vite) servislerini tek terminalde başlatır.

İlk çalıştırmada eksikse `.env` dosyasını oluşturur, Docker varsa PostgreSQL'i
kaldırıp `alembic upgrade head` çalıştırır, `frontend/node_modules` yoksa
`npm ci` ile bağımlılıkları kurar ve ardından API + Web arayüzünü tek pencerede
birlikte çalıştırır. Ctrl+C her iki süreci de temiz biçimde kapatır.

Kullanım:
    python scripts/dev.py
    python scripts/dev.py --no-db
    python scripts/dev.py --open
"""
from __future__ import annotations

import argparse
import contextlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / "frontend"

# ANSI renk kodları (yalnızca TTY'de kullanılır)
_COLORS = {
    "setup": "\033[36m",  # cyan
    "api": "\033[32m",    # green
    "web": "\033[35m",    # magenta
    "warn": "\033[33m",   # yellow
    "err": "\033[31m",    # red
    "reset": "\033[0m",
}

_print_lock = threading.Lock()


def _enable_windows_ansi() -> None:
    if os.name != "nt":
        return
    with contextlib.suppress(OSError, AttributeError):
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING


def _log(tag: str, message: str, color: str | None = None) -> None:
    use_color = sys.stdout.isatty()
    c = _COLORS.get(color or tag, "") if use_color else ""
    reset = _COLORS["reset"] if use_color and c else ""
    prefix = f"{c}[{tag}]{reset}"
    with _print_lock:
        print(f"{prefix} {message}", flush=True)


def ensure_env_file(root: Path = ROOT) -> bool:
    """`.env` yoksa `.env.example` dosyasından kopyalar. Oluşturulduysa True döner."""
    env_path = root / ".env"
    example_path = root / ".env.example"
    if env_path.exists():
        return False
    if example_path.exists():
        shutil.copyfile(example_path, env_path)
        _log("setup", ".env bulunamadı; .env.example dosyasından oluşturuldu.")
        return True
    return False


def load_dotenv_into_dict(env_path: Path) -> dict[str, str]:
    """Basit .env okuyucu (ortamda zaten tanımlı değerlerin üzerine yazmaz)."""
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            values[key] = value
    return values


def parse_db_host_port(database_url: str | None) -> tuple[str, int]:
    """DATABASE_URL içinden (host, port) bilgisini çıkarır."""
    if not database_url:
        return ("127.0.0.1", 5432)
    # SQLAlchemy sürücü sonekini (+psycopg gibi) urlparse için temizle
    normalized = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    parsed = urlparse(normalized)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 5432
    return (host, port)


def wait_for_tcp(host: str, port: int, timeout: float = 20.0) -> bool:
    """Belirtilen TCP portu açılana kadar bekler."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def find_npm() -> str | None:
    if os.name == "nt":
        return shutil.which("npm.cmd") or shutil.which("npm")
    return shutil.which("npm")


def ensure_database(root: Path, env: dict[str, str]) -> None:
    """Docker varsa PostgreSQL'i başlatır ve Alembic migration'larını uygular."""
    docker = shutil.which("docker")
    if not docker:
        _log("warn", "Docker bulunamadı; veritabanı adımı atlanıyor (yalnızca hesaplama modu).")
        return

    _log("setup", "PostgreSQL başlatılıyor (docker compose up -d db)...")
    res = subprocess.run(
        [docker, "compose", "up", "-d", "db"],
        cwd=root,
        env=env,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0:
        _log("warn", "Docker/PostgreSQL başlatılamadı (Docker Desktop kapalı olabilir); veritabanısız devam ediliyor.")
        return

    host, port = parse_db_host_port(env.get("DATABASE_URL"))
    if not wait_for_tcp(host, port, timeout=20.0):
        _log("warn", f"PostgreSQL {host}:{port} üzerinde yanıt vermedi; migration atlanıyor.")
        return

    _log("setup", "Veritabanı şeması güncelleniyor (alembic upgrade head)...")
    mig = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=root,
        env=env,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if mig.returncode != 0:
        detail = (mig.stdout or "").strip().splitlines()
        last_line = detail[-1] if detail else "bilinmeyen hata"
        _log("warn", f"Alembic migration tamamlanamadı ({last_line}); uygulama yine de başlatılıyor.")
    else:
        _log("setup", "Veritabanı hazır.")


def ensure_frontend_deps(frontend_dir: Path, npm_exe: str, env: dict[str, str]) -> bool:
    """`frontend/node_modules` yoksa bağımlılıkları kurar."""
    if (frontend_dir / "node_modules").exists():
        return True
    _log("setup", "Frontend bağımlılıkları bulunamadı; npm ci çalıştırılıyor...")
    cmd = [npm_exe, "ci"] if (frontend_dir / "package-lock.json").exists() else [npm_exe, "install"]
    res = subprocess.run(cmd, cwd=frontend_dir, env=env, check=False)
    if res.returncode != 0 and cmd[1] == "ci":
        _log("warn", "npm ci başarısız oldu; npm install deneniyor...")
        res = subprocess.run([npm_exe, "install"], cwd=frontend_dir, env=env, check=False)
    return res.returncode == 0


def build_api_command(host: str, port: int, reload: bool) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "trafikrag.api.main:app",
        "--host",
        host,
        "--port",
        str(port),
    ]
    if reload:
        cmd.append("--reload")
    return cmd


def build_web_command(npm_exe: str, port: int) -> list[str]:
    return [npm_exe, "run", "dev", "--", "--port", str(port)]


def _stream_output(proc: subprocess.Popen[str], tag: str) -> None:
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            _log(tag, line.rstrip("\r\n"))
    except ValueError:
        pass


def _terminate_tree(proc: subprocess.Popen[str], name: str) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except OSError:
        with contextlib.suppress(OSError):
            proc.terminate()
    _log("setup", f"{name} durduruldu.")


def _spawn(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen[str]:
    kwargs: dict[str, object] = {
        "cwd": cwd,
        "env": env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
    }
    if os.name != "nt":
        kwargs["start_new_session"] = True
    return subprocess.Popen(cmd, **kwargs)  # type: ignore[arg-type]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Backend (FastAPI) ve Frontend (Vite) sunucularını tek terminalde başlatır."
    )
    parser.add_argument("--no-db", action="store_true", help="Docker DB ve Alembic adımlarını atla")
    parser.add_argument("--no-reload", action="store_true", help="Uvicorn --reload özelliğini kapat")
    parser.add_argument("--api-host", default="127.0.0.1", help="API host adresi (varsayılan: 127.0.0.1)")
    parser.add_argument("--api-port", type=int, default=8000, help="API portu (varsayılan: 8000)")
    parser.add_argument("--web-port", type=int, default=5173, help="Frontend portu (varsayılan: 5173)")
    parser.add_argument("--open", dest="open_browser", action="store_true", help="Hazır olunca tarayıcıyı aç")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    _enable_windows_ansi()
    args = parse_args(argv)

    ensure_env_file(ROOT)

    env = os.environ.copy()
    for key, value in load_dotenv_into_dict(ROOT / ".env").items():
        env.setdefault(key, value)
    env["PYTHONUNBUFFERED"] = "1"

    # Paket editable kurulmamış olsa bile `src` yolunu görünür kıl
    src_path = str(ROOT / "src")
    existing_pypath = env.get("PYTHONPATH", "")
    if src_path not in existing_pypath.split(os.pathsep):
        env["PYTHONPATH"] = f"{src_path}{os.pathsep}{existing_pypath}" if existing_pypath else src_path

    if not args.no_db:
        ensure_database(ROOT, env)

    npm_exe = find_npm()
    if not npm_exe:
        _log("err", "npm bulunamadı. Node.js kurulu olduğundan ve PATH'te yer aldığından emin olun.")
        return 1

    if not ensure_frontend_deps(FRONTEND_DIR, npm_exe, env):
        _log("err", "Frontend bağımlılıkları kurulamadı.")
        return 1

    web_env = env.copy()
    web_env.setdefault("VITE_API_BASE_URL", f"http://{args.api_host}:{args.api_port}")

    api_cmd = build_api_command(args.api_host, args.api_port, reload=not args.no_reload)
    web_cmd = build_web_command(npm_exe, args.web_port)

    _log("setup", "=" * 56)
    _log("setup", f"Arayüz (Web) : http://localhost:{args.web_port}")
    _log("setup", f"API          : http://{args.api_host}:{args.api_port}")
    _log("setup", f"API Doküman  : http://{args.api_host}:{args.api_port}/docs")
    _log("setup", "Durdurmak için Ctrl+C tuşlarına basın.")
    _log("setup", "=" * 56)

    api_proc = _spawn(api_cmd, ROOT, env)
    web_proc = _spawn(web_cmd, FRONTEND_DIR, web_env)

    threads = [
        threading.Thread(target=_stream_output, args=(api_proc, "api"), daemon=True),
        threading.Thread(target=_stream_output, args=(web_proc, "web"), daemon=True),
    ]
    for t in threads:
        t.start()

    if args.open_browser:
        def _open_when_ready() -> None:
            if wait_for_tcp("localhost", args.web_port, timeout=15.0):
                webbrowser.open(f"http://localhost:{args.web_port}")

        threading.Thread(target=_open_when_ready, daemon=True).start()

    exit_code = 0
    try:
        while True:
            api_rc = api_proc.poll()
            web_rc = web_proc.poll()
            if api_rc is not None:
                _log("err", f"API süreci kapandı (çıkış kodu: {api_rc}).")
                exit_code = api_rc or 1
                break
            if web_rc is not None:
                _log("err", f"Web süreci kapandı (çıkış kodu: {web_rc}).")
                exit_code = web_rc or 1
                break
            time.sleep(0.3)
    except KeyboardInterrupt:
        _log("setup", "Kapatılıyor...")
        exit_code = 0
    finally:
        _terminate_tree(web_proc, "Web")
        _terminate_tree(api_proc, "API")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
