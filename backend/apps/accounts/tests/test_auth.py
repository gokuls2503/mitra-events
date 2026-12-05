import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.accounts.models import Role, User

PASSWORD = "S3cure-pass-123"
COOKIE = settings.REFRESH_COOKIE_NAME


@pytest.fixture
def client():
    return APIClient()


def make_user(role=Role.STAFF, email=None, **extra):
    return User.objects.create_user(
        email=email or f"{role.lower()}@test.local", password=PASSWORD, full_name=role.title(), role=role, **extra
    )


def login(client, user):
    res = client.post("/api/v1/auth/login/", {"email": user.email, "password": PASSWORD}, format="json")
    assert res.status_code == 200, res.data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
    return res


@pytest.mark.django_db
class TestAuthFlow:
    def test_login_returns_access_and_sets_httponly_refresh_cookie(self, client):
        user = make_user()
        res = login(client, user)
        assert res.data["user"]["role"] == Role.STAFF
        assert "refresh" not in res.data
        assert res.cookies[COOKIE]["httponly"]

    def test_new_passwords_use_argon2(self):
        assert make_user().password.startswith("argon2")

    def test_old_pbkdf2_password_still_works_and_is_upgraded(self, client):
        from django.contrib.auth.hashers import make_password

        user = make_user()
        User.objects.filter(pk=user.pk).update(password=make_password(PASSWORD, hasher="pbkdf2_sha256"))
        login(client, user)
        user.refresh_from_db()
        assert user.password.startswith("argon2")

    def test_login_is_case_insensitive_on_email(self, client):
        user = make_user()
        res = client.post("/api/v1/auth/login/", {"email": user.email.upper(), "password": PASSWORD}, format="json")
        assert res.status_code == 200

    def test_wrong_password_rejected(self, client):
        user = make_user()
        res = client.post("/api/v1/auth/login/", {"email": user.email, "password": "nope"}, format="json")
        assert res.status_code == 400

    def test_inactive_user_cannot_login(self, client):
        user = make_user(is_active=False)
        res = client.post("/api/v1/auth/login/", {"email": user.email, "password": PASSWORD}, format="json")
        assert res.status_code == 400

    def test_me_requires_auth(self, client):
        assert client.get("/api/v1/auth/me/").status_code == 401

    def test_me_returns_current_user(self, client):
        user = make_user(Role.MANAGER)
        login(client, user)
        res = client.get("/api/v1/auth/me/")
        assert res.data["email"] == user.email

    def test_me_cannot_change_own_role(self, client):
        user = make_user(Role.STAFF)
        login(client, user)
        client.patch("/api/v1/auth/me/", {"role": Role.OWNER}, format="json")
        user.refresh_from_db()
        assert user.role == Role.STAFF

    def test_refresh_rotates_and_old_token_is_rejected(self, client):
        user = make_user()
        old = login(client, user).cookies[COOKIE].value

        res = client.post("/api/v1/auth/refresh/")
        assert res.status_code == 200 and res.data["access"]
        assert res.cookies[COOKIE].value != old

        replay = APIClient()
        replay.cookies[COOKIE] = old
        assert replay.post("/api/v1/auth/refresh/").status_code == 401

    def test_refresh_without_cookie_is_401(self, client):
        assert client.post("/api/v1/auth/refresh/").status_code == 401

    def test_logout_blacklists_refresh(self, client):
        user = make_user()
        token = login(client, user).cookies[COOKIE].value
        assert client.post("/api/v1/auth/logout/").status_code == 204

        replay = APIClient()
        replay.cookies[COOKIE] = token
        assert replay.post("/api/v1/auth/refresh/").status_code == 401

    def test_refresh_fails_for_deactivated_user(self, client):
        user = make_user()
        login(client, user)
        User.objects.filter(pk=user.pk).update(is_active=False)
        assert client.post("/api/v1/auth/refresh/").status_code == 401

    def test_change_password(self, client):
        user = make_user()
        login(client, user)
        res = client.post(
            "/api/v1/auth/change-password/",
            {"current_password": PASSWORD, "new_password": "An0ther-good-pass"},
            format="json",
        )
        assert res.status_code == 204
        user.refresh_from_db()
        assert user.check_password("An0ther-good-pass")


