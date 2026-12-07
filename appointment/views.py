from datetime import datetime

from django.template.loader import render_to_string
from django_filters import rest_framework as django_filters
from rest_framework import filters, generics
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated

from sales_crm.authentication import TenantJWTAuthentication
from sales_crm.utils.email_service import get_email_common_context, send_resend_email

from .models import Appointment, AppointmentReason
from .serializers import AppointmentReasonSerializer, AppointmentSerializer


# Create your views here.
class CustomPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class AppointmentReasonListCreateView(generics.ListCreateAPIView):
    queryset = AppointmentReason.objects.only("id", "name", "created_at", "updated_at")
    serializer_class = AppointmentReasonSerializer


class AppointmentReasonRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
    queryset = AppointmentReason.objects.only("id", "name", "created_at", "updated_at")
    serializer_class = AppointmentReasonSerializer
    authentication_classes = [TenantJWTAuthentication]
    permission_classes = [IsAuthenticated]


class AppointmentFilterSet(django_filters.FilterSet):
    status = django_filters.CharFilter(field_name="status", lookup_expr="icontains")
    time = django_filters.TimeFilter(field_name="time", lookup_expr="icontains")
    date_from = django_filters.DateFilter(field_name="created_at", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="created_at", lookup_expr="lte")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        date_from = self.data.get("date_from")
        date_to = self.data.get("date_to")

        # If only date_from is provided, override the filter to get that exact date
        if date_from and not date_to:
            self.filters["date_from"].lookup_expr = "date"  # exact date
            # Optional: remove date_to filter if you want
            if "date_to" in self.filters:
                del self.filters["date_to"]

    class Meta:
        model = Appointment
        fields = ["status", "time", "date_from", "date_to"]


class AppointmentListCreateView(generics.ListCreateAPIView):
    queryset = (
        Appointment.objects
        .select_related("reason")
        .only(
            "id",
            "full_name",
            "phone",
            "email",
            "message",
            "reason__id",
            "reason__name",
            "reason__created_at",
            "reason__updated_at",
            "date",
            "time",
            "status",
            "extra_data",
            "created_at",
            "updated_at",
        )
        .order_by("-created_at")
    )
    pagination_class = CustomPagination
    serializer_class = AppointmentSerializer
    filter_backends = [django_filters.DjangoFilterBackend, filters.SearchFilter]
    filterset_class = AppointmentFilterSet
    search_fields = ["full_name", "phone"]

    def get_authenticators(self):
        request = getattr(self, "request", None)
        if request is None or request.method == "GET":
            return [TenantJWTAuthentication()]
        return []

    def get_permissions(self):
        request = getattr(self, "request", None)
        if request and request.method == "GET":
            return [IsAuthenticated()]
        return super().get_permissions()

    def perform_create(self, serializer):
        # Save the appointment
        appointment = serializer.save()

        # Send email notifications
        try:
            # Prepare context using centralized utility
            context = get_email_common_context()
            context.update({
                "full_name": appointment.full_name,
                "email": appointment.email,
                "phone": appointment.phone,
                "extra_data": appointment.extra_data,
                "message": appointment.message,
                "date": appointment.date,
                "time": appointment.time,
                "reason": appointment.reason.name if appointment.reason else None,
                "current_year": datetime.now().year,
            })

            # Render Admin Notification HTML
            admin_html = render_to_string(
                "appointment/email/appointment_notification.html", context
            )

            # Send via Resend to Admin
            send_resend_email(
                context["admin_email"],
                f"New Appointment Request: {appointment.full_name}",
                admin_html,
            )

            # --- Send Acknowledgment to User (only if email provided) ---
            if appointment.email:
                try:
                    user_html = render_to_string(
                        "appointment/email/appointment_acknowledgment.html", context
                    )

                    send_resend_email(
                        appointment.email,
                        f"Appointment Requested - {context['store_name']}",
                        user_html,
                    )
                except Exception as user_e:
                    print(
                        f"Failed to send appointment acknowledgment email to user: {user_e}"
                    )

        except Exception as e:
            # Log error but don't fail the request
            print(f"Failed to send appointment notification email: {e}")


class AppointmentRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Appointment.objects.select_related("reason").only(
        "id",
        "full_name",
        "phone",
        "email",
        "extra_data",
        "message",
        "reason__id",
        "reason__name",
        "reason__created_at",
        "reason__updated_at",
        "date",
        "time",
        "status",
        "created_at",
        "updated_at",
    )
    serializer_class = AppointmentSerializer
    authentication_classes = [TenantJWTAuthentication]
    permission_classes = [IsAuthenticated]
