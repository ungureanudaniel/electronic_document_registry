from django.urls import path
from .views import (
    ExportRegistryCSVView,
    GenerateRegistryReportView,
    PrintableRegistryReportView,
    ReportDashboardView,
)

urlpatterns = [
    path('', ReportDashboardView.as_view(), name='report_dashboard'),
    path('generate/', GenerateRegistryReportView.as_view(), name='report_generate'),
    path('<int:pk>/print/', PrintableRegistryReportView.as_view(), name='report_print'),
    path('<int:pk>/export-csv/', ExportRegistryCSVView.as_view(), name='report_export_csv'),
]