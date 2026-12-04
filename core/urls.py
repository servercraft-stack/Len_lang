"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.base.views import health_check
from apps.user import web_views

urlpatterns = [
    path("api/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
    path("", web_views.landing, name="web-landing"),
    path("verify-email/", web_views.verify_otp, name="web-verify-otp"),
    path("logout/", web_views.web_logout, name="web-logout"),
    path("admin/", admin.site.urls),
    path("health/", health_check, name="health-check"),
    path("api/v1/auth/", include("apps.user.urls")),
    path("api/v1/", include("apps.lexicon.urls")),
    path("api/v1/", include("apps.learning.urls")),
    path("", include("apps.courses.urls")),
    path("", include("apps.translation.urls")),
    path("", include("apps.pronunciation.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

