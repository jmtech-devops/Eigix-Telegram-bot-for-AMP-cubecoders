import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    token: str
    admin_id: int
    db_path: str


def cargar() -> Config:
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    admin = os.environ.get("ADMIN_ID", "").strip()
    if not token:
        raise SystemExit("Falta TELEGRAM_TOKEN")
    if not admin.isdigit():
        raise SystemExit("ADMIN_ID debe ser tu ID numérico de Telegram")
    return Config(token, int(admin), os.environ.get("DB_PATH", "eigix.db"))
