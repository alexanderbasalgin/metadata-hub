"""Запуск MetaDesk из IDE. Сервисы работают в Docker."""

import subprocess
import time
import webbrowser
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
URL = "http://localhost:8501"


def main():
    # Команды выполняются из папки, где лежит compose.yaml.
    for command in (["build", "bootstrap"], ["up", "-d"]):
        subprocess.run(["docker", "compose", *command], cwd=ROOT, check=True)

    # Контейнер может уже работать, пока страница ещё загружается.
    for _ in range(90):
        try:
            with urlopen(URL + "/_stcore/health", timeout=2) as response:
                if response.status == 200:
                    print("MetaDesk:", URL)
                    webbrowser.open(URL)
                    return
        except (URLError, OSError):
            pass
        time.sleep(2)
    raise SystemExit("Интерфейс не ответил. Выполни docker compose logs --tail 40 ui")


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError:
        raise SystemExit("Команда docker не найдена. Проверь установку Docker Desktop.")
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode)
