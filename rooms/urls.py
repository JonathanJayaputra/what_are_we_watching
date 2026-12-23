from django.urls import path

from . import views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("create/", views.create_room, name="create_room"),
    path("join/", views.join_room, name="join_room"),
    path("room/<str:code>/", views.host_room, name="host_room"),
    path("room/<str:code>/upload/", views.upload_movies, name="upload_movies"),
    path("room/<str:code>/settings/", views.save_settings, name="save_settings"),
]
