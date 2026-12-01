import csv
import io
import json
import urllib.request
from datetime import datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, flash, Response
from config import Config
from database.db_manager import DatabaseManager
from services.retention_service import RetentionService
from models.entities import KVKKError

app = Flask(__name__)
app.config.from_object(Config)

db_manager = DatabaseManager()
db_manager.initialize_database()
retention_service = RetentionService(db_manager)

simulated_offset_seconds = 0


def get_current_system_time() -> datetime:
    return datetime.now() + timedelta(seconds=simulated_offset_seconds)


@app.template_filter("humanize_duration")
def humanize_duration(seconds: int) -> str:
    """Saniye cinsinden süreyi okunaklı Yıl / Gün / Saat / Dakika / Saniye formatına çevirir."""
    if seconds <= 0:
        return "0 sn"
    if seconds % 31536000 == 0:
        return f"{seconds // 31536000} yıl"
    if seconds % 86400 == 0:
        return f"{seconds // 86400} gün"
    if seconds % 3600 == 0:
        return f"{seconds // 3600} saat"
    if seconds % 60 == 0:
        return f"{seconds // 60} dakika"

    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days > 0:
        parts.append(f"{days} gün")
    if hours > 0:
        parts.append(f"{hours} sa")
    if minutes > 0:
        parts.append(f"{minutes} dk")
    if secs > 0:
        parts.append(f"{secs} sn")
    return " ".join(parts)


@app.route("/", methods=["GET"])
def index():
    current_time = get_current_system_time()
    stats = retention_service.get_dashboard_stats()
    categories = retention_service.get_all_categories()
    records = retention_service.get_all_records(reference_time=current_time)
    logs = retention_service.get_deletion_logs()

    return render_template(
        "index.html",
        stats=stats,
        categories=categories,
        records=records,
        logs=logs,
        current_time=current_time.strftime("%Y-%m-%d %H:%M:%S"),
        offset_seconds=simulated_offset_seconds,
    )


@app.route("/categories/add", methods=["POST"])
def add_category():
    try:
        name = request.form.get("name", "")
        duration_value = int(request.form.get("duration_value", 0))
        duration_unit = request.form.get("duration_unit", "seconds")
        action_type = request.form.get("action_type", "DELETE")
        description = request.form.get("description", "")

        unit_multipliers = {
            "seconds": 1,
            "minutes": 60,
            "hours": 3600,
            "days": 86400,
            "years": 31536000,
        }
        retention_seconds = duration_value * unit_multipliers.get(duration_unit, 1)

        retention_service.create_category(name, retention_seconds, action_type, description)
        flash(f"'{name}' veri sınıfı ve politikası oluşturuldu.", "success")
    except ValueError:
        flash("Saklama süresi geçerli bir tam sayı olmalıdır.", "danger")
    except KVKKError as err:
        flash(f"Politika Hatası: {err}", "danger")

    return redirect(url_for("index"))


@app.route("/categories/delete/<int:category_id>", methods=["POST"])
def delete_category(category_id: int):
    try:
        deleted_name = retention_service.delete_category(category_id)
        flash(f"'{deleted_name}' politikası sistemden kaldırıldı.", "warning")
    except KVKKError as err:
        flash(str(err), "danger")

    return redirect(url_for("index"))


@app.route("/records/add", methods=["POST"])
def add_record():
    try:
        category_id = int(request.form.get("category_id", 0))
        owner_name = request.form.get("owner_name", "")
        sensitive_value = request.form.get("sensitive_value", "")

        current_time = get_current_system_time()
        record_code = retention_service.add_personal_record(
            category_id=category_id,
            owner_name=owner_name,
            sensitive_value=sensitive_value,
            created_at=current_time,
        )
        flash(f"Kişisel veri kaydedildi ({record_code}).", "success")
    except ValueError:
        flash("Geçerli bir veri sınıfı seçilmelidir.", "danger")
    except KVKKError as err:
        flash(f"Veri Kayıt Hatası: {err}", "danger")

    return redirect(url_for("index"))


