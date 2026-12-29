from django.conf import settings
from django.db import models
from django.urls import reverse


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    description = models.CharField(max_length=200, blank=True)
    keywords = models.TextField(
        blank=True,
        help_text="Comma-separated keywords used by the AI assistant to suggest this category.",
    )

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def keyword_list(self):
        return [k.strip().lower() for k in self.keywords.split(",") if k.strip()]


class Area(models.Model):
    """A place that residents pick from a list, so posts about one place stay together."""

    OTHER = "Other"

    name = models.CharField(max_length=80, unique=True)
    position = models.PositiveSmallIntegerField(default=50, help_text="Smaller numbers come first.")

    class Meta:
        ordering = ["position", "name"]

    def __str__(self):
        return self.name


class Complaint(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        IN_REVIEW = "in_review", "In Review"
        RESOLVED = "resolved", "Resolved"
        REJECTED = "rejected", "Rejected"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="complaints"
    )
    title = models.CharField(max_length=200)
    description = models.TextField()
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="complaints")
    area = models.ForeignKey(
        Area, null=True, blank=True, on_delete=models.PROTECT, related_name="complaints"
    )
    location = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SUBMITTED)
    priority = models.CharField(max_length=8, choices=Priority.choices, default=Priority.MEDIUM)
    is_public = models.BooleanField(
        default=True, help_text="Share with the community so others can see and comment."
    )

    # AI assistant output (stored so admins can see and override it)
    ai_category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    ai_priority = models.CharField(max_length=8, blank=True)
    ai_summary = models.CharField(max_length=255, blank=True)
    possible_duplicate_of = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="duplicates"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} - {self.title}"

    @property
    def reference(self):
        return f"CP-{self.pk:04d}" if self.pk else "CP-NEW"

    def get_absolute_url(self):
        return reverse("complaint_detail", args=[self.pk])

    @property
    def status_color(self):
        return {
            self.Status.SUBMITTED: "secondary",
            self.Status.IN_REVIEW: "warning",
            self.Status.RESOLVED: "success",
            self.Status.REJECTED: "danger",
        }.get(self.status, "secondary")

    @property
    def priority_color(self):
        return {
            self.Priority.LOW: "secondary",
            self.Priority.MEDIUM: "info",
            self.Priority.HIGH: "warning",
            self.Priority.URGENT: "danger",
        }.get(self.priority, "secondary")

    @property
    def is_open(self):
        return self.status in (self.Status.SUBMITTED, self.Status.IN_REVIEW)

    @property
    def place(self):
        """The area and the exact place, for example 'Main Library, Level 2'."""
        area = self.area.name if self.area and self.area.name != Area.OTHER else ""
        return ", ".join(part for part in (area, self.location) if part)

    @property
    def is_editable_by_owner(self):
        return self.status == self.Status.SUBMITTED


class Support(models.Model):
    """Another resident who has the same problem as an existing complaint."""

    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="supports")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="supports"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["complaint", "user"], name="one_support_per_resident")
        ]

    def __str__(self):
        return f"{self.user} also has {self.complaint.reference}"


class ComplaintPhoto(models.Model):
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="complaints/%Y/%m/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Photo for {self.complaint.reference}"


class Comment(models.Model):
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    text = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Comment by {self.author} on {self.complaint.reference}"


class AdminResponse(models.Model):
    """Feedback from an admin; each one also records the status it set."""

    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="responses")
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    message = models.TextField()
    status_after = models.CharField(max_length=12, choices=Complaint.Status.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Response on {self.complaint.reference}"
