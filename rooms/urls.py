from django.urls import path

from . import views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("create/", views.create_room, name="create_room"),
    path("join/", views.join_room, name="join_room"),
    path("room/<str:code>/", views.host_room, name="host_room"),
    path("room/<str:code>/upload/", views.upload_movies, name="upload_movies"),
    path("room/<str:code>/settings/", views.save_settings, name="save_settings"),
    path("room/<str:code>/movies/", views.host_movie_list, name="host_movie_list"),
    path("room/<str:code>/people/", views.host_people, name="host_people"),
    path("room/<str:code>/people/<int:member_id>/remove/", views.remove_member, name="remove_member"),
    path("room/<str:code>/start/", views.host_start, name="host_start"),
    path("room/<str:code>/next/", views.host_next, name="host_next"),
    path("room/<str:code>/end/", views.host_end, name="host_end"),
    path("room/<str:code>/override/<str:action>/", views.host_override, name="host_override"),
    path("room/<str:code>/stage/", views.host_stage, name="host_stage"),
    path("room/<str:code>/vote/", views.host_vote, name="host_vote"),
    path("room/<str:code>/pause/", views.host_pause, name="host_pause"),
    path("room/<str:code>/quick-add/", views.quick_add, name="quick_add"),
    path("room/<str:code>/quick-add/add/", views.quick_add_movie, name="quick_add_movie"),
    path("room/<str:code>/movies/<int:movie_id>/remove/", views.remove_movie, name="remove_movie"),
    path("room/<str:code>/download/<str:kind>.csv", views.host_download, name="host_download"),
    path("room/<str:code>/new-night/", views.host_new_night, name="host_new_night"),
    path("room/<str:code>/close/", views.close_room, name="close_room"),
    path("phase/<str:code>/", views.room_phase, name="room_phase"),
    # joiners
    path("join/<str:code>/", views.join_name, name="join_name"),
    path("r/<str:code>/", views.joiner_room, name="joiner_room"),
    path("r/<str:code>/movies/", views.joiner_movie_list, name="joiner_movie_list"),
    path("r/<str:code>/people/", views.joiner_people, name="joiner_people"),
    path("r/<str:code>/leave/", views.leave_room, name="leave_room"),
    path("r/<str:code>/rate/", views.joiner_rate_section, name="joiner_rate_section"),
    path("r/<str:code>/stage/", views.joiner_stage, name="joiner_stage"),
    path("r/<str:code>/vote/", views.joiner_vote, name="joiner_vote"),
    path("r/<str:code>/rate/<int:movie_id>/", views.joiner_rate, name="joiner_rate"),
]
