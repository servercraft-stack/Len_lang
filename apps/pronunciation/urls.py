from django.urls import path

from .views import PronunciationEvaluationAPIView


app_name = "pronunciation"

urlpatterns = [
    path("api/pronunciation/evaluate/", PronunciationEvaluationAPIView.as_view(), name="evaluate"),
]
