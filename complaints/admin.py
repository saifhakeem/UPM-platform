from django.contrib import admin

from .models import AdminResponse, Area, Category, Comment, Complaint, ComplaintPhoto


class PhotoInline(admin.TabularInline):
    model = ComplaintPhoto
    extra = 0


class ResponseInline(admin.TabularInline):
    model = AdminResponse
    extra = 0


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("reference", "title", "user", "category", "priority", "status", "created_at")
    list_filter = ("status", "priority", "category", "is_public")
    search_fields = ("title", "description", "user__username")
    inlines = [PhotoInline, ResponseInline]


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "description")


admin.site.register(Comment)


@admin.register(Area)
class AreaAdmin(admin.ModelAdmin):
    list_display = ("name", "position")
    list_editable = ("position",)
