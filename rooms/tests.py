import pytest
from django.urls import reverse


def test_landing_has_both_buttons(client):
    html = client.get(reverse("landing")).content.decode()
    assert reverse("create_room") in html
    assert reverse("join_room") in html
    assert "create room" in html and "join room" in html


def test_create_room_requires_login(client):
    response = client.get(reverse("create_room"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


@pytest.mark.django_db
def test_create_room_after_login(client, django_user_model):
    django_user_model.objects.create_user("host", password="pw-for-tests-only")
    assert client.login(username="host", password="pw-for-tests-only")
    response = client.get(reverse("create_room"))
    assert response.status_code == 200
    assert "signed in as host" in response.content.decode()


@pytest.mark.django_db
def test_login_page_logs_in_and_returns_to_create(client, django_user_model):
    django_user_model.objects.create_user("host", password="pw-for-tests-only")
    response = client.post(
        reverse("login"),
        {"username": "host", "password": "pw-for-tests-only", "next": reverse("create_room")},
    )
    assert response.status_code == 302
    assert response.url == reverse("create_room")


@pytest.mark.parametrize(
    "typed, message",
    [("ab", "Room codes are 4 letters."), ("ab-cd", "No open room with code ABCD.")],
)
def test_join_room_cleans_code(client, typed, message):
    response = client.post(reverse("join_room"), {"code": typed})
    assert message in response.content.decode()


def test_no_signup_page(client):
    assert client.get("/accounts/signup/").status_code == 404
