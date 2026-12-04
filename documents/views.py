from typing import Any
from difflib import SequenceMatcher
from django.db import transaction
from django.db.models import Q, Count, Max
from django.utils import timezone
from django.shortcuts import render, redirect
from django.core.paginator import Paginator
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import DeleteView, ListView, CreateView, DetailView, TemplateView, UpdateView
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin

from audit.models import DocumentAuditLog
from registry_main import settings
from .models import Document
from audit.models import DocumentAuditLog
from categories.models import DocCategory
from django.contrib import messages
from documents.mixins import ApprovedRequiredMixin
from .forms import DocumentForm

def get_user_initials(user):
    """
    Extracts uppercase initials from user's full name.
    """
    full_name = f"{user.last_name} {user.first_name}".strip()
    if not full_name and hasattr(user, "get_full_name"):
        full_name = user.get_full_name()
    elif not full_name:
        full_name = 'DIR'

    words = full_name.split()
    initials = "".join(word[0].upper() for word in words)
    return initials

def analyze_document_duplicates(documents):
    """
    Takes a list or queryset of documents, checks for sender conflicts 
    and description similarities, attaches flags, and returns total flagged count.
    """
    docs_list = list(documents)
    
    # 1. Find sender number + date duplicates
    sender_counts = {}
    for doc in docs_list:
        if doc.sender_reg_nr:
            s_num = str(doc.sender_reg_nr).strip().lower()
            s_date = doc.sender_reg_date.date() if hasattr(doc.sender_reg_date, 'date') else doc.sender_reg_date
            key = (s_num, s_date)
            sender_counts[key] = sender_counts.get(key, 0) + 1

    # 2. Analyze descriptions for high similarity (> 85% match)
    similar_pairs = set()
    for i, doc1 in enumerate(docs_list):
        for doc2 in docs_list[i+1:]:
            if doc1.description and doc2.description:
                similarity = SequenceMatcher(None, doc1.description.lower(), doc2.description.lower()).ratio()
                if similarity > 0.85:
                    similar_pairs.add(doc1.pk)
                    similar_pairs.add(doc2.pk)

    # 3. Attach flags and count total unique documents with warnings
    flagged_documents_count = 0
    for doc in docs_list:
        doc.has_sender_conflict = False
        if doc.sender_reg_nr:
            s_num = str(doc.sender_reg_nr).strip().lower()
            s_date = doc.sender_reg_date.date() if hasattr(doc.sender_reg_date, 'date') else doc.sender_reg_date
            key = (s_num, s_date)
            if sender_counts.get(key, 0) > 1:
                doc.has_sender_conflict = True
        
        doc.has_similar_desc = doc.pk in similar_pairs

        if doc.has_sender_conflict or doc.has_similar_desc:
            flagged_documents_count += 1

    return docs_list, flagged_documents_count


class AdminStaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    def test_func(self):
        request = getattr(self, "request", None)
        user = getattr(request, "user", None) if request else None
        return bool(
            getattr(user, "is_authenticated", False)
            and getattr(user, "is_staff", False)
        )

class DocumentListView(ApprovedRequiredMixin, ListView):
    model = Document
    template_name = 'documents/doc_list.html'
    context_object_name = 'documents'
    paginate_by = 20

    def get_queryset(self):
        # sort by registration year and number in descending order
        return super().get_queryset().order_by('reg_year', '-timestamp', '-reg_number')

    def get_context_data(self, **kwargs):
        all_docs = self.get_queryset()
        annotated_docs, _ = analyze_document_duplicates(all_docs)

        paginator = Paginator(annotated_docs, self.paginate_by)
        page_number = self.request.GET.get('page')
        page_obj = paginator.get_page(page_number)

        context = super().get_context_data(**kwargs)

        context['documents'] = page_obj
        context['page_obj'] = page_obj
        context['is_paginated'] = page_obj.has_other_pages()
        context['active_page'] = 'document_list'
        return context
        

