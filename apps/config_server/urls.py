from django.urls import path
from . import views

urlpatterns = [
    path('script/<str:mac_address>/', views.serve_script, name='serve_script'),
    path('checkin/<str:mac_address>/', views.report_checkin, name='report_checkin'),
    path('scripts/raw/<str:identifier>/', views.serve_script_raw, name='serve_script_raw'),  # ← move to top
    path('scripts/', views.script_list, name='script_list'),
    path('scripts/new/', views.script_edit, name='script_new'),
    path('scripts/<int:pk>/edit/', views.script_edit, name='script_edit'),
    path('scripts/<int:pk>/delete/', views.script_delete, name='script_delete'),
    path('scripts/<int:pk>/export/', views.script_export, name='script_export'),
    path('scripts/import/', views.script_import, name='script_import'),
]