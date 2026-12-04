from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.base.account_utils import clear_user_otp, send_otp_email, set_user_otp, verfiy_user_otp
from apps.base.choices import StatusChoices

from .models import User


@require_http_methods(["GET", "POST"])
def landing(request):
    """The browser landing page: sign up or sign in."""
    if request.user.is_authenticated:
        return redirect("courses:language-picker")

    if request.method == "POST":
        action = request.POST.get("action")
        email = request.POST.get("email", "").strip().lower()
        if action == "login":
            user = authenticate(request, username=email, password=request.POST.get("password", ""))
            if user is None:
                messages.error(request, "Invalid email or password. Verify your email first if you just signed up.")
            else:
                login(request, user)
                return redirect("courses:language-picker")
        elif action == "signup":
            first_name, last_name = request.POST.get("first_name", "").strip(), request.POST.get("last_name", "").strip()
            password, confirm = request.POST.get("password", ""), request.POST.get("password_confirm", "")
            if not all((email, first_name, last_name, password, confirm)):
                messages.error(request, "Complete every sign-up field.")
            elif password != confirm:
                messages.error(request, "Passwords do not match.")
            elif User.objects.filter(email__iexact=email).exists():
                messages.error(request, "An account with this email already exists. Please sign in.")
            else:
                try:
                    validate_password(password)
                except ValidationError as exc:
                    messages.error(request, " ".join(exc.messages))
                    return render(request, "auth/landing.html")
                user = User.objects.create_user(
                    email=email, first_name=first_name, last_name=last_name, password=password,
                    status=StatusChoices.PENDING, is_active=False, otp_verified=False,
                )
                try:
                    send_otp_email(user, set_user_otp(user), "account verification")
                except RuntimeError:
                    user.delete()
                    messages.error(request, "We could not send your verification code. Please try again.")
                else:
                    request.session["verification_email"] = user.email
                    return redirect("web-verify-otp")
    return render(request, "auth/landing.html")


@require_http_methods(["GET", "POST"])
def verify_otp(request):
    email = request.session.get("verification_email", "")
    if not email:
        return redirect("web-landing")
    if request.method == "POST":
        user = User.objects.filter(email__iexact=email, status=StatusChoices.PENDING).first()
        if user and verfiy_user_otp(user, request.POST.get("otp", "").strip()):
            user.is_active, user.status = True, StatusChoices.ACTIVE
            user.save(update_fields=["is_active", "status"])
            clear_user_otp(user)
            login(request, user)
            request.session.pop("verification_email", None)
            return redirect("courses:language-picker")
        messages.error(request, "That verification code is invalid or has expired.")
    return render(request, "auth/verify_otp.html", {"email": email})


@login_required
def web_logout(request):
    logout(request)
    return redirect("web-landing")
