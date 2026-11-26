from django.conf import settings
from django.db import models


class RegistryReport(models.Model):
    REPORT_TYPE_CHOICES = [
        ('REGISTRY_EXTRACT', 'Extras Registru Intrare-Ieșire'),
        ('CATEGORY_SUMMARY', 'Situație pe Categorii'),
        ('AUDIT_TRAIL', 'Raport Jurnal Audit'),
    ]

    title = models.CharField(max_length=255, verbose_name="Titlu Raport")
    report_type = models.CharField(
        max_length=30,
        choices=REPORT_TYPE_CHOICES,
        default='REGISTRY_EXTRACT',
        verbose_name="Tip Raport",
    )
    reg_year = models.PositiveIntegerField(verbose_name="An Registru")
    date_from = models.DateField(null=True, blank=True, verbose_name="De la data")
    date_to = models.DateField(null=True, blank=True, verbose_name="Până la data")
    category = models.ForeignKey(
        'categories.DocCategory',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Categorie Filtrată",
    )
    doc_flow = models.CharField(
        max_length=10,
        blank=True,
        choices=[('', 'Toate (Intrare + Ieșire)'), ('IN', 'Intrare'), ('OUT', 'Ieșire')],
        verbose_name="Flux Documente",
    )
    total_records = models.PositiveIntegerField(default=0, verbose_name="Total Înregistrări")
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='generated_reports',
        verbose_name="Generat de",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Data Generării")

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Raport Registru"
        verbose_name_plural = "Rapoarte Registru"

    def __str__(self):
        return f"{self.title} ({self.reg_year}) - {self.created_at.strftime('%d.%m.%Y')}"