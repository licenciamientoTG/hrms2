from django.urls import path
from .views import (
    recognition_dashboard,
    recognition_dashboard_admin,
    recognition_dashboard_user,

    CategoryListView,
    CategoryUpdateView,
    category_toggle_active,
    category_create,
    category_delete_post,
    recognition_comment_create,
    recognition_comment_delete,
    recognition_like_toggle,
    recognition_likes_list,
    recognition_scheduled_list,
    recognition_delete_scheduled,
    group_management_view,
    editar_miembros_grupo,
    check_priority_announcement,
    mark_priority_read,
    recognition_list_admin,
    recognition_edit_admin,
    recognition_delete_any,
    recognition_media_delete,
    recognition_sync_birthdays,
)

urlpatterns = [
    # DASHBOARD
    path('', recognition_dashboard, name='recognition_dashboard'),
    path('admin/', recognition_dashboard_admin, name='recognition_dashboard_admin'),
    path('user/', recognition_dashboard_user, name='recognition_dashboard_user'),

    # CATEGORÍAS
    path('categories/', CategoryListView.as_view(), name='category_list'),
    path('categories/new/', category_create, name='category_create'),  # ← función
    path('categories/<int:pk>/edit/', CategoryUpdateView.as_view(), name='category_edit'),
    path('categories/<int:pk>/toggle/', category_toggle_active, name='category_toggle'),
    path('categories/<int:pk>/delete-post/', category_delete_post, name='category_delete_post'),
    path('recognitions/<int:pk>/comment/', recognition_comment_create, name='recognition_comment_create'),
    path('recognitions/<int:pk>/comment/<int:cid>/delete/', recognition_comment_delete, name='recognition_comment_delete'),
    path('recognitions/<int:pk>/like/',  recognition_like_toggle, name='recognition_like_toggle'),
    path('recognitions/<int:pk>/likes/', recognition_likes_list,   name='recognition_likes_list'),
    path('scheduled/', recognition_scheduled_list, name='recognition_scheduled_list'),
    path('delete/<int:pk>/', recognition_delete_scheduled, name='recognition_delete'),
    path('comunicados/grupos/', group_management_view, name='administrar_grupos'),
    path('comunicados/grupos/<int:group_id>/miembros/', editar_miembros_grupo, name='editar_miembros'),
    path('api/check-priority/', check_priority_announcement, name='check_priority'),
    path('api/mark-read/<int:pk>/', mark_priority_read, name='mark_priority_read'),
    path('todos/', recognition_list_admin, name='recognition_list_admin'),
    path('todos/sync-cumpleanos/', recognition_sync_birthdays, name='recognition_sync_birthdays'),
    path('todos/<int:pk>/editar/', recognition_edit_admin, name='recognition_edit_admin'),
    path('todos/<int:pk>/eliminar/', recognition_delete_any, name='recognition_delete_any'),
    path('media/<int:pk>/eliminar/', recognition_media_delete, name='recognition_media_delete'),
]
