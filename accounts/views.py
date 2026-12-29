from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from complaints.models import AdminResponse, Comment, Complaint

from .forms import ProfileForm, RegistrationForm
from .models import User


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Account created. Please log in.")
        return redirect("login")
    return render(request, "accounts/register.html", {"form": form})


@login_required
def dashboard_redirect(request):
    """Send each role to its own dashboard after login."""
    if request.user.is_platform_admin:
        return redirect("admin_dashboard")
    return redirect("user_dashboard")


@login_required
def profile(request):
    """Show and edit the logged-in user's own profile."""
    # Use a separate copy, so a rejected form never changes the name in the navbar.
    account = User.objects.get(pk=request.user.pk)
    form = ProfileForm(request.POST or None, instance=account)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile updated.")
        return redirect("profile")

    complaints = request.user.complaints.all()
    stats = [
        {"label": "Complaints", "value": complaints.count()},
        {
            "label": "Resolved",
            "value": complaints.filter(status=Complaint.Status.RESOLVED).count(),
        },
        {"label": "Comments", "value": Comment.objects.filter(author=request.user).count()},
    ]
    if request.user.is_platform_admin:
        stats.append(
            {
                "label": "Responses written",
                "value": AdminResponse.objects.filter(admin=request.user).count(),
            }
        )
    return render(request, "accounts/profile.html", {"form": form, "stats": stats})
