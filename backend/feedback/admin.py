from django.contrib import admin
from dashboard.roles import is_administrator

from .models import Feedback, RatingResponse


class RatingResponseInline(admin.TabularInline):
    model = RatingResponse
    extra = 0
    fields = ("category", "rating", "comment")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ("created_at", "facility", "submission_source", "rating_response_total")
    list_filter = ("submission_source", "facility__province", "facility__district")
    search_fields = ("comment", "facility__name")
    inlines = [RatingResponseInline]

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if not is_administrator(request.user):
            queryset = queryset.active()
        return queryset.prefetch_related("rating_responses")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Ratings answered")
    def rating_response_total(self, obj):
        return obj.rating_responses.count()