@pytest.mark.django_db
class TestUserManagement:
    @pytest.mark.parametrize("role", [Role.MANAGER, Role.STAFF, Role.ACCOUNTANT])
    def test_non_owner_cannot_list_users(self, client, role):
        login(client, make_user(role))
        assert client.get("/api/v1/users/").status_code == 403

    def test_owner_can_create_user(self, client):
        login(client, make_user(Role.OWNER))
        res = client.post(
            "/api/v1/users/",
            {"email": "New@Test.local", "full_name": "New", "role": Role.ACCOUNTANT, "password": "Good-pass-987"},
            format="json",
        )
        assert res.status_code == 201, res.data
        assert "password" not in res.data
        assert User.objects.get(email="new@test.local").check_password("Good-pass-987")

    def test_create_requires_password(self, client):
        login(client, make_user(Role.OWNER))
        res = client.post("/api/v1/users/", {"email": "x@test.local", "full_name": "X"}, format="json")
        assert res.status_code == 400

    def test_users_cannot_be_deleted(self, client):
        owner = make_user(Role.OWNER)
        staff = make_user(Role.STAFF)
        login(client, owner)
        assert client.delete(f"/api/v1/users/{staff.pk}/").status_code == 405

    def test_owner_cannot_deactivate_self(self, client):
        owner = make_user(Role.OWNER)
        login(client, owner)
        res = client.patch(f"/api/v1/users/{owner.pk}/", {"is_active": False}, format="json")
        assert res.status_code == 400

    def test_owner_can_deactivate_other_user(self, client):
        login(client, make_user(Role.OWNER))
        staff = make_user(Role.STAFF)
        res = client.patch(f"/api/v1/users/{staff.pk}/", {"is_active": False}, format="json")
        assert res.status_code == 200
        staff.refresh_from_db()
        assert not staff.is_active


@pytest.mark.django_db
class TestLoginRateLimit:
    def _attempts(self, client, n, spoof):
        codes = []
        for i in range(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"10.0.0.{i}, 203.0.113.7"} if spoof else {}
            # A different email each time, so only the per-IP limit is in play (not the per-account lockout).
            res = client.post("/api/v1/auth/login/", {"email": f"x{i}@test.local", "password": "nope"}, format="json", **headers)
            codes.append(res.status_code)
        return codes

    def test_spoofed_forwarded_for_does_not_reset_the_limit(self, client, settings):
        from django.core.cache import cache

        cache.clear()
        # As in production: nginx appends the real client IP (203.0.113.7) after whatever the visitor sent.
        settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
        codes = self._attempts(client, 11, spoof=True)
        assert codes[:10] == [400] * 10 and codes[10] == 429
        cache.clear()


@pytest.mark.django_db
class TestTwoTabRefresh:
    def test_losing_tab_keeps_the_cookie_and_is_told_to_retry(self, client):
        from django.conf import settings

        login(client, make_user(Role.STAFF))
        old = client.cookies[settings.REFRESH_COOKIE_NAME].value
        first = client.post("/api/v1/auth/refresh/")  # tab A wins
        assert first.status_code == 200
        new = client.cookies[settings.REFRESH_COOKIE_NAME].value

        client.cookies[settings.REFRESH_COOKIE_NAME] = old  # tab B sent the old cookie at the same moment
        second = client.post("/api/v1/auth/refresh/")
        assert second.status_code == 401 and second.data["code"] == "rotated"
        assert settings.REFRESH_COOKIE_NAME not in second.cookies  # not deleted

        client.cookies[settings.REFRESH_COOKIE_NAME] = new  # the browser's retry carries the new cookie
        assert client.post("/api/v1/auth/refresh/").status_code == 200

    def test_old_reuse_still_clears_the_cookie(self, client):
        import datetime

        from django.conf import settings
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

        login(client, make_user(Role.STAFF))
        old = client.cookies[settings.REFRESH_COOKIE_NAME].value
        client.post("/api/v1/auth/refresh/")
        BlacklistedToken.objects.update(blacklisted_at=datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC))
        client.cookies[settings.REFRESH_COOKIE_NAME] = old
        res = client.post("/api/v1/auth/refresh/")
        assert res.status_code == 401 and "code" not in res.data
        assert res.cookies[settings.REFRESH_COOKIE_NAME].value == ""


