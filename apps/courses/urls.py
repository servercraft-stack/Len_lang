from django.urls import path

from . import views

app_name = "courses"

urlpatterns = [
    path("choose-language/", views.language_picker, name="language-picker"),
    path("learn/<int:course_id>/", views.course_home, name="course-home"),
    path("learn/<int:course_id>/select/", views.select_course, name="select-course"),
    path("learn/<int:course_id>/random/", views.random_lesson, name="random-lesson"),
    path("api/v1/courses/", views.CourseListView.as_view(), name="course-list"),
    path("api/v1/courses/selected/", views.CourseSelectionView.as_view(), name="course-selection"),
    path("courses/lessons/<int:lesson_id>/test/", views.lesson_test, name="lesson-test"),
    path("api/v1/courses/lessons/<int:lesson_id>/exercise-help/", views.ExerciseHelpView.as_view(), name="exercise-help"),
]
