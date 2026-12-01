from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Profile

@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_user_profile(sender, instance, created, **kwargs):
    if not created:
        return
    # this will reuse institution name if exists, else wil use "Institutia"
    existing = Profile.objects.order_by("id").first()
    default_name = existing.institution_name if existing else "Instituția"

    Profile.objects.get_or_create(
        owner=instance,
        defaults={"institution_name": default_name},
    )