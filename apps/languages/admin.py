from django.contrib import admin

from .models import Language


@admin.register(Language)
class LanguageAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_tonal", "is_active")
    list_filter = ("is_tonal", "is_active")
    search_fields = ("name", "code")
