"""Запуск интерфейса: python -m mhub [порт]. В Docker слушает 0.0.0.0:8080, снаружи порт открыт только на 127.0.0.1."""
import sys

from .config import ENV
from .web import create_app


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(ENV.get("MH_PORT", "8080"))
    host = ENV.get("MH_HOST", "127.0.0.1")
    app = create_app()
    try:
        from waitress import serve
    except ImportError:
        app.run(host=host, port=port, threaded=True)
    else:
        print(f"Каталог метаданных: http://{host}:{port}", flush=True)
        serve(app, host=host, port=port, threads=8)


if __name__ == "__main__":
    main()
