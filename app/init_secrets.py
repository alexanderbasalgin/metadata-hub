import os
import secrets
from pathlib import Path
from cryptography.fernet import Fernet


# При повторном запуске оставляем прежний ключ.
def generate(path, value):
    destination = Path(path)
    if destination.exists():
        if not destination.read_bytes().strip():
            raise RuntimeError("Пустой файл настроек: " + path)
        return
    temp = destination.with_suffix(".tmp")
    temp.write_bytes(value + b"\n")
    os.chmod(temp, 0o444)
    temp.replace(destination)


if __name__ == "__main__":
    generate("/dbsecret/db_password", secrets.token_urlsafe(40).encode())
    generate("/cipher/cipher", Fernet.generate_key())
