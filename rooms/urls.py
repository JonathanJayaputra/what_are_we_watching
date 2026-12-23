from django.urls import path

from . import views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("create/", views.create_room, name="create_room"),
    path("join/", views.join_room, name="join_room"),
]
