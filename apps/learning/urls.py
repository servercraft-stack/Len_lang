from django.urls import path

from .views import DueReviewsView, NewWordsView, SubmitReviewView

urlpatterns = [
    path("reviews/due/", DueReviewsView.as_view()),
    path("reviews/new/", NewWordsView.as_view()),
    path("reviews/", SubmitReviewView.as_view()),
]
