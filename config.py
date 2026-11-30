import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "kvkk-guard-privacy-by-design-2026")
    DATABASE_PATH = os.path.join(BASE_DIR, "kvkk_guard.db")