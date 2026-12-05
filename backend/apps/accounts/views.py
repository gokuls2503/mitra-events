import datetime
import hashlib

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.contrib.auth.models import update_last_login
from rest_framework import generics, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.permissions import IsOwner

from .models import Role, User
from .serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    MeSerializer,
    UserMiniSerializer,
    UserSerializer,
)


def _set_refresh_cookie(response, refresh_token):
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        str(refresh_token),
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
        path=settings.REFRESH_COOKIE_PATH,
    )


def end_other_sessions(user):
    """Revoke every refresh token the user holds, so other devices are logged out."""
    for token in OutstandingToken.objects.filter(user=user).exclude(blacklistedtoken__isnull=False):
        BlacklistedToken.objects.get_or_create(token=token)


def _clear_refresh_cookie(response):
    response.delete_cookie(settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH)


# Per account, on top of the per-IP limit: after this many wrong passwords for one email the
# account is locked for LOCKOUT_SECONDS, whoever is trying and from wherever. Counted for any
# email, real or not, so the reply never reveals which accounts exist.
MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 15 * 60


def _failures_key(email: str) -> str:
    return "login-fail:" + hashlib.sha256(email.strip().lower().encode()).hexdigest()


class LoginView(APIView):
    """Returns a short-lived access token; the refresh token is set as an httpOnly cookie."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        key = _failures_key(str(request.data.get("email") or ""))
        if cache.get(key, 0) >= MAX_FAILED_LOGINS:
            return Response(
                {"detail": "Too many wrong passwords for this account. Try again in 15 minutes."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        serializer = LoginSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            if "non_field_errors" in serializer.errors:  # a wrong password, not a blank form
                cache.add(key, 0, LOCKOUT_SECONDS)
                try:
                    cache.incr(key)
                except ValueError:  # expired between add and incr
                    cache.set(key, 1, LOCKOUT_SECONDS)
            raise ValidationError(serializer.errors)
        cache.delete(key)
        user = serializer.validated_data["user"]
        refresh = RefreshToken.for_user(user)
        update_last_login(None, user)

        response = Response({"access": str(refresh.access_token), "user": MeSerializer(user).data})
        _set_refresh_cookie(response, refresh)
        return response


# Two tabs can renew at the same moment with the same cookie: one wins and rotates it, the other is
# refused. The refused reply must not delete the cookie (the winner's new one would go with it), and
# says "rotated" so the browser retries once with the newer cookie.
ROTATION_GRACE = datetime.timedelta(seconds=60)


def _just_rotated(raw: str) -> bool:
    try:
        jti = RefreshToken(raw, verify=False)["jti"]
    except (TokenError, KeyError):
        return False
    return BlacklistedToken.objects.filter(token__jti=jti, blacklisted_at__gte=timezone.now() - ROTATION_GRACE).exists()


class RefreshView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        raw = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        if not raw:
            return Response({"detail": "Not logged in."}, status=status.HTTP_401_UNAUTHORIZED)
        try:
            old = RefreshToken(raw)
            user = User.objects.get(pk=old["user_id"], is_active=True)
            old.blacklist()
        except (TokenError, User.DoesNotExist, KeyError):
            if _just_rotated(raw):
                return Response({"detail": "Session renewed in another tab.", "code": "rotated"}, status=status.HTTP_401_UNAUTHORIZED)
            response = Response({"detail": "Session expired."}, status=status.HTTP_401_UNAUTHORIZED)
            _clear_refresh_cookie(response)
            return response

        refresh = RefreshToken.for_user(user)
        response = Response({"access": str(refresh.access_token), "user": MeSerializer(user).data})
        _set_refresh_cookie(response, refresh)
        return response


class LogoutView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        raw = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        if raw:
            try:
                RefreshToken(raw).blacklist()
            except TokenError:
                pass
        response = Response(status=status.HTTP_204_NO_CONTENT)
        _clear_refresh_cookie(response)
        return response


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = MeSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        # Log out every other device, then give this browser a fresh session.
        end_other_sessions(request.user)
        response = Response(status=status.HTTP_204_NO_CONTENT)
        _set_refresh_cookie(response, RefreshToken.for_user(request.user))
        return response


class UserViewSet(viewsets.ModelViewSet):
    """Staff account management — Owner only. Users are deactivated, never deleted."""

    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsOwner]
    filterset_fields = ["role", "is_active"]
    search_fields = ["full_name", "email", "phone"]
    ordering_fields = ["full_name", "date_joined", "role"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_update(self, serializer):
        user = serializer.instance
        # Stop the owner from locking themselves out.
        if user == self.request.user and (
            serializer.validated_data.get("is_active") is False
            or serializer.validated_data.get("role", user.role) != user.role
        ):
            raise ValidationError("You cannot deactivate yourself or change your own role.")
        serializer.save()
        # A password reset or deactivation logs that person out everywhere.
        if serializer.validated_data.get("password") or serializer.validated_data.get("is_active") is False:
            end_other_sessions(user)


class TeamView(generics.ListAPIView):
    """Active people who can own leads or coordinate events — for assignment dropdowns."""

    permission_classes = [IsAuthenticated]
    pagination_class = None
    serializer_class = UserMiniSerializer

    def get_queryset(self):
        return User.objects.filter(is_active=True, role__in=[Role.OWNER, Role.MANAGER, Role.STAFF]).order_by("full_name")
