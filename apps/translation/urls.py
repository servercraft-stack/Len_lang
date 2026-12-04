from django.urls import path

from .views import (
    LanguagesListAPIView,
    SaveToLexiconAPIView,
    NigerianSpeechAPIView,
    StatusAPIView,
    TestConnectionAPIView,
    TranslateAPIView,
    TranslatorFrontendView,
)

app_name = "translation"

urlpatterns = [
    # Frontend UI
    path("translate/", TranslatorFrontendView.as_view(), name="studio"),
    path("translate-studio/", TranslatorFrontendView.as_view(), name="studio-alias"),

    # REST API endpoints
    path("api/v1/translation/translate/", TranslateAPIView.as_view(), name="api-translate"),
    path("api/v1/translation/status/", StatusAPIView.as_view(), name="api-status"),
    path("api/v1/translation/test-connection/", TestConnectionAPIView.as_view(), name="api-test-connection"),
    path("api/v1/translation/languages/", LanguagesListAPIView.as_view(), name="api-languages"),
    path("api/v1/translation/save-to-lexicon/", SaveToLexiconAPIView.as_view(), name="api-save-to-lexicon"),
    path("api/v1/translation/speech/", NigerianSpeechAPIView.as_view(), name="api-speech"),
]
