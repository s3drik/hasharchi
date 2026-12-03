"""Hasharchi ilovasini oddiy `python main.py` orqali ishga tushirish nuqtasi."""

import socket
import uvicorn


def _local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    ip = _local_ip()
    print(f"Laptop:  http://127.0.0.1:8000")
    print(f"Telefon: http://{ip}:8000")
    uvicorn.run("app.web:app", host="0.0.0.0", port=8000, reload=True)