@app.route("/records/import-api", methods=["POST"])
def import_records_from_api():
    """Dış sistem (REST API) entegrasyonunu simüle ederek seçilen veri sınıfına otomatik kayıt çeker."""
    try:
        category_id = int(request.form.get("category_id", 0))
        count = int(request.form.get("count", 3))
        count = max(1, min(count, 10))
    except ValueError:
        flash("Geçerli bir veri sınıfı seçilmelidir.", "danger")
        return redirect(url_for("index"))

    fetched_users = []
    source_label = "Harici API"
    try:
        url = f"https://randomuser.me/api/?results={count}&inc=name,email"
        req = urllib.request.Request(url, headers={"User-Agent": "KVKK-Guard/1.0"})
        with urllib.request.urlopen(req, timeout=4) as response:
            payload = json.loads(response.read().decode("utf-8"))
            for item in payload.get("results", []):
                full_name = f"{item['name']['first']} {item['name']['last']}"
                email = item["email"]
                fetched_users.append((full_name, email))
    except Exception:
        source_label = "CRM Simülasyon Akışı"
        fallback_pool = [
            ("Zeynep Arslan", "zeynep.arslan@ornek.com"),
            ("Burak Çelik", "05324567890"),
            ("Selin Yıldız", "selin.yildiz@ornek.com"),
            ("Emre Şahin", "05419876543"),
            ("Deniz Aydın", "deniz.aydin@ornek.com"),
        ]
        fetched_users = fallback_pool[:count]

    current_time = get_current_system_time()
    added_count = 0
    try:
        for owner_name, sensitive_value in fetched_users:
            retention_service.add_personal_record(
                category_id=category_id,
                owner_name=owner_name,
                sensitive_value=sensitive_value,
                created_at=current_time,
            )
            added_count += 1
        flash(f"{source_label} üzerinden {added_count} kayıt otomatik aktarıldı.", "success")
    except KVKKError as err:
        flash(f"API Aktarım Hatası: {err}", "danger")

    return redirect(url_for("index"))


@app.route("/policies/run", methods=["POST"])
def run_policies():
    current_time = get_current_system_time()
    summary = retention_service.run_retention_policies(reference_time=current_time)

    if summary["processed_total"] == 0:
        flash("Saklama süresi dolmuş aktif kayıt bulunamadı.", "info")
    else:
        flash(
            f"Otomatik İmha: {summary['deleted']} silindi, {summary['anonymized']} anonimleştirildi.",
            "warning",
        )
    return redirect(url_for("index"))


@app.route("/records/delete/<int:record_id>", methods=["POST"])
def delete_record_manual(record_id: int):
    try:
        current_time = get_current_system_time()
        was_expired = retention_service.delete_record_on_request(record_id, reference_time=current_time)
        if was_expired:
            flash("Süresi dolmuş kayıt saklama politikası kapsamında imha edildi.", "warning")
        else:
            flash("KVKK Madde 7 kapsamında kayıt derhal imha edildi.", "warning")
    except KVKKError as err:
        flash(f"İmha Hatası: {err}", "danger")

    return redirect(url_for("index"))


@app.route("/simulate/time", methods=["POST"])
def simulate_time():
    global simulated_offset_seconds
    action = request.form.get("action", "")

    if action == "reset":
        simulated_offset_seconds = 0
        flash("Sistem saati gerçek zamana sıfırlandı.", "info")
    else:
        try:
            add_seconds = int(request.form.get("seconds", 0))
            simulated_offset_seconds += add_seconds
            flash(f"Sistem saati {humanize_duration(add_seconds)} ileri alındı.", "info")
        except ValueError:
            flash("Geçersiz zaman simülasyonu değeri.", "danger")

    return redirect(url_for("index"))


@app.route("/logs/export", methods=["GET"])
def export_logs_csv():
    logs = retention_service.get_deletion_logs()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Log ID", "Kayit Referans Kodu", "Veri Sinifi", "Imha Yontemi", "Gerekce", "Tetikleyen", "Imha Tarihi"])

    for log in logs:
        writer.writerow([
            log.id,
            log.record_code,
            log.category_name,
            log.action_taken,
            log.reason,
            log.executed_by,
            log.deleted_at,
        ])

    csv_content = "\ufeff" + output.getvalue()
    return Response(
        csv_content,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=kvkk_imha_denetim_kayitlari.csv"},
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)