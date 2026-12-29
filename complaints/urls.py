from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("my-complaints/", views.user_dashboard, name="user_dashboard"),
    path("community/", views.community, name="community"),
    path("complaints/new/", views.complaint_create, name="complaint_create"),
    path("complaints/ai-suggest/", views.ai_suggest, name="ai_suggest"),
    path("complaints/nearby/", views.nearby, name="nearby"),
    path("complaints/<int:pk>/same-problem/", views.support_toggle, name="support_toggle"),
    path("complaints/<int:pk>/", views.complaint_detail, name="complaint_detail"),
    path("complaints/<int:pk>/edit/", views.complaint_edit, name="complaint_edit"),
    path("complaints/<int:pk>/delete/", views.complaint_delete, name="complaint_delete"),
    path("complaints/<int:pk>/comment/", views.comment_add, name="comment_add"),
    path("comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
    path("complaints/<int:pk>/respond/", views.respond, name="respond"),
    path("manage/", views.admin_dashboard, name="admin_dashboard"),
]
