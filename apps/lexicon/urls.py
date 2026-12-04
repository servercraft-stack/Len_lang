from rest_framework.routers import DefaultRouter

from .views import LexemeViewSet

router = DefaultRouter()
router.register("lexemes", LexemeViewSet, basename="lexeme")

urlpatterns = router.urls
