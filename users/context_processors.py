from django.utils import timezone
from .models import Profile

def institution_context(request):
    profile = Profile.get_active(getattr(request, "user", None))
    name = profile.institution_name if profile else "Instituția"
    return {
        "institution_profile": profile,
        "institution_name": name,
        "registry_owner": name,
        "current_year": timezone.localdate().year,
    }