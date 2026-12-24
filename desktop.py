"""BoneAge IO — versão desktop: abre o app numa janela própria (sem navegador, sem terminal).

Tudo roda localmente (127.0.0.1) e offline. Abre uma tela de inicialização imediata
enquanto o motor de IA carrega em segundo plano; se a janela nativa não estiver
disponível (ex.: Windows 10 sem WebView2), abre no navegador padrão como alternativa.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

SPLASH_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8" />
<style>
  html, body {
    margin: 0; height: 100%; background: #0b0f17; color: #edf2f9;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    display: flex; align-items: center; justify-content: center;
  }
  .box { text-align: center; }
  .mark {
    width: 56px; height: 56px; border-radius: 14px; margin: 0 auto 18px;
    background: linear-gradient(135deg, #38bdf8, #2dd4bf);
    color: #06131f; font-weight: 800; font-size: 22px;
    display: flex; align-items: center; justify-content: center;
  }
  h1 { margin: 0; font-size: 19px; font-weight: 700; }
  p { margin: 8px 0 0; color: #8a9bb8; font-size: 13px; }
  .spin {
    width: 24px; height: 24px; margin: 22px auto 0;
    border: 2.5px solid rgba(56,189,248,0.22); border-top-color: #38bdf8;
    border-radius: 50%; animation: r .75s linear infinite;
  }
  @keyframes r { to { transform: rotate(360deg); } }
</style>
</head>
<body>
  <div class="box">
    <div class="mark">IO</div>
    <h1>BoneAge IO</h1>
    <p>Iniciando motor local Greulich &amp; Pyle (100% offline)...</p>
    <div class="spin"></div>
  </div>
</body>
</html>
"""


def _ensure_stdio() -> Path | None:
    """
    No Windows com PyInstaller --windowed, sys.stdout e sys.stderr são None.
    Redireciona para um arquivo de log local (ou os.devnull) evitando crashes em uvicorn/logging.
    """
    log_path: Path | None = None
    if sys.stdout is None or sys.stderr is None:
        try:
            if sys.platform == "win32":
                base = Path(os.environ.get("APPDATA", Path.home())) / "BoneAgeIO"
            elif sys.platform == "darwin":
                base = Path.home() / "Library" / "Application Support" / "BoneAgeIO"
            else:
                base = Path.home() / ".boneage-io"
            base.mkdir(parents=True, exist_ok=True)
            log_path = base / "boneage_io.log"
            stream = open(log_path, "w", encoding="utf-8", buffering=1)
        except OSError:
            stream = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    return log_path


def _free_port(preferred: int = 8765) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("Nenhuma porta local livre encontrada.")


def _wait_until_up(port: int, server_holder: dict, timeout: float = 90.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if server_holder.get("error") is not None:
            return False
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.4):
                return True
        except OSError:
            time.sleep(0.12)
    return False


def main() -> int:
    import multiprocessing

    multiprocessing.freeze_support()
    _ensure_stdio()

    port = _free_port(int(os.getenv("BONEAGE_PORT", "8765")))
    url = f"http://127.0.0.1:{port}/"
    server_holder: dict = {"server": None, "error": None}

    def _run_server() -> None:
        try:
            import uvicorn
            from app.main import app

            srv = uvicorn.Server(
                uvicorn.Config(
                    app,
                    host="127.0.0.1",
                    port=port,
                    log_level="warning",
                    log_config=None,
                    access_log=False,
                    loop="asyncio",
                    http="h11",
                    ws="none",
                )
            )
            server_holder["server"] = srv
            srv.run()
        except Exception as exc:
            server_holder["error"] = traceback.format_exc()
            print(f"Erro ao iniciar servidor interno: {exc}\n{server_holder['error']}", file=sys.stderr, flush=True)

    threading.Thread(target=_run_server, daemon=True).start()

    if os.getenv("BONEAGE_NO_WINDOW") == "1":
        if not _wait_until_up(port, server_holder):
            print("Falha ao iniciar o servidor local:", server_holder.get("error") or "timeout", file=sys.stderr, flush=True)
            return 1
        print(f"BoneAge IO rodando em {url} (sem janela). Ctrl+C para sair.", flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    else:
        try:
            import webview

            window = webview.create_window(
                "BoneAge IO — Idade Óssea (Greulich & Pyle)",
                html=SPLASH_HTML,
                width=1240,
                height=840,
                min_size=(920, 640),
                background_color="#0b0f17",
            )

            def _on_ready(win) -> None:
                if _wait_until_up(port, server_holder):
                    win.load_url(url)
                else:
                    err = server_holder.get("error") or "Tempo limite excedido."
                    win.load_html(
                        f"<body style='background:#0b0f17;color:#fb7185;font-family:sans-serif;padding:40px'>"
                        f"<h2>Não foi possível iniciar o BoneAge IO</h2><pre>{err}</pre></body>"
                    )

            webview.start(_on_ready, window)
        except Exception as exc:
            print(f"Janela nativa indisponível ({exc}); abrindo no navegador.", file=sys.stderr, flush=True)
            if not _wait_until_up(port, server_holder):
                return 1
            webbrowser.open(url)
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass

    srv = server_holder.get("server")
    if srv is not None:
        srv.should_exit = True
    return 0


if __name__ == "__main__":
    sys.exit(main())
