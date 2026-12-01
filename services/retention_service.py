import re
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from database.db_manager import DatabaseManager
from models.entities import (
    DataCategory,
    PersonalDataRecord,
    DeletionLog,
    InvalidRetentionPolicyError,
    InvalidPersonalDataError,
    RecordNotFoundError,
)
from services.privacy_utils import (
    generate_record_code,
    mask_name,
    mask_sensitive_value,
    anonymize_value,
)

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


class RetentionService:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    # --- Veri Sınıfı / Politika İşlemleri ---
    def create_category(self, name: str, retention_seconds: int, action_type: str, description: str = "") -> int:
        if not name or not name.strip():
            raise InvalidRetentionPolicyError("Veri sınıfı adı boş bırakılamaz.")
        if not isinstance(retention_seconds, int) or retention_seconds <= 0:
            raise InvalidRetentionPolicyError("Saklama süresi 0'dan büyük bir tam sayı olmalıdır.")
        if action_type not in ("DELETE", "ANONYMIZE"):
            raise InvalidRetentionPolicyError("İmha türü yalnızca 'DELETE' veya 'ANONYMIZE' olabilir.")

        now_str = datetime.now().strftime(TIME_FORMAT)
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO data_categories (name, retention_seconds, action_type, description, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (name.strip(), retention_seconds, action_type, description.strip(), now_str))
                conn.commit()
                return cursor.lastrowid
        except Exception as exc:
            raise InvalidRetentionPolicyError(f"Veri sınıfı oluşturulamadı (aynı isim mevcut olabilir): {exc}")

    def delete_category(self, category_id: int) -> str:
        """İçinde kayıt bulunmayan bir veri sınıfını / politikasını siler."""
        with self.db.get_connection() as conn:
            cat = conn.execute("SELECT id, name FROM data_categories WHERE id = ?", (category_id,)).fetchone()
            if not cat:
                raise RecordNotFoundError(f"ID={category_id} olan veri sınıfı bulunamadı.")

            record_count = conn.execute(
                "SELECT COUNT(*) FROM personal_data_records WHERE category_id = ?",
                (category_id,),
            ).fetchone()[0]

            if record_count > 0:
                raise InvalidRetentionPolicyError(
                    f"'{cat['name']}' kategorisine bağlı {record_count} adet kayıt bulunduğu için politika silinemez."
                )

            conn.execute("DELETE FROM data_categories WHERE id = ?", (category_id,))
            conn.commit()
            return cat["name"]

    def get_all_categories(self) -> List[DataCategory]:
        with self.db.get_connection() as conn:
            rows = conn.execute("SELECT * FROM data_categories ORDER BY id ASC").fetchall()
            return [DataCategory(**dict(row)) for row in rows]

    # --- Kişisel Veri Kayıt İşlemleri ---
    def add_personal_record(
        self,
        category_id: int,
        owner_name: str,
        sensitive_value: str,
        created_at: Optional[datetime] = None,
    ) -> str:
        if not owner_name or not owner_name.strip():
            raise InvalidPersonalDataError("Veri sahibi adı boş bırakılamaz.")

        clean_name = owner_name.strip()
        if len(clean_name) < 2 or any(char.isdigit() for char in clean_name):
            raise InvalidPersonalDataError("Veri sahibi adı en az 2 harften oluşmalı ve rakam içermemelidir.")

        if not sensitive_value or not sensitive_value.strip():
            raise InvalidPersonalDataError("Kişisel veri içeriği boş bırakılamaz.")

        clean_value = sensitive_value.strip()
        email_pattern = r"^[\w\.-]+@[\w\.-]+\.\w{2,}$"
        phone_pattern = r"^(\+90|0)?5\d{9}$"
        tckn_pattern = r"^[1-9]\d{10}$"
        if not (
            re.match(email_pattern, clean_value)
            or re.match(phone_pattern, clean_value.replace(" ", ""))
            or re.match(tckn_pattern, clean_value)
        ):
            raise InvalidPersonalDataError(
                "Kişisel veri alanı geçerli bir e-posta, cep telefonu (05XXXXXXXXX) veya 11 haneli kimlik numarası olmalıdır."
            )

        with self.db.get_connection() as conn:
            cat = conn.execute("SELECT * FROM data_categories WHERE id = ?", (category_id,)).fetchone()
            if not cat:
                raise RecordNotFoundError(f"ID={category_id} olan veri sınıfı bulunamadı.")

            base_time = created_at or datetime.now()
            expires_time = base_time + timedelta(seconds=cat["retention_seconds"])
            record_code = generate_record_code()

            conn.execute("""
                INSERT INTO personal_data_records
                (record_code, category_id, owner_name, sensitive_value, status, created_at, expires_at)
                VALUES (?, ?, ?, ?, 'ACTIVE', ?, ?)
            """, (
                record_code,
                category_id,
                clean_name,
                clean_value,
                base_time.strftime(TIME_FORMAT),
                expires_time.strftime(TIME_FORMAT),
            ))
            conn.commit()
            return record_code

    def get_all_records(self, reference_time: Optional[datetime] = None) -> List[Dict]:
        now = reference_time or datetime.now()
        with self.db.get_connection() as conn:
            rows = conn.execute("""
                SELECT r.*, c.name AS category_name, c.action_type
                FROM personal_data_records r
                JOIN data_categories c ON r.category_id = c.id
                ORDER BY r.id DESC
            """).fetchall()

        result = []
        for row in rows:
            item = dict(row)
            exp_dt = datetime.strptime(item["expires_at"], TIME_FORMAT)
            remaining = int((exp_dt - now).total_seconds())
            item["remaining_seconds"] = max(0, remaining)
            item["is_expired"] = remaining <= 0 and item["status"] == "ACTIVE"
            item["masked_owner"] = mask_name(item["owner_name"])
            item["masked_value"] = mask_sensitive_value(item["sensitive_value"])
            result.append(item)
        return result

    # --- Otomatik Politika Yürütme Motoru ---
    def run_retention_policies(self, reference_time: Optional[datetime] = None) -> Dict[str, int]:
        """Saklama süresi dolan kayıtları tespit eder, politikaya göre siler/anonimleştirir ve loglar."""
        now = reference_time or datetime.now()
        now_str = now.strftime(TIME_FORMAT)

        deleted_count = 0
        anonymized_count = 0

        with self.db.get_connection() as conn:
            expired_rows = conn.execute("""
                SELECT r.id, r.record_code, r.sensitive_value, c.name AS category_name, c.action_type
                FROM personal_data_records r
                JOIN data_categories c ON r.category_id = c.id
                WHERE r.status = 'ACTIVE' AND r.expires_at <= ?
            """, (now_str,)).fetchall()

            for row in expired_rows:
                if row["action_type"] == "DELETE":
                    conn.execute("DELETE FROM personal_data_records WHERE id = ?", (row["id"],))
                    action_taken = "PERMANENT_DELETE"
                    deleted_count += 1
                else:
                    anon_val = anonymize_value(row["sensitive_value"])
                    conn.execute("""
                        UPDATE personal_data_records
                        SET owner_name = 'ANONİM_KULLANICI',
                            sensitive_value = ?,
                            status = 'ANONYMIZED'
                        WHERE id = ?
                    """, (anon_val, row["id"]))
                    action_taken = "ANONYMIZATION"
                    anonymized_count += 1

                conn.execute("""
                    INSERT INTO deletion_logs
                    (record_code, category_name, action_taken, reason, executed_by, deleted_at)
                    VALUES (?, ?, ?, 'RETENTION_EXPIRED', 'SYSTEM_SCHEDULER', ?)
                """, (row["record_code"], row["category_name"], action_taken, now_str))

            conn.commit()

        return {
            "processed_total": deleted_count + anonymized_count,
            "deleted": deleted_count,
            "anonymized": anonymized_count,
        }

    # --- KVKK Madde 7: Unutulma Hakkı (Talep Üzerine Manuel İmha) ---
    def delete_record_on_request(self, record_id: int, reference_time: Optional[datetime] = None) -> bool:
        """Kaydı imha eder. Süresi zaten dolmuşsa RETENTION_EXPIRED / SYSTEM_SCHEDULER olarak loglar."""
        now = reference_time or datetime.now()
        now_str = now.strftime(TIME_FORMAT)

        with self.db.get_connection() as conn:
            row = conn.execute("""
                SELECT r.id, r.record_code, r.status, r.expires_at, c.name AS category_name
                FROM personal_data_records r
                JOIN data_categories c ON r.category_id = c.id
                WHERE r.id = ?
            """, (record_id,)).fetchone()

            if not row:
                raise RecordNotFoundError(f"ID={record_id} olan kişisel veri kaydı bulunamadı.")

            exp_dt = datetime.strptime(row["expires_at"], TIME_FORMAT)
            is_already_expired = (exp_dt <= now) and (row["status"] == "ACTIVE")

            reason = "RETENTION_EXPIRED" if is_already_expired else "USER_REQUEST_ART7"
            executed_by = "SYSTEM_SCHEDULER" if is_already_expired else "ADMIN_MANUAL"

            conn.execute("DELETE FROM personal_data_records WHERE id = ?", (record_id,))
            conn.execute("""
                INSERT INTO deletion_logs
                (record_code, category_name, action_taken, reason, executed_by, deleted_at)
                VALUES (?, ?, 'PERMANENT_DELETE', ?, ?, ?)
            """, (row["record_code"], row["category_name"], reason, executed_by, now_str))
            conn.commit()
            return is_already_expired

    # --- Denetim Kayıtları (Audit Logs) ve İstatistikler ---
    def get_deletion_logs(self) -> List[DeletionLog]:
        with self.db.get_connection() as conn:
            rows = conn.execute("SELECT * FROM deletion_logs ORDER BY id DESC").fetchall()
            return [DeletionLog(**dict(row)) for row in rows]

    def get_dashboard_stats(self) -> Dict[str, int]:
        with self.db.get_connection() as conn:
            total_categories = conn.execute("SELECT COUNT(*) FROM data_categories").fetchone()[0]
            active_records = conn.execute(
                "SELECT COUNT(*) FROM personal_data_records WHERE status = 'ACTIVE'"
            ).fetchone()[0]
            anonymized_records = conn.execute(
                "SELECT COUNT(*) FROM personal_data_records WHERE status = 'ANONYMIZED'"
            ).fetchone()[0]
            total_deletions = conn.execute("SELECT COUNT(*) FROM deletion_logs").fetchone()[0]

        return {
            "total_categories": total_categories,
            "active_records": active_records,
            "anonymized_records": anonymized_records,
            "total_deletions": total_deletions,
        }