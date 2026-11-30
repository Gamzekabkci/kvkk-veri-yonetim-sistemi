import sqlite3
from datetime import datetime
from config import Config


class DatabaseManager:
    def __init__(self, db_path: str = Config.DATABASE_PATH):
        self.db_path = db_path

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def initialize_database(self) -> None:
        """Tabloları oluşturur ve varsayılan KVKK politikalarını yükler."""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS data_categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    retention_seconds INTEGER NOT NULL,
                    action_type TEXT NOT NULL CHECK(action_type IN ('DELETE', 'ANONYMIZE')),
                    description TEXT,
                    created_at TEXT NOT NULL
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS personal_data_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    record_code TEXT NOT NULL UNIQUE,
                    category_id INTEGER NOT NULL,
                    owner_name TEXT NOT NULL,
                    sensitive_value TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (category_id) REFERENCES data_categories(id) ON DELETE RESTRICT
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS deletion_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    record_code TEXT NOT NULL,
                    category_name TEXT NOT NULL,
                    action_taken TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    executed_by TEXT NOT NULL,
                    deleted_at TEXT NOT NULL
                )
            """)

            # Başlangıç veri sınıfları yoksa varsayılan KVKK politikalarını ekle
            cursor.execute("SELECT COUNT(*) FROM data_categories")
            if cursor.fetchone()[0] == 0:
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                default_policies = [
                    ("Oturum ve Çerez Logları (Demo - 30 Sn)", 30, "DELETE",
                     "Kısa süreli sistem erişim ve çerez kayıtları. Süre dolunca kalıcı silinir.", now),
                    ("Pazarlama ve İletişim Verisi (Demo - 2 Dk)", 120, "DELETE",
                     "Kampanya ve e-posta izin verileri. Süre dolunca kalıcı silinir.", now),
                    ("Müşteri Kimlik ve Sipariş Verisi (1 Yıl)", 31536000, "ANONYMIZE",
                     "Ticari mevzuat gereği saklanır, süre sonunda kişisel alanlar anonimleştirilir.", now),
                    ("Finansal Fatura Kayıtları (10 Yıl)", 315360000, "ANONYMIZE",
                     "Vergi Usul Kanunu gereği 10 yıl saklanır, ardından anonimleştirilir.", now),
                ]
                cursor.executemany("""
                    INSERT INTO data_categories (name, retention_seconds, action_type, description, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """, default_policies)

            conn.commit()