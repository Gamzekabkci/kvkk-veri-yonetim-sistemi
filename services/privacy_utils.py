import uuid
import hashlib


def generate_record_code() -> str:
    """Kişisel veri içermeyen benzersiz denetim referans kodu üretir."""
    short_hex = uuid.uuid4().hex[:8].upper()
    return f"KVK-{short_hex}"


def mask_name(full_name: str) -> str:
    """Ad soyad bilgisini Privacy by Design gereği maskeler (Örn: Gamze Kabakcı -> Ga*** Ka*****)."""
    if not full_name or full_name == "ANONİM_KULLANICI":
        return "ANONİM_KULLANICI"
    parts = full_name.strip().split()
    masked_parts = []
    for part in parts:
        if len(part) <= 2:
            masked_parts.append(part[0] + "*")
        else:
            masked_parts.append(part[:2] + "*" * (len(part) - 2))
    return " ".join(masked_parts)


def mask_sensitive_value(value: str) -> str:
    """T.C., telefon veya e-posta gibi hassas değerleri maskeler."""
    if not value or value.startswith("ANON-"):
        return value
    clean = value.strip()
    if "@" in clean:
        local, domain = clean.split("@", 1)
        masked_local = local[:2] + "***" if len(local) > 2 else local[0] + "***"
        return f"{masked_local}@{domain}"
    if len(clean) <= 4:
        return "*" * len(clean)
    return f"{clean[:3]}{'*' * (len(clean) - 5)}{clean[-2:]}"


def anonymize_value(value: str) -> str:
    """Geri döndürülemez tek yönlü SHA-256 özet (hash) ile veriyi anonimleştirir."""
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12].upper()
    return f"ANON-{digest}"