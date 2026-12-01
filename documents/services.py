from django.db import transaction
from django.utils import timezone

from audit.models import DocumentAuditLog
from categories.models import DocCategory
from .models import Document
from users.models import Profile

def auto_register_document(
    *,
    user,
    doc_type="OUT",
    sender_name=None,
    recipient="",
    subject="",
    description="",
    category=None,
    category_name="Documente Generate / Diverse",
    reg_date=None,
    audit_note=None,
    extra_fields=None,
):
    """
    Atomically assigns the next sequential reg_number for reg_date.year,
    creates a Document record, and writes a DocumentAuditLog entry.
    """
    effective_date = reg_date or timezone.localdate()
    reg_year = effective_date.year

    profile = Profile.get_active(user)
    owner_name = profile.institution_name if profile else "Instituția"

    # For OUT documents, the institution itself is always the emitter
    resolved_sender = owner_name if doc_type == "OUT" else (sender_name or "")

    resolved_category = category
    if resolved_category is None:
        resolved_category, _ = DocCategory.objects.get_or_create(
            name=category_name,
            defaults={"description": f"Categorie creată automat pentru {category_name.lower()}"},
        )

    defaults_map = {
        "doc_type": doc_type,
        "sender_name": resolved_sender,
        "recipient": recipient,
        "title": subject,
        "description": description or subject,
        "category": resolved_category,
        "created_by": user,
    }
    if extra_fields:
        defaults_map.update(extra_fields)

    with transaction.atomic():
        last_doc = (
            Document.objects.select_for_update()
            .filter(reg_year=reg_year)
            .order_by("-reg_number")
            .first()
        )
        next_number = (last_doc.reg_number + 1) if last_doc else 1

        # Filter to actual Document model fields so callers don't crash on optional fields
        model_field_names = {f.name for f in Document._meta.get_fields() if getattr(f, "concrete", False)}
        payload = {
            "reg_number": next_number,
            "reg_year": reg_year,
            "reg_date": effective_date,
            **{k: v for k, v in defaults_map.items() if k in model_field_names},
        }

        document = Document.objects.create(**payload)

        note = audit_note or (
            f"Înregistrare automată cu nr. {next_number}/{effective_date.strftime('%d.%m.%Y')} "
            f"({document.get_doc_type_display() if hasattr(document, 'get_doc_type_display') else doc_type})."
        )
        DocumentAuditLog.objects.create(
            document=document,
            user=user,
            action="CREATE",
            details=note,
        )

    return document