class Dashboard(ApprovedRequiredMixin, TemplateView):
    template_name = 'documents/dashboard.html'

    def get_context_data(self, **kwargs):
            context = super().get_context_data(**kwargs)
            context['doc_count'] = Document.objects.all().order_by("-timestamp").count()
            context['logs'] = DocumentAuditLog.objects.all().order_by("-timestamp")[:5]

            now = timezone.now()
            current_month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            # Calculate previous month's start date
            if current_month_start.month == 1:
                prev_month_start = current_month_start.replace(year=current_month_start.year - 1, month=12)
            else:
                prev_month_start = current_month_start.replace(month=current_month_start.month - 1)

            stats = Document.objects.aggregate(
                doc_count=Count('id'),
                curr_year_count=Count('id', filter=Q(timestamp__year=now.year)),
                prev_year_count=Count('id', filter=Q(timestamp__year=now.year - 1)),
                curr_month_count=Count('id', filter=Q(timestamp__gte=current_month_start)),
                prev_month_count=Count('id', filter=Q(timestamp__gte=prev_month_start, timestamp__lt=current_month_start)),
                incoming_count=Count('id', filter=Q(doc_type='IN')),
                outgoing_count=Count('id', filter=Q(doc_type='OUT')),
                doc_types=Count('doc_type', distinct=True),
            )
            context.update(stats)

            curr_m = stats['curr_month_count']
            prev_m = stats['prev_month_count']

            if prev_m > 0:
                context['monthly_growth'] = round(((curr_m - prev_m) / prev_m) * 100, 1)
            else:
                context['monthly_growth'] = 100 if curr_m > 0 else 0

            curr_y = stats['curr_year_count']
            prev_y = stats['prev_year_count']

            if prev_y > 0:
                context['yearly_growth'] = round(((curr_y - prev_y) / prev_y) * 100, 1)
            else:
                context['yearly_growth'] = 100 if curr_y > 0 else 0

            _, duplicate_count = analyze_document_duplicates(Document.objects.all())
            context['duplicate_count'] = duplicate_count
            # aggregate category statistics
            total_docs = stats['doc_count']
            categories = DocCategory.objects.annotate(doc_count=Count('document'))
            category_stats = []
            for category in categories:
                percentage = (category.doc_count / total_docs * 100) if total_docs > 0 else 0
                category_stats.append({
                    'name': category.name,
                    'doc_count': category.doc_count,
                    'percentage': round(percentage, 1),
                    'is_active': category.is_active
                })
            
            context['category_stats'] = sorted(category_stats, key=lambda x: x['doc_count'], reverse=True)
            context['active_page'] = 'dashboard'
            context['recent_documents'] = Document.objects.select_related('category').order_by('-timestamp', '-id')[:5]
            return context


class DocumentUploadView(ApprovedRequiredMixin, CreateView):
    model = Document
    template_name = 'documents/document_upload.html'
    success_url = '/'
    form_class = DocumentForm

    def form_valid(self, form):
        with transaction.atomic():
            doc = form.instance

            reg_year = doc.reg_year or (
                doc.timestamp.year if doc.timestamp else timezone.localdate().year
                )
            doc.reg_year = reg_year

            if not doc.reg_number:
                last_reg = (
                    Document.objects.select_for_update()
                    .filter(reg_year=reg_year)
                    .aggregate(max_num=Max('reg_number'))['max_num']
                )
                print(f"Ultimul număr de înregistrare pentru anul {reg_year}: {last_reg}")
                doc.reg_number = (last_reg or 0) + 1
                
            response = super().form_valid(form)
        print("Formularul este valid! Se salvează documentul...")
        DocumentAuditLog.objects.create(
            user=self.request.user,
            action='CREATE',
            document_reg_number=str(self.object.reg_number),
            document_description=self.object.description,
            details=f"Documentul a fost înregistrat în categoria {self.object.category.name if self.object.category else 'N/A'}."
        )
        return response

    def form_invalid(self, form):
        print("Câmpuri completate incorect sau lipsă:", form.errors)
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['categories'] = DocCategory.objects.filter(is_active=True).order_by('name')
        context['institution_name'] = getattr(settings, 'INSTITUTION_NAME', '-')
        return context

    def get_initial(self):
        initial = super().get_initial()
        next_nr = Document.objects.all().count() + 1
        today_str = timezone.now().strftime("%Y-%m-%d")
        initial['reg_number'] = next_nr
        initial['timestamp'] = today_str
        return initial


