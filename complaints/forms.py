from django import forms

from accounts.forms import style_fields

from .models import Area, Category, Complaint, Comment

MAX_PHOTOS = 5
MAX_PHOTO_MB = 5


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    """ImageField that accepts several files and validates each as an image."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": "image/jpeg,image/png"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        items = data if isinstance(data, (list, tuple)) else [data]
        cleaned = [single_clean(item, initial) for item in items if item]
        return cleaned


class ComplaintForm(forms.ModelForm):
    photos = MultipleImageField(
        required=False,
        label="Photos (optional)",
        help_text=f"Up to {MAX_PHOTOS} photos, JPG or PNG, max {MAX_PHOTO_MB} MB each.",
    )

    class Meta:
        model = Complaint
        fields = ["title", "category", "area", "location", "description", "is_public"]
        labels = {
            "area": "Area",
            "location": "Exact place",
            "is_public": "Share with the community (others can see and comment)",
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, existing_photos=0, **kwargs):
        super().__init__(*args, **kwargs)
        self.existing_photos = existing_photos
        self.fields["title"].widget.attrs["placeholder"] = "Short summary, e.g. Broken light at Block C"
        self.fields["location"].widget.attrs["placeholder"] = "e.g. Level 2 corridor"
        self.fields["description"].widget.attrs["placeholder"] = "What happened? Since when? Who is affected?"
        self.fields["category"].empty_label = "Choose a category…"
        self.fields["area"].empty_label = "Choose an area…"
        self.fields["area"].required = True
        style_fields(self)

    def clean_photos(self):
        photos = self.cleaned_data.get("photos") or []
        if len(photos) + self.existing_photos > MAX_PHOTOS:
            raise forms.ValidationError(f"You can attach at most {MAX_PHOTOS} photos.")
        for photo in photos:
            if photo.size > MAX_PHOTO_MB * 1024 * 1024:
                raise forms.ValidationError(f"{photo.name} is larger than {MAX_PHOTO_MB} MB.")
        return photos


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["text"]
        labels = {"text": ""}
        widgets = {"text": forms.Textarea(attrs={"rows": 2, "placeholder": "Write a comment…"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)

    def clean_text(self):
        text = self.cleaned_data["text"].strip()
        if not text:
            raise forms.ValidationError("Comment cannot be empty.")
        return text


class AdminResponseForm(forms.Form):
    category = forms.ModelChoiceField(queryset=Category.objects.all(), empty_label=None)
    status = forms.ChoiceField(choices=Complaint.Status.choices)
    priority = forms.ChoiceField(choices=Complaint.Priority.choices)
    message = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Explain what is being done…"}),
        label="Response to the resident",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)


class AdminFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Search", widget=forms.TextInput(
        attrs={"placeholder": "Keyword or reference (e.g. CP-0004)"}))
    status = forms.ChoiceField(required=False, choices=[("", "All statuses")] + Complaint.Status.choices)
    category = forms.ModelChoiceField(
        required=False, queryset=Category.objects.all(), empty_label="All categories"
    )
    area = forms.ModelChoiceField(
        required=False, queryset=Area.objects.all(), empty_label="All areas"
    )
    priority = forms.ChoiceField(required=False, choices=[("", "All priorities")] + Complaint.Priority.choices)
    date_from = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}), label="From")
    date_to = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}), label="To")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
