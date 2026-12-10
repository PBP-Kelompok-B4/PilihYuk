import logging

from django.contrib.auth import login as auth_login, logout as auth_logout, update_session_auth_hash
from django.core.cache import cache
from django.db import IntegrityError
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from accounts.forms import LoginForm, ProfileForm, RegisterForm, StyledPasswordChangeForm, StyledPasswordResetForm
from accounts.views import REMEMBER_SECONDS

logger = logging.getLogger(__name__)

RESET_LIMIT = 3  # reset mails per email address per minute
REGISTER_LIMIT = 10  # sign-ups per client address per minute
PASSWORD_LIMIT = 5  # current-password checks per user per minute
WINDOW_SECONDS = 60


def too_many(key, limit):
    cache.add(key, 0, timeout=WINDOW_SECONDS)
    try:
        return cache.incr(key) > limit
    except ValueError:  # the window ended between add and incr
        cache.set(key, 1, timeout=WINDOW_SECONDS)
        return 1 > limit


def client_address(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
    return forwarded or request.META.get("REMOTE_ADDR", "")


def not_text(data, keys):
    return {key: ["Harus berupa teks."] for key in keys if key in data and not isinstance(data[key], str)}


def throttled():
    response = Response({"status": False, "message": "Terlalu sering. Coba lagi dalam satu menit."},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)
    response["Retry-After"] = str(WINDOW_SECONDS)
    return response

# Ketiga view memakai authentication_classes([]): tanpa sesi yang dikenali, DRF tidak memeriksa CSRF,
# jadi pbp_django_auth (yang tidak mengirim token CSRF) bisa memanggilnya tanpa @csrf_exempt.


def user_data(user):
    # Username adalah email, jadi tidak pernah dikirim balik.
    return {"display_name": user.first_name, "is_staff": user.is_staff}


@api_view(["GET"])
@permission_classes([AllowAny])
def me(request):
    if not request.user.is_authenticated:
        data = {"authenticated": False}
    else:
        data = {"authenticated": True, **user_data(request.user)}
    response = Response(data)
    response["Cache-Control"] = "private, no-store"
    return response


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def login(request):
    form = LoginForm(request._request, data=request.data)
    if not form.is_valid():
        message = " ".join(form.non_field_errors()) or "Email dan password wajib diisi."
        return Response({"status": False, "message": message}, status=status.HTTP_401_UNAUTHORIZED)
    user = form.get_user()
    auth_login(request._request, user)
    request._request.session.set_expiry(REMEMBER_SECONDS if form.cleaned_data["remember"] else 0)
    return Response({"status": True, "message": "Berhasil masuk.", **user_data(user)})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def password_reset(request):
    form = StyledPasswordResetForm(request.data)
    if not form.is_valid():
        return Response({"status": False, "errors": form.errors}, status=status.HTTP_400_BAD_REQUEST)
    if too_many(f"accounts:reset:{form.cleaned_data['email'].lower()}", RESET_LIMIT):
        return throttled()
    try:
        form.save(request=request._request, use_https=request.is_secure(),
                  email_template_name="accounts/password_reset_email.txt",
                  subject_template_name="accounts/password_reset_subject.txt")
    except Exception:  # any failure must keep the same answer for known and unknown emails
        logger.exception("Password reset mail failed")
    # Same answer whether or not the email has an account, like the web page.
    return Response({"status": True, "message": "Jika email terdaftar, tautan reset sudah dikirim."})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def register(request):
    if too_many(f"accounts:register:{client_address(request)}", REGISTER_LIMIT):
        return throttled()
    form = RegisterForm(request.data)
    if form.is_valid():
        try:
            user = form.save()
        except IntegrityError:  # dua pendaftaran serentak dengan email yang sama
            form.add_error("email", "Email ini sudah terdaftar. Coba masuk.")
        else:
            return Response(
                {"status": True, "message": "Akun berhasil dibuat.", **user_data(user)},
                status=status.HTTP_201_CREATED,
            )
    return Response({"status": False, "errors": form.errors}, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def logout(request):
    auth_logout(request._request)
    return Response({"status": True, "message": "Berhasil keluar."})


@api_view(["GET", "PATCH"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def profile(request):
    user = request.user
    if request.method == "PATCH":
        if not isinstance(request.data, dict):
            return Response({"status": False, "errors": {"__all__": ["Isi permintaan harus berupa objek JSON."]}},
                            status=status.HTTP_400_BAD_REQUEST)
        bad = not_text(request.data, ("display_name", "email", "current_password"))
        if bad:
            return Response({"status": False, "errors": bad}, status=status.HTTP_400_BAD_REQUEST)
        if request.data.get("current_password") and too_many(f"accounts:password:{user.pk}", PASSWORD_LIMIT):
            return throttled()
        data = {"display_name": user.first_name, "email": user.email, **request.data}
        form = ProfileForm(data, user=user)
        if not form.is_valid():
            return Response({"status": False, "errors": form.errors}, status=status.HTTP_400_BAD_REQUEST)
        try:
            form.save()
        except IntegrityError:
            form.add_error("email", "Email ini sudah dipakai akun lain.")
            return Response({"status": False, "errors": form.errors}, status=status.HTTP_400_BAD_REQUEST)
    # Hanya pemilik akun yang melihat emailnya sendiri, untuk mengisi formulir ubah data.
    response = Response({"status": True, "display_name": user.first_name, "username": user.username,
                         "email": user.email, "is_staff": user.is_staff})
    response["Cache-Control"] = "private, no-store"
    return response


@api_view(["POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def password_change(request):
    if not isinstance(request.data, dict):
        return Response({"status": False, "errors": {"__all__": ["Isi permintaan harus berupa objek JSON."]}},
                        status=status.HTTP_400_BAD_REQUEST)
    bad = not_text(request.data, ("old_password", "new_password1", "new_password2"))
    if bad:
        return Response({"status": False, "errors": bad}, status=status.HTTP_400_BAD_REQUEST)
    if too_many(f"accounts:password:{request.user.pk}", PASSWORD_LIMIT):
        return throttled()
    form = StyledPasswordChangeForm(request.user, request.data)
    if not form.is_valid():
        return Response({"status": False, "errors": form.errors}, status=status.HTTP_400_BAD_REQUEST)
    update_session_auth_hash(request._request, form.save())
    return Response({"status": True, "message": "Password diganti."})
