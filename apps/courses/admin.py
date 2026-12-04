from django.contrib import admin

from .models import Course, CourseEnrollment, Exercise, Lesson, Unit


class UnitInline(admin.TabularInline):
    model = Unit
    extra = 0


class ExerciseInline(admin.StackedInline):
    model = Exercise
    extra = 0
    autocomplete_fields = ("lexeme",)


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "language", "level", "is_published")
    list_filter = ("language", "level", "is_published")
    inlines = [UnitInline]


@admin.register(CourseEnrollment)
class CourseEnrollmentAdmin(admin.ModelAdmin):
    list_display = ("user", "course", "selected_at")
    list_select_related = ("user", "course")
    search_fields = ("user__email", "course__title")


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):
    list_display = ("title", "unit", "order")
    list_filter = ("unit__course",)
    autocomplete_fields = ("lexemes",)
    inlines = [ExerciseInline]
