from dataclasses import dataclass
from typing import Optional


# --- Özel İstisna (Exception) Sınıfları ---
class KVKKError(Exception):
    """KVKK-Guard sistemi için temel istisna sınıfı."""
    pass


class InvalidRetentionPolicyError(KVKKError):
    """Geçersiz saklama süresi veya imha türü tanımlandığında fırlatılır."""
    pass


class InvalidPersonalDataError(KVKKError):
    """Eksik veya hatalı kişisel veri girişi yapıldığında fırlatılır."""
    pass


class RecordNotFoundError(KVKKError):
    """İşlem yapılmak istenen kayıt bulunamadığında fırlatılır."""
    pass


# --- Veri Modelleri (Entities) ---
@dataclass
class DataCategory:
    id: Optional[int]
    name: str
    retention_seconds: int
    action_type: str  # 'DELETE' veya 'ANONYMIZE'
    description: str
    created_at: Optional[str] = None


@dataclass
class PersonalDataRecord:
    id: Optional[int]
    record_code: str
    category_id: int
    owner_name: str
    sensitive_value: str
    status: str  # 'ACTIVE' veya 'ANONYMIZED'
    created_at: str
    expires_at: str
    category_name: Optional[str] = None
    action_type: Optional[str] = None


@dataclass
class DeletionLog:
    id: Optional[int]
    record_code: str
    category_name: str
    action_taken: str
    reason: str
    executed_by: str
    deleted_at: str