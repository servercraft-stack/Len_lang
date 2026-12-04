from django.contrib import admin

from .models import AudioRecording, Lexeme, Translation


class AudioInline(admin.TabularInline):
    model = AudioRecording
    extra = 0


class TranslationInline(admin.TabularInline):
    model = Translation
    fk_name = "source"
    extra = 0
    autocomplete_fields = ("target",)


@admin.register(Lexeme)
class LexemeAdmin(admin.ModelAdmin):
    list_display = ("text", "text_plain", "language", "pos", "status", "updated_at")
    list_filter = ("language", "status", "pos")
    search_fields = ("text", "text_plain")       # also required by autocomplete_fields
    list_editable = ("status",)
    inlines = [TranslationInline, AudioInline]
    actions = ["mark_reviewed", "mark_published"]

    @admin.action(description="Mark selected as reviewed")
    def mark_reviewed(self, request, queryset):
        queryset.update(status=Lexeme.Status.REVIEWED)

    @admin.action(description="Mark selected as published")
    def mark_published(self, request, queryset):
        queryset.update(status=Lexeme.Status.PUBLISHED)


@admin.register(AudioRecording)
class AudioRecordingAdmin(admin.ModelAdmin):
    list_display = ("lexeme", "speaker", "dialect", "is_approved")
    list_filter = ("is_approved", "dialect")
    autocomplete_fields = ("lexeme",)