@pytest.mark.django_db
class TestAccountLockout:
    def _try(self, client, email, password):
        return client.post("/api/v1/auth/login/", {"email": email, "password": password}, format="json")

    def test_locked_after_five_wrong_passwords_even_with_the_right_one(self, client):
        user = make_user(Role.STAFF)
        assert [self._try(client, user.email, "wrong").status_code for _ in range(5)] == [400] * 5
        res = self._try(client, user.email.upper(), PASSWORD)  # any spelling of the same email
        assert res.status_code == 429 and "15 minutes" in res.data["detail"]

    def test_success_resets_the_count(self, client):
        user = make_user(Role.STAFF)
        for _ in range(4):
            self._try(client, user.email, "wrong")
        assert self._try(client, user.email, PASSWORD).status_code == 200
        for _ in range(4):
            self._try(client, user.email, "wrong")
        assert self._try(client, user.email, PASSWORD).status_code == 200

    def test_unknown_emails_lock_too_and_blank_forms_do_not_count(self, client):
        # 9 requests in all, under the per-IP limit of 10, so a 429 here can only be the lockout.
        for _ in range(3):
            self._try(client, "ghost@test.local", "")  # blank password: a form error, not a guess
        assert self._try(client, "ghost@test.local", "x").status_code == 400
        for _ in range(4):
            self._try(client, "ghost@test.local", "x")
        assert self._try(client, "ghost@test.local", "x").status_code == 429


def test_api_docs_not_served_in_production():
    import importlib

    from django.test import override_settings
    from django.urls import Resolver404, clear_url_caches, resolve

    import config.urls

    with override_settings(DEBUG=False):
        clear_url_caches()
        importlib.reload(config.urls)
        for path in ("/api/docs/", "/api/schema/"):
            with pytest.raises(Resolver404):
                resolve(path)
    clear_url_caches()
    importlib.reload(config.urls)


class TestPhoneNumbersEverywhere:
    """Phone fields that used to take any text now take only a 10-digit Indian mobile."""

    BAD = ["abc1234567", "12345", "98765432101", "5876543210"]

    @pytest.fixture
    def owner(self, db):
        return User.objects.create_user(email="o@t.local", password="x-Pass-12345", full_name="O", role="OWNER")

    def _client(self, u):
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(u)
        return c

    def test_user_phone(self, owner):
        c = self._client(owner)
        staff = User.objects.create_user(email="s@t.local", password="x-Pass-12345", full_name="S", role="STAFF")
        for bad in self.BAD:
            assert c.patch(f"/api/v1/users/{staff.pk}/", {"phone": bad}, format="json").status_code == 400, bad
            assert c.patch("/api/v1/auth/me/", {"phone": bad}, format="json").status_code == 400, bad
        res = c.patch(f"/api/v1/users/{staff.pk}/", {"phone": "098765 43210"}, format="json")
        assert res.status_code == 200 and res.data["phone"] == "+919876543210"
        assert c.patch(f"/api/v1/users/{staff.pk}/", {"phone": ""}, format="json").data["phone"] == ""  # optional
        assert c.patch("/api/v1/auth/me/", {"phone": "+91 98765 43211"}, format="json").data["phone"] == "+919876543211"

    def test_website_and_company_numbers(self, owner):
        c = self._client(owner)
        for field in ("phone", "phone_2", "whatsapp"):
            for bad in self.BAD:
                res = c.patch("/api/v1/cms/settings/", {field: bad}, format="multipart")
                assert res.status_code == 400 and field in res.data, (field, bad)
        res = c.patch("/api/v1/cms/settings/", {"phone": "9894606292", "phone_2": "", "whatsapp": "+91 98946 06292"}, format="multipart")
        assert res.status_code == 200, res.data
        # Shown as typed on the website; WhatsApp kept as digits for wa.me links.
        assert res.data["phone"] == "+91 98946 06292" and res.data["phone_2"] == "" and res.data["whatsapp"] == "919894606292"
        # The format already saved before this check still passes unchanged.
        assert c.patch("/api/v1/cms/settings/", {"whatsapp": "919894606292"}, format="multipart").data["whatsapp"] == "919894606292"

        assert c.patch("/api/v1/accounts/settings/", {"phone": "abc1234567"}, format="json").status_code == 400
        res = c.patch("/api/v1/accounts/settings/", {"phone": "98946 06292"}, format="json")
        assert res.status_code == 200 and res.data["phone"] == "+91 98946 06292"
