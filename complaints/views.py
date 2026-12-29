from datetime import timedelta
from io import BytesIO
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from PIL import Image, ImageOps

from accounts.decorators import admin_required

from . import ai
from .forms import AdminFilterForm, AdminResponseForm, CommentForm, ComplaintForm, MAX_PHOTOS
from .models import AdminResponse, Area, Comment, Complaint, ComplaintPhoto, Support


def _can_view(user, complaint):
    return user.is_platform_admin or complaint.user_id == user.id or complaint.is_public


def _apply_ai(complaint):
    result = ai.analyse(
        complaint.title, complaint.description, exclude_pk=complaint.pk, area=complaint.area
    )
    complaint.ai_category = result["category"]
    complaint.ai_priority = result["priority"]
    complaint.ai_summary = result["summary"]
    complaint.possible_duplicate_of = result["duplicate"]
    return result


def _with_affected(complaints):
    """Add the number of affected residents: the author and everyone with the same problem."""
    return complaints.annotate(affected=Count("supports", distinct=True) + 1)


def _over_limit(queryset, limit):
    return queryset.filter(created_at__gte=timezone.now() - timedelta(hours=1)).count() >= limit


def _save_photos(complaint, photos):
    """Save smaller copies with random names. This also removes the GPS location."""
    for photo in photos:
        photo.seek(0)
        image = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
        image.thumbnail((1600, 1600))
        output = BytesIO()
        image.save(output, "JPEG", quality=82)
        ComplaintPhoto.objects.create(
            complaint=complaint, image=ContentFile(output.getvalue(), name=f"{uuid4().hex}.jpg")
        )


