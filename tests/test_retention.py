import pytest
from datetime import datetime, timedelta
from database.db_manager import DatabaseManager
from services.retention_service import RetentionService
from services.privacy_utils import mask_name, mask_sensitive_value, anonymize_value
from models.entities import (
    InvalidRetentionPolicyError,
    InvalidPersonalDataError,
    RecordNotFoundError,
)
from app import app


@pytest.fixture
def service(tmp_path):
    """Her test için izole, temiz bir geçici SQLite veritabanı hazırlar."""
    test_db_path = str(tmp_path / "test_kvkk.db")
    db = DatabaseManager(db_path=test_db_path)
    db.initialize_database()
    return RetentionService(db)


def test_create_valid_category(service):
    initial_count = len(service.get_all_categories())
    new_id = service.create_category("Biyometrik Veri", 600, "DELETE", "Turnike geçiş verisi")
    assert new_id > 0
    assert len(service.get_all_categories()) == initial_count + 1


def test_create_invalid_category_raises_exception(service):
    with pytest.raises(InvalidRetentionPolicyError):
        service.create_category("Hatalı Politika", -10, "DELETE")

    with pytest.raises(InvalidRetentionPolicyError):
        service.create_category("", 60, "DELETE")

    with pytest.raises(InvalidRetentionPolicyError):
        service.create_category("Yanlış Aksiyon", 60, "INVALID_ACTION")

    # Aynı isimle ikinci kategori eklenememeli
    service.create_category("Tekil Kategori", 60, "DELETE")
    with pytest.raises(InvalidRetentionPolicyError):
        service.create_category("Tekil Kategori", 120, "DELETE")


def test_privacy_by_design_masking():
    assert mask_name("Gamze Kabakcı") == "Ga*** Ka*****"
    assert mask_sensitive_value("5551234567") == "555*****67"
    assert mask_sensitive_value("ornek@mail.com") == "or***@mail.com"
    assert anonymize_value("12345678901").startswith("ANON-")


def test_add_invalid_personal_record_raises_exception(service):
    with pytest.raises(InvalidPersonalDataError):
        service.add_personal_record(category_id=1, owner_name="", sensitive_value="5551112233")

    with pytest.raises(InvalidPersonalDataError):
        service.add_personal_record(category_id=1, owner_name="12345", sensitive_value="5551112233")

    with pytest.raises(InvalidPersonalDataError):
        service.add_personal_record(category_id=1, owner_name="Ali Veli", sensitive_value="gecersiz-veri")

    with pytest.raises(RecordNotFoundError):
        service.add_personal_record(category_id=9999, owner_name="Ali Veli", sensitive_value="5551112233")


def test_auto_permanent_delete_on_expiration(service):
    cat_id = service.create_category("Kısa Süreli Log", 30, "DELETE")
    t0 = datetime(2026, 11, 20, 12, 0, 0)
    rec_code = service.add_personal_record(cat_id, "Ahmet Yılmaz", "5559876543", created_at=t0)

    # 10 saniye sonra henüz süresi dolmamış olmalı
    summary_early = service.run_retention_policies(reference_time=t0 + timedelta(seconds=10))
    assert summary_early["processed_total"] == 0
    assert len(service.get_all_records(reference_time=t0 + timedelta(seconds=10))) == 1

    # 35 saniye sonra süresi dolmuş ve kalıcı silinmiş olmalı
    summary_expired = service.run_retention_policies(reference_time=t0 + timedelta(seconds=35))
    assert summary_expired["deleted"] == 1
    assert len(service.get_all_records(reference_time=t0 + timedelta(seconds=35))) == 0

    # Silme logu oluşmalı ve kişisel veri içermemeli
    logs = service.get_deletion_logs()
    assert len(logs) == 1
    assert logs[0].record_code == rec_code
    assert logs[0].action_taken == "PERMANENT_DELETE"
    assert logs[0].reason == "RETENTION_EXPIRED"


def test_auto_anonymize_on_expiration(service):
    cat_id = service.create_category("Sipariş Arşivi", 60, "ANONYMIZE")
    t0 = datetime(2026, 11, 20, 12, 0, 0)
    service.add_personal_record(cat_id, "Ayşe Demir", "ayse@ornek.com", created_at=t0)

    summary = service.run_retention_policies(reference_time=t0 + timedelta(seconds=65))
    assert summary["anonymized"] == 1

    records = service.get_all_records(reference_time=t0 + timedelta(seconds=65))
    assert len(records) == 1
    assert records[0]["status"] == "ANONYMIZED"
    assert records[0]["owner_name"] == "ANONİM_KULLANICI"
    assert records[0]["sensitive_value"].startswith("ANON-")


def test_manual_deletion_article_7(service):
    rec_code = service.add_personal_record(1, "Mehmet Kaya", "12345678901")
    records = service.get_all_records()
    rec_id = records[0]["id"]

    service.delete_record_on_request(rec_id)
    assert len(service.get_all_records()) == 0

    logs = service.get_deletion_logs()
    assert logs[0].record_code == rec_code
    assert logs[0].reason == "USER_REQUEST_ART7"
    assert logs[0].executed_by == "ADMIN_MANUAL"

    with pytest.raises(RecordNotFoundError):
        service.delete_record_on_request(rec_id)

def test_import_records_from_api_endpoint(monkeypatch):
    """Harici API veri aktarım rotasının seçilen kategoriye maskeli kayıt eklediğini doğrular."""
    def mock_urlopen(*args, **kwargs):
        raise OSError("Offline test ortamı")

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen)

    client = app.test_client()
    categories = retention_service_for_test().get_all_categories() if "retention_service_for_test" in globals() else None

    with app.app_context():
        from app import retention_service
        cats = retention_service.get_all_categories()
        target_cat_id = cats[0].id
        before_count = len(retention_service.get_all_records())

        response = client.post(
            "/records/import-api",
            data={"category_id": target_cat_id, "count": 2},
            follow_redirects=True,
        )
        assert response.status_code == 200
        after_records = retention_service.get_all_records()
        assert len(after_records) == before_count + 2


def test_expired_record_manual_delete_logs_as_retention_expired(tmp_path):
    """Süresi zaten dolmuş bir kayıt tekil butonla silinse dahi loga RETENTION_EXPIRED yazılmalıdır."""
    from datetime import datetime, timedelta
    from database.db_manager import DatabaseManager
    from services.retention_service import RetentionService

    db = DatabaseManager(str(tmp_path / "test_expired_manual.db"))
    db.initialize_database()
    service = RetentionService(db)

    cat_id = service.create_category("Kısa Süreli Log", 10, "DELETE", "Test")
    past_time = datetime.now() - timedelta(seconds=30)
    service.add_personal_record(cat_id, "Caner Demir", "05321112233", created_at=past_time)

    rec_id = service.get_all_records()[0]["id"]
    was_expired = service.delete_record_on_request(rec_id, reference_time=datetime.now())

    assert was_expired is True
    logs = service.get_deletion_logs()
    assert logs[0].reason == "RETENTION_EXPIRED"
    assert logs[0].executed_by == "SYSTEM_SCHEDULER"