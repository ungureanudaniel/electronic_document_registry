import csv
from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, ListView
from documents.mixins import ApprovedRequiredMixin
from documents.models import DocCategory, Document
from audit.models import DocumentAuditLog
from registry_main import settings
from .models import RegistryReport


class ReportDashboardView(ApprovedRequiredMixin, ListView):
    model = RegistryReport
    template_name = 'report_dashboard.html'
    context_object_name = 'reports'
    paginate_by = 15

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        current_year = timezone.localdate().year
        raw_year = self.request.GET.get('reg_year')
        try:
            selected_year = int(raw_year) if raw_year else current_year 
        except (TypeError, ValueError):
            selected_year = current_year

        doc_qs = Document.objects.filter(reg_year__year=selected_year)

        year_stats = doc_qs.aggregate(
            total=Count('id'),
            incoming=Count('id', filter=Q(doc_type='IN')),
            outgoing=Count('id', filter=Q(doc_type='OUT')),
        )

        context.update({
            'active_page': 'reports',
            'selected_year': selected_year,
            'available_years': [selected_year],
            'categories': DocCategory.objects.filter(is_active=True).order_by('name'),
            'year_stats': year_stats,
        })
        return context


class GenerateRegistryReportView(ApprovedRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        current_year = timezone.localdate().year
        raw_year = self.request.GET.get('reg_year')
        try:
            selected_year = int(raw_year) if raw_year else current_year 
        except (TypeError, ValueError):
            selected_year = current_year

        report_type = request.POST.get('report_type', 'REGISTRY_EXTRACT')
        doc_flow = request.POST.get('doc_flow', '')
        category_id = request.POST.get('category') or None
        date_from = request.POST.get('date_from') or None
        date_to = request.POST.get('date_to') or None
        custom_title = request.POST.get('title', '').strip()

        qs = Document.objects.filter(reg_year__year=selected_year)

        if doc_flow in ('IN', 'OUT'):
            qs = qs.filter(doc_type=doc_flow)
        if category_id:
            qs = qs.filter(category_id=category_id)
        if date_from:
            qs = qs.filter(timestamp__gte=date_from)
        if date_to:
            qs = qs.filter(timestamp__lte=date_to)

        category_obj = (
            DocCategory.objects.filter(pk=category_id).first() if category_id else None
        )
        default_title = f"Registru Intrare-Ieșire {selected_year}"
        if doc_flow == 'IN':
            default_title += " (Intrări)"
        elif doc_flow == 'OUT':
            default_title += " (Ieșiri)"

        report = RegistryReport.objects.create(
            title=custom_title or default_title,
            report_type=report_type,
            reg_year=selected_year,
            date_from=date_from,
            date_to=date_to,
            category=category_obj,
            doc_flow=doc_flow,
            total_records=qs.count(),
            generated_by=request.user,
        )

        DocumentAuditLog.objects.create(
            user=request.user,
            action='CREATE',
            document_reg_number=f"{report.pk}",
            document_description=report.title,
            details=f"Raport generat ({report.total_records} înregistrări) pentru anul {selected_year}.",
        )

        messages.success(request, f"Raportul '{report.title}' a fost generat.")
        return redirect('report_print', pk=report.pk)


class PrintableRegistryReportView(ApprovedRequiredMixin, DetailView):
    model = RegistryReport
    template_name = 'report_print.html'
    context_object_name = 'report'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        report = self.object

        # Chronological ascending order matches official Romanian paper registers
        documents = Document.objects.filter(reg_year__year=report.reg_year).select_related(
            'category', 'created_by'
        ).order_by('reg_number')

        if report.doc_flow in ('IN', 'OUT'):
            documents = documents.filter(doc_type=report.doc_flow)
        if report.category:
            documents = documents.filter(category=report.category)
        if report.date_from:
            documents = documents.filter(timestamp__gte=report.date_from)
        if report.date_to:
            documents = documents.filter(timestamp__lte=report.date_to)

        context['documents'] = documents
        context['institution_name'] = getattr(settings, 'INSTITUTION_NAME', '-')
        context['generated_date'] = timezone.localdate()
        return context


class ExportRegistryCSVView(ApprovedRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        report = get_object_or_404(RegistryReport, pk=pk)

        documents = Document.objects.filter(reg_year=report.reg_year).select_related(
            'category'
        ).order_by('reg_number')

        if report.doc_flow in ('IN', 'OUT'):
            documents = documents.filter(doc_type=report.doc_flow)
        if report.category:
            documents = documents.filter(category=report.category)
        if report.date_from:
            documents = documents.filter(timestamp__date__gte=report.date_from)
        if report.date_to:
            documents = documents.filter(timestamp__date__lte=report.date_to)

        response = HttpResponse(content_type='text/csv; charset=utf-8')
        filename = f"registru_{report.reg_year}_{report.pk}.csv"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        # UTF-8 BOM ensures Excel opens Romanian diacritics properly
        response.write('\ufeff')

        writer = csv.writer(response, delimiter=';')
        writer.writerow([
            'Nr. Înreg.',
            'An',
            'Data Înreg.',
            'Tip Flux',
            'Categorie',
            'Nr. Doc. Expeditor',
            'Data Doc. Expeditor',
            'Emitent / Destinatar',
            'Conținut pe scurt',
        ])

        for doc in documents:
            writer.writerow([
                doc.reg_number,
                doc.reg_year,
                doc.timestamp.strftime('%d.%m.%Y') if doc.timestamp else '',
                'Intrare' if doc.doc_type == 'IN' else 'Ieșire',
                doc.category.name if doc.category else '',
                getattr(doc, 'sender_number', '') or '',
                doc.sender_date.strftime('%d.%m.%Y') if getattr(doc, 'sender_date', None) else '',
                getattr(doc, 'sender_name', '') or getattr(doc, 'recipient', '') or '',
                doc.description,
            ])

        return response