def _most_urgent_first(complaints):
    """Open first, then by priority, then the most affected residents, then the newest."""
    ranks = {"urgent": 0, "high": 1, "medium": 2, "low": 3}
    return complaints.annotate(
        closed=Case(
            When(status__in=[Complaint.Status.RESOLVED, Complaint.Status.REJECTED], then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        ),
        priority_rank=Case(
            *[When(priority=name, then=Value(rank)) for name, rank in ranks.items()],
            default=Value(4),
            output_field=IntegerField(),
        ),
    ).order_by("closed", "priority_rank", "-affected", "-created_at", "-pk")


# ------------------------------------------------------------------ public
def home(request):
    context = {
        "total": Complaint.objects.count(),
        "resolved": Complaint.objects.filter(status=Complaint.Status.RESOLVED).count(),
        "in_review": Complaint.objects.filter(status=Complaint.Status.IN_REVIEW).count(),
        "recent_resolved": Complaint.objects.filter(
            status=Complaint.Status.RESOLVED, is_public=True
        ).select_related("category")[:3],
    }
    return render(request, "home.html", context)


# ------------------------------------------------------------- resident side
@login_required
def user_dashboard(request):
    complaints = request.user.complaints.select_related("category").annotate(
        response_count=Count("responses", distinct=True)
    )
    counts = {
        "total": complaints.count(),
        "open": complaints.filter(
            status__in=[Complaint.Status.SUBMITTED, Complaint.Status.IN_REVIEW]
        ).count(),
        "resolved": complaints.filter(status=Complaint.Status.RESOLVED).count(),
    }
    supported_ids = Support.objects.filter(user=request.user).values("complaint_id")
    supported = _with_affected(
        Complaint.objects.filter(pk__in=supported_ids, is_public=True)
    ).order_by("-created_at")
    return render(
        request,
        "complaints/user_dashboard.html",
        {
            "complaints": complaints,
            "counts": counts,
            "supported": supported.select_related("category", "area"),
        },
    )


@login_required
def community(request):
    qs = (
        Complaint.objects.filter(is_public=True)
        .select_related("category", "user", "area")
        .annotate(comment_count=Count("comments", distinct=True))
        .order_by("-created_at")
    )
    qs = _with_affected(qs)
    page = Paginator(qs, 10).get_page(request.GET.get("page"))
    return render(request, "complaints/community.html", {"page": page})


@login_required
def complaint_create(request):
    if request.method == "POST" and _over_limit(
        request.user.complaints, settings.MAX_COMPLAINTS_PER_HOUR
    ):
        messages.error(request, "You sent many complaints in the last hour. Please try again later.")
        return redirect("user_dashboard")
    form = ComplaintForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        complaint = form.save(commit=False)
        complaint.user = request.user
        result = _apply_ai(complaint)
        complaint.priority = result["priority"]
        complaint.save()
        _save_photos(complaint, form.cleaned_data["photos"])
        messages.success(
            request, f"Complaint submitted. Your reference number is {complaint.reference}."
        )
        return redirect(complaint)
    return render(request, "complaints/form.html", {"form": form, "editing": False})


@login_required
def complaint_edit(request, pk):
    complaint = get_object_or_404(Complaint, pk=pk, user=request.user)
    if not complaint.is_editable_by_owner:
        messages.error(request, "This complaint is already being handled and can no longer be edited.")
        return redirect(complaint)
    form = ComplaintForm(
        request.POST or None,
        request.FILES or None,
        instance=complaint,
        existing_photos=complaint.photos.count(),
    )
    if request.method == "POST" and form.is_valid():
        complaint = form.save(commit=False)
        result = _apply_ai(complaint)
        complaint.priority = result["priority"]
        complaint.save()
        _save_photos(complaint, form.cleaned_data["photos"])
        messages.success(request, "Complaint updated.")
        return redirect(complaint)
    return render(
        request,
        "complaints/form.html",
        {"form": form, "editing": True, "complaint": complaint, "max_photos": MAX_PHOTOS},
    )


@login_required
@require_POST
def complaint_delete(request, pk):
    complaint = get_object_or_404(Complaint, pk=pk, user=request.user)
    if not complaint.is_editable_by_owner:
        raise PermissionDenied
    if complaint.supports.exists():
        messages.error(request, "Other residents have the same problem, so you can't delete this complaint.")
        return redirect(complaint)
    complaint.delete()
    messages.success(request, "Complaint deleted.")
    return redirect("user_dashboard")


@login_required
def complaint_detail(request, pk):
    complaint = get_object_or_404(
        Complaint.objects.select_related(
            "category", "user", "area", "ai_category", "possible_duplicate_of"
        )
        .prefetch_related("photos", "comments__author", "responses__admin"),
        pk=pk,
    )
    if not _can_view(request.user, complaint):
        raise PermissionDenied
    context = {
        "complaint": complaint,
        "affected": complaint.supports.count() + 1,
        "has_supported": complaint.supports.filter(user=request.user).exists(),
        "can_support": _can_support(request.user, complaint),
        "comment_form": CommentForm(),
        "response_form": (
            AdminResponseForm(
                initial={
                    "category": complaint.category_id,
                    "status": complaint.status,
                    "priority": complaint.priority,
                }
            )
            if request.user.is_platform_admin
            else None
        ),
    }
    return render(request, "complaints/detail.html", context)


@login_required
@require_POST
def comment_add(request, pk):
    complaint = get_object_or_404(Complaint, pk=pk)
    if not _can_view(request.user, complaint):
        raise PermissionDenied
    if _over_limit(
        Comment.objects.filter(author=request.user), settings.MAX_COMMENTS_PER_HOUR
    ):
        messages.error(request, "You wrote many comments in the last hour. Please try again later.")
        return redirect(complaint)
    form = CommentForm(request.POST)
    if form.is_valid():
        Comment.objects.create(
            complaint=complaint, author=request.user, text=form.cleaned_data["text"]
        )
        messages.success(request, "Comment added.")
    else:
        messages.error(request, "Comment cannot be empty.")
    return redirect(complaint)


@login_required
@require_POST
def comment_delete(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    if not (request.user.is_platform_admin or comment.author_id == request.user.id):
        raise PermissionDenied
    complaint = comment.complaint
    comment.delete()
    messages.success(request, "Comment deleted.")
    return redirect(complaint)


def _can_support(user, complaint):
    return (
        complaint.is_open
        and complaint.is_public
        and complaint.user_id != user.id
        and not user.is_platform_admin
    )


@login_required
@require_POST
def support_toggle(request, pk):
    """Join or leave an existing complaint. This replaces a second complaint."""
    complaint = get_object_or_404(Complaint, pk=pk)
    if not _can_support(request.user, complaint):
        raise PermissionDenied
    if request.POST.get("action") == "leave":
        Support.objects.filter(complaint=complaint, user=request.user).delete()
        messages.success(request, "You left this complaint.")
    else:
        Support.objects.get_or_create(complaint=complaint, user=request.user)
        messages.success(
            request, f"Added. You can follow {complaint.reference} on your My complaints page."
        )
    return redirect(complaint)


def _requested_area(request):
    value = request.GET.get("area", "")
    return Area.objects.filter(pk=value).first() if value.isdigit() else None


@login_required
def nearby(request):
    """Open complaints in one area, for the complaint form."""
    area = _requested_area(request)
    if area is None or area.name == Area.OTHER:
        return JsonResponse({"total": 0, "items": []})
    complaints = _with_affected(
        Complaint.objects.filter(
            area=area, status__in=[Complaint.Status.SUBMITTED, Complaint.Status.IN_REVIEW]
        ).filter(Q(is_public=True) | Q(user=request.user))
    ).select_related("category", "area")
    exclude = request.GET.get("exclude", "")
    if exclude.isdigit():
        complaints = complaints.exclude(pk=exclude)
    category = request.GET.get("category", "")
    same_category = Case(
        When(category_id=int(category) if category.isdigit() else 0, then=Value(0)),
        default=Value(1),
        output_field=IntegerField(),
    )
    complaints = complaints.annotate(other_category=same_category)
    joined = set(Support.objects.filter(user=request.user).values_list("complaint_id", flat=True))
    items = [
        {
            "reference": c.reference,
            "title": c.title,
            "place": c.place,
            "category": c.category.name,
            "status": c.get_status_display(),
            "affected": c.affected,
            "url": c.get_absolute_url(),
            "support_url": reverse("support_toggle", args=[c.pk]),
            "state": (
                "joined" if c.pk in joined
                else "open" if _can_support(request.user, c)
                else "own" if c.user_id == request.user.id
                else "view"
            ),
        }
        for c in complaints.order_by("other_category", "-affected", "-created_at")[:5]
    ]
    return JsonResponse({"total": complaints.count(), "items": items})


@login_required
def ai_suggest(request):
    """Live suggestion for the complaint form (read-only, nothing is saved)."""
    title = request.GET.get("title", "")
    description = request.GET.get("description", "")
    if len((title + description).strip()) < 3:
        return JsonResponse({"ready": False})
    result = ai.analyse(title, description, area=_requested_area(request))
    duplicate = result["duplicate"]
    if duplicate and not _can_view(request.user, duplicate):
        duplicate = None  # never show the title of someone else's private complaint
    return JsonResponse(
        {
            "ready": True,
            "category_id": result["category"].pk if result["category"] else None,
            "category": result["category"].name if result["category"] else None,
            "priority": result["priority"],
            "summary": result["summary"],
            "duplicate": (
                {"reference": duplicate.reference, "title": duplicate.title, "url": duplicate.get_absolute_url()}
                if duplicate
                else None
            ),
        }
    )


# ---------------------------------------------------------------- admin side
@admin_required
def admin_dashboard(request):
    form = AdminFilterForm(request.GET or None)
    complaints = _with_affected(
        Complaint.objects.select_related("category", "user", "area").annotate(
            comment_count=Count("comments", distinct=True)
        )
    )

    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            q = data["q"].strip()
            ref_digits = q.upper().replace("CP-", "")
            query = Q(title__icontains=q) | Q(description__icontains=q) | Q(location__icontains=q)
            if ref_digits.isdigit():
                query |= Q(pk=int(ref_digits))
            complaints = complaints.filter(query)
        if data["status"]:
            complaints = complaints.filter(status=data["status"])
        if data["category"]:
            complaints = complaints.filter(category=data["category"])
        if data["area"]:
            complaints = complaints.filter(area=data["area"])
        if data["priority"]:
            complaints = complaints.filter(priority=data["priority"])
        if data["date_from"]:
            complaints = complaints.filter(created_at__date__gte=data["date_from"])
        if data["date_to"]:
            complaints = complaints.filter(created_at__date__lte=data["date_to"])

    all_qs = Complaint.objects.all()
    total_all = all_qs.count()
    status_counts = {row["status"]: row["n"] for row in all_qs.values("status").annotate(n=Count("id"))}
    status_chart = [
        {
            "label": label,
            "value": status_counts.get(value, 0),
            "pct": round(100 * status_counts.get(value, 0) / total_all) if total_all else 0,
            "color": Complaint(status=value).status_color,
        }
        for value, label in Complaint.Status.choices
    ]
    category_rows = list(
        all_qs.values("category__name").annotate(n=Count("id")).order_by("-n")[:6]
    )
    top = category_rows[0]["n"] if category_rows else 0
    category_chart = [
        {"label": r["category__name"], "value": r["n"], "pct": round(100 * r["n"] / top) if top else 0}
        for r in category_rows
    ]

    page = Paginator(_most_urgent_first(complaints), 15).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(
        request,
        "complaints/admin_dashboard.html",
        {
            "form": form,
            "page": page,
            "querystring": params.urlencode(),
            "total_all": total_all,
            "status_counts": status_counts,
            "status_chart": status_chart,
            "category_chart": category_chart,
            "filtered_count": page.paginator.count,
            "is_filtered": bool(params),
        },
    )


@admin_required
@require_POST
def respond(request, pk):
    complaint = get_object_or_404(Complaint, pk=pk)
    form = AdminResponseForm(request.POST)
    if form.is_valid():
        complaint.category = form.cleaned_data["category"]
        complaint.status = form.cleaned_data["status"]
        complaint.priority = form.cleaned_data["priority"]
        complaint.save()
        AdminResponse.objects.create(
            complaint=complaint,
            admin=request.user,
            message=form.cleaned_data["message"],
            status_after=complaint.status,
        )
        messages.success(request, "Response saved and complaint updated.")
    else:
        messages.error(request, "Please check the category, status, and priority, and write a response.")
    return redirect(complaint)