class DocumentUpdateView(ApprovedRequiredMixin, UpdateView):
    template_name = 'management/document_update.html'
    model = Document
    form_class = DocumentForm
    success_url = reverse_lazy('document_management')
    
    def get_context_data(self, **kwargs):
            context = super().get_context_data(**kwargs)
            context['active_page'] = 'document_management'
            return context

    def form_valid(self, form):
        response = super().form_valid(form)
        DocumentAuditLog.objects.create(
            user=self.request.user,
            action='UPDATE',
            document_reg_number=str(self.object.reg_number),
            document_description=self.object.description,
            details=f"Documentul cu ID-ul {self.object.pk} a fost actualizat."
        )
        return response


class DocumentDetailView(ApprovedRequiredMixin):
    template_name = 'management/document_detail.html'
    model = Document

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        document_id = self.kwargs.get('pk')
        context['active_page'] = 'documents_management'
        context['document'] = Document.objects.get(pk=document_id)
        return context


class SecureCategoryDeleteView(ApprovedRequiredMixin, DeleteView):
    template_name = 'management/category_delete.html'
    model = DocCategory
    success_url = reverse_lazy('category_management')

    def get_success_url(self):
        return str(self.success_url) if self.success_url else '/'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_page'] = 'category_management'
        context['categories'] = self.object
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        password = request.POST.get('admin_password') or ""

        if request.user.is_staff and request.user.check_password(password):
            DocumentAuditLog.objects.create(
                user=request.user,
                action='DELETE',
                document_reg_number=getattr(self.object, 'reg_number', ''),
                document_description=getattr(self.object, 'description', ''),
                details=f"Documentul cu numărul {getattr(self.object, 'reg_number', '')} a fost șters definitiv."
            )
            self.object.delete()
            messages.success(request, "Categoria a fost ștearsă cu succes.")
            return redirect(self.get_success_url())
        else:
            messages.error(request, "Parola introdusă este incorectă. Categoria nu a fost ștearsă.")
            return self.render_to_response(self.get_context_data(object=self.object))


class DocumentManagementView(ApprovedRequiredMixin, ListView):
    template_name = 'management/documents_management.html'

    def get_queryset(self):
        return Document.objects.all().order_by("-timestamp")


    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['documents'] = self.get_queryset()
        context['active_page'] = 'document_management'
        return context


class SecureDocumentDeleteView(AdminStaffRequiredMixin, DeleteView):
    template_name = 'management/document_delete.html'
    model = Document
    success_url = reverse_lazy('document_management')

    def get_success_url(self):
        return str(self.success_url) if self.success_url else '/'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        document_id = self.kwargs.get('pk')
        context['active_page'] = 'documents_management'
        context['document'] = Document.objects.get(pk=document_id)
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object() # 
        password = request.POST.get('admin_password') or ""

        if request.user.is_staff and request.user.check_password(password):
            DocumentAuditLog.objects.create(
                user=request.user,
                action='DELETE',
                document_reg_number=getattr(self.object, 'reg_number', ''),
                document_description=getattr(self.object, 'description', ''),
                details=f"Documentul cu numărul {getattr(self.object, 'reg_number', '')} a fost șters definitiv."
                )
            self.object.delete()
            messages.success(request, "Documentul a fost șters cu succes.")
            return redirect(self.get_success_url())
        else:
            messages.error(request, "Parola introdusă este incorectă. Documentul nu a fost șters.")
            return self.render_to_response(self.get_context_data(object=self.object))


class OutgoingLetterCreateView(CreateView):
    model = Document
    fields = ['sender', 'description']
    template_name = 'documents/outgoing_letter_form.html'

    def form_valid(self, form):
        user = self.request.user
        initials = get_user_initials(user)
        
        # Calculate next registration sequence number (e.g., 104)
        next_seq = Document.objects.filter(doc_type='OUT').count() + 1
        today_str = timezone.now().strftime('%d.%m.%Y')
        
        # Format: 104 / NIC / 30.10.2026
        form.instance.internal_ref_number = f"{next_seq} / {initials} / {today_str}"
        form.instance.doc_type = 'OUT'
        form.instance.created_by = user
        
        return super().form_valid(form)