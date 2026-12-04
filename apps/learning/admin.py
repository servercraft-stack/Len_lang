from django.contrib import admin

from .models import ReviewLog, UserLexemeProgress

admin.site.register(UserLexemeProgress)
admin.site.register(ReviewLog)
