import datetime

from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import Role, User
from apps.accounts.serializers import UserMiniSerializer
from apps.core.choices import EventType
from apps.core.fields import GstinField, IndianPhoneField, KeepCurrentField, clean_gstin
from apps.website.models import Package

from .models import Booking, Client, FollowUp, Lead, LeadActivity, Venue


# Users who can own leads / coordinate events.
assignable_users = User.objects.filter(is_active=True, role__in=[Role.OWNER, Role.MANAGER, Role.STAFF])


class CoordinatorField(serializers.PrimaryKeyRelatedField):
    """An active team member — or the one already set, so a coordinator who has since been
    deactivated doesn't block saving the lead or booking they were on."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        super().__init__(queryset=assignable_users, **kwargs)

    def get_queryset(self):
        current = getattr(self.root.instance, "coordinator_id", None) or self.context.get("current_coordinator")
        if current:
            return User.objects.filter(Q(pk__in=assignable_users) | Q(pk=current))
        return assignable_users


class ClientSerializer(serializers.ModelSerializer):
    lead_count = serializers.IntegerField(read_only=True)
    booking_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Client
        fields = [
            "id",
            "name",
            "phone",
            "alt_phone",
            "email",
            "address",
            "city",
            "gstin",
            "notes",
            "lead_count",
            "booking_count",
            "created_at",
        ]
        read_only_fields = ["created_at"]

    def build_standard_field(self, field_name, model_field):
        cls, kwargs = super().build_standard_field(field_name, model_field)
        if field_name in ("phone", "alt_phone"):
            cls = IndianPhoneField
            kwargs.pop("max_length", None)
        return cls, kwargs

    def validate_gstin(self, value):
        return clean_gstin(value)


class VenueSerializer(serializers.ModelSerializer):
    # A hall's in-charge may give a mobile or the hall's landline.
    incharge_phone = IndianPhoneField(required=False, allow_blank=True, landline=True)
    lead_count = serializers.IntegerField(read_only=True, default=0)
    won_count = serializers.IntegerField(read_only=True, default=0)
    lost_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Venue
        fields = [
            "id", "name", "incharge_name", "incharge_phone", "place", "notes",
            "lead_count", "won_count", "lost_count", "created_at",
        ]
        read_only_fields = ["created_at"]

    def validate_name(self, value):
        value = " ".join(value.split())
        clash = Venue.objects.filter(name__iexact=value).exclude(pk=getattr(self.instance, "pk", None))
        if clash.exists():
            raise serializers.ValidationError("A venue with this name already exists.")
        return value


class EventTypesFieldsMixin:
    """`event_types` (ordered picks) decides `event_type` (the first); setting only
    `event_type` still works. `event_type_label` lists them all: "Engagement, Wedding"."""

    require_event_type = False

    def validate_event_types(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Each event type can only be picked once.")
        if self.require_event_type and not value:
            raise serializers.ValidationError("Pick at least one event type.")
        return value

    def sync_event_types(self, attrs):
        if "event_types" in attrs:
            attrs["event_type"] = attrs["event_types"][0] if attrs["event_types"] else ""
        elif "event_type" in attrs:
            attrs["event_types"] = [attrs["event_type"]] if attrs["event_type"] else []
        return attrs


def event_types_field(**kwargs):
    return serializers.ListField(child=serializers.ChoiceField(choices=EventType.choices), required=False, **kwargs)


class LeadSerializer(EventTypesFieldsMixin, serializers.ModelSerializer):
    phone = IndianPhoneField()
    extra_phones = serializers.ListField(child=IndianPhoneField(), max_length=4, required=False)
    phone_tags = serializers.ListField(child=serializers.ChoiceField(choices=["P", "B", "G", ""], allow_blank=True), max_length=5, required=False)
    coordinator = CoordinatorField()
    coordinator_phone = IndianPhoneField(required=False, allow_blank=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    source_label = serializers.CharField(source="get_source_display", read_only=True)
    event_types = event_types_field()
    # All picked event types, joined in order ("Engagement, Wedding"), so every list and card shows them.
    event_type_label = serializers.CharField(source="event_types_label", read_only=True)
    assigned_to_detail = UserMiniSerializer(source="assigned_to", read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)
    package_name = serializers.CharField(source="package.name", read_only=True, default=None)
    service_name = serializers.CharField(source="service.name", read_only=True, default=None)
    booking = serializers.SerializerMethodField()
    next_follow_up = serializers.SerializerMethodField()

    class Meta:
        model = Lead
        fields = [
            "id",
            "name",
            "phone",
            "extra_phones",
            "phone_tags",
            "email",
            "client",
            "client_name",
            "event_type",
            "event_types",
            "event_type_label",
            "event_date",
            "end_date",
            "start_time",
            "setup_time",
            "setup_date",
            "venue",
            "venue_address",
            "coordinator",
            "coordinator_text",
            "coordinator_phone",
            "guest_count",
            "budget",
            "message",
            "service",
            "service_name",
            "package",
            "package_name",
            "estimate",
            "source",
            "source_label",
            "source_page",
            "status",
            "status_label",
            "status_changed_at",
            "lost_reason",
            "assigned_to",
            "assigned_to_detail",
            "booking",
            "next_follow_up",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "client",
            "estimate",
            "source_page",
            "status",
            "status_changed_at",
            "lost_reason",
            "assigned_to",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        self.sync_event_types(attrs)
        phone = attrs.get("phone", getattr(self.instance, "phone", None))
        extra = attrs.get("extra_phones")
        if extra is not None and len({phone, *extra}) != len(extra) + 1:
            raise serializers.ValidationError({"extra_phones": "Each mobile number should be different."})
        if "phone_tags" in attrs or extra is not None:
            # Exactly one tag per number; missing ones are blank, extra ones dropped.
            count = 1 + len(extra if extra is not None else getattr(self.instance, "extra_phones", []) or [])
            tags = list(attrs.get("phone_tags", getattr(self.instance, "phone_tags", []) or []))[:count]
            tags += [""] * (count - len(tags))
            if tags.count("P") > 1:
                raise serializers.ValidationError({"phone_tags": "Only one number can be the primary (P)."})
            if "P" in tags and tags.index("P") > 0:
                # The primary number becomes the lead's main number: calls, WhatsApp, the list,
                # duplicate checks and the client made on conversion all use `phone`.
                numbers = [phone, *(extra if extra is not None else self.instance.extra_phones)]
                i = tags.index("P")
                numbers.insert(0, numbers.pop(i))
                tags.insert(0, tags.pop(i))
                attrs["phone"], attrs["extra_phones"] = numbers[0], numbers[1:]
            attrs["phone_tags"] = tags
        start = attrs.get("event_date", getattr(self.instance, "event_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "End date can't be before the event date."})
        check_setup_date(attrs.get("setup_date", getattr(self.instance, "setup_date", None)), start, end)
        # Staff can't enter (or move a lead to) a date that has passed; the owner and managers can,
        # to record past events.
        user = getattr(self.context.get("request"), "user", None)
        new_date = attrs.get("event_date")
        if (
            user is not None and user.role == Role.STAFF and new_date and new_date < timezone.localdate()
            and new_date != getattr(self.instance, "event_date", None)
        ):
            raise serializers.ValidationError({"event_date": "Event date can't be in the past."})
        return attrs

    def get_booking(self, lead):
        booking = getattr(lead, "booking", None)
        return {"id": booking.id, "number": booking.number} if booking else None

    def get_next_follow_up(self, lead):
        # Uses the prefetched `open_follow_ups` when the view provides it.
        pending = getattr(lead, "open_follow_ups", None)
        if pending is None:
            pending = list(lead.follow_ups.filter(completed_at__isnull=True).order_by("due_at")[:1])
        return pending[0].due_at if pending else None


class LeadCreateSerializer(LeadSerializer):
    """Staff entering a phone/walk-in enquiry may also pick the owner."""

    assigned_to = serializers.PrimaryKeyRelatedField(queryset=assignable_users, required=False, allow_null=True)
    # The stage the enquiry is already at. Won confirms the booking straight away, so it needs
    # what Confirm booking needs.
    status = serializers.ChoiceField(choices=Lead.Status.choices, required=False)
    lost_reason = serializers.CharField(required=False, allow_blank=True, max_length=200)

    class Meta(LeadSerializer.Meta):
        read_only_fields = [f for f in LeadSerializer.Meta.read_only_fields if f not in ("assigned_to", "status", "lost_reason")]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        status = attrs.get("status", Lead.Status.NEW)
        if status == Lead.Status.LOST and not attrs.get("lost_reason", "").strip():
            raise serializers.ValidationError({"lost_reason": "Please say why the lead was lost."})
        if status == Lead.Status.WON:
            missing = {
                "event_types": "Pick at least one event type." if not attrs.get("event_types") else None,
                "event_date": "Event date is needed to confirm the booking." if not attrs.get("event_date") else None,
                "venue": "Venue is needed to confirm the booking." if not attrs.get("venue", "").strip() else None,
            }
            if errors := {k: v for k, v in missing.items() if v}:
                raise serializers.ValidationError(errors)
        return attrs


class StatusChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Lead.Status.choices)
    lost_reason = serializers.CharField(required=False, allow_blank=True, max_length=200)
    note = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class AssignSerializer(serializers.Serializer):
    assigned_to = serializers.PrimaryKeyRelatedField(queryset=assignable_users, allow_null=True)


class LeadActivitySerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True, default=None)

    class Meta:
        model = LeadActivity
        fields = ["id", "kind", "kind_label", "text", "created_by_name", "created_at"]
        read_only_fields = ["created_at"]

    def validate_kind(self, value):
        if value not in LeadActivity.MANUAL_KINDS:
            raise serializers.ValidationError("Only notes, calls, WhatsApp and meetings can be logged by hand.")
        return value

    def validate_text(self, value):
        if not value.strip():
            raise serializers.ValidationError("Write something.")
        return value.strip()


class FollowUpSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    lead_name = serializers.CharField(source="lead.name", read_only=True)
    lead_phone = serializers.CharField(source="lead.phone", read_only=True)
    lead_status = serializers.CharField(source="lead.status", read_only=True)
    assigned_to = KeepCurrentField(assignable_users, "assigned_to", required=False, allow_null=True)
    assigned_to_name = serializers.CharField(source="assigned_to.full_name", read_only=True, default=None)
    completed_by_name = serializers.CharField(source="completed_by.full_name", read_only=True, default=None)
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = FollowUp
        fields = [
            "id",
            "lead",
            "lead_name",
            "lead_phone",
            "lead_status",
            "due_at",
            "kind",
            "kind_label",
            "notes",
            "assigned_to",
            "assigned_to_name",
            "completed_at",
            "completed_by_name",
            "outcome",
            "is_overdue",
            "created_at",
        ]
        read_only_fields = ["completed_at", "outcome", "created_at"]

    def get_is_overdue(self, obj):
        return obj.completed_at is None and obj.due_at < timezone.now()

    def validate_lead(self, lead):
        if self.instance and self.instance.lead_id != lead.id:
            raise serializers.ValidationError("A follow-up can't be moved to another lead.")
        if not lead.is_open:
            raise serializers.ValidationError("This lead is closed; reopen it to schedule follow-ups.")
        return lead

    def validate_due_at(self, value):
        # A few minutes' grace, so "now" picked on a slow phone still counts.
        unchanged = self.instance is not None and value == self.instance.due_at
        if not unchanged and value < timezone.now() - datetime.timedelta(minutes=10):
            raise serializers.ValidationError("A follow-up can't be scheduled in the past.")
        return value


class CompleteFollowUpSerializer(serializers.Serializer):
    outcome = serializers.CharField(required=False, allow_blank=True, max_length=300)


class BookingSerializer(EventTypesFieldsMixin, serializers.ModelSerializer):
    require_event_type = True
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    event_types = event_types_field()
    event_type_label = serializers.CharField(source="event_types_label", read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    client_phone = serializers.CharField(source="client.phone", read_only=True)
    coordinator = CoordinatorField()
    coordinator_name = serializers.CharField(source="coordinator.full_name", read_only=True, default=None)
    coordinator_phone = IndianPhoneField(required=False, allow_blank=True)
    package = serializers.PrimaryKeyRelatedField(queryset=Package.objects.all(), required=False, allow_null=True)
    package_name = serializers.CharField(source="package.name", read_only=True, default=None)
    lead_id = serializers.IntegerField(source="lead.id", read_only=True, default=None)
    approved_quotation = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = [
            "id",
            "number",
            "client",
            "client_name",
            "client_phone",
            "lead_id",
            "title",
            "event_type",
            "event_types",
            "event_type_label",
            "package",
            "package_name",
            "event_date",
            "end_date",
            "start_time",
            "setup_date",
            "setup_time",
            "venue",
            "venue_address",
            "guest_count",
            "agreed_amount",
            "approved_quotation",
            "status",
            "status_label",
            "coordinator",
            "coordinator_name",
            "coordinator_text",
            "coordinator_phone",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["number", "created_at", "updated_at"]
        extra_kwargs = {"event_type": {"required": False}}

    def validate(self, attrs):
        self.sync_event_types(attrs)
        if not self.instance and not attrs.get("event_type"):
            raise serializers.ValidationError({"event_types": "Pick at least one event type."})
        start = attrs.get("event_date", getattr(self.instance, "event_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "End date can't be before the event date."})
        check_setup_date(attrs.get("setup_date", getattr(self.instance, "setup_date", None)), start, end)
        if self.instance and "client" in attrs and attrs["client"] != self.instance.client:
            raise serializers.ValidationError({"client": "A booking can't be moved to another client."})
        if self.instance and attrs.get("status") == Booking.Status.CANCELLED and self.instance.status != Booking.Status.CANCELLED:
            self.check_no_money_owed(self.instance)
        return attrs

    @staticmethod
    def check_no_money_owed(booking):
        """An event can't be cancelled while an issued invoice for it is still unpaid — otherwise the
        client stays in the books as owing money for an event that isn't happening."""
        from django.db.models import F

        from apps.accounting.models import Invoice  # accounting builds on crm, not vice versa

        owed = Invoice.objects.filter(booking=booking, status__in=[Invoice.Status.ISSUED, Invoice.Status.PARTIALLY_PAID], amount_paid__lt=F("total"))
        if owed.exists():
            numbers = ", ".join(owed.values_list("number", flat=True))
            raise serializers.ValidationError(
                {"status": f"Invoice {numbers} for this event is still unpaid. Cancel the invoice (or record the payment) first, then cancel the event."}
            )

    def get_approved_quotation(self, booking):
        """The latest quotation the client accepted (or that became an invoice), made for this
        event or for its enquiry before it was converted. Its total includes GST."""
        from apps.accounting.models import Quotation  # accounting builds on crm, not vice versa

        q = (
            Quotation.objects.filter(status__in=[Quotation.Status.ACCEPTED, Quotation.Status.INVOICED])
            .filter(Q(booking=booking) | Q(lead_id=booking.lead_id) if booking.lead_id else Q(booking=booking))
            .only("id", "number", "total")
            .first()
        )
        return {"id": q.id, "number": q.number, "total": str(q.total)} if q else None


def check_setup_date(setup_date, event_date, end_date):
    if setup_date and event_date and setup_date > (end_date or event_date):
        raise serializers.ValidationError({"setup_date": "Decoration can't start after the event."})


class ConvertLeadSerializer(EventTypesFieldsMixin, serializers.Serializer):
    """Booking details + optional client details captured while converting."""

    require_event_type = True
    title = serializers.CharField(max_length=160)
    event_type = serializers.ChoiceField(choices=Booking._meta.get_field("event_type").choices, required=False)
    event_types = event_types_field()
    package = serializers.PrimaryKeyRelatedField(queryset=Package.objects.all(), required=False, allow_null=True)
    event_date = serializers.DateField()
    end_date = serializers.DateField(required=False, allow_null=True)
    start_time = serializers.TimeField(required=False, allow_null=True)
    setup_date = serializers.DateField(required=False, allow_null=True)
    setup_time = serializers.TimeField(required=False, allow_null=True)
    venue = serializers.CharField(max_length=200)
    venue_address = serializers.CharField(required=False, allow_blank=True, max_length=500)
    guest_count = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=100000)
    agreed_amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=0)
    coordinator = CoordinatorField()
    coordinator_text = serializers.CharField(required=False, allow_blank=True, max_length=120)
    coordinator_phone = IndianPhoneField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)

    client_name = serializers.CharField(required=False, allow_blank=True, max_length=120)
    client_email = serializers.EmailField(required=False, allow_blank=True)
    client_address = serializers.CharField(required=False, allow_blank=True, max_length=500)
    client_gstin = GstinField()

    def validate(self, attrs):
        self.sync_event_types(attrs)
        if not attrs.get("event_type"):
            raise serializers.ValidationError({"event_types": "Pick at least one event type."})
        if attrs.get("end_date") and attrs["end_date"] < attrs["event_date"]:
            raise serializers.ValidationError({"end_date": "End date can't be before the event date."})
        check_setup_date(attrs.get("setup_date"), attrs["event_date"], attrs.get("end_date"))
        return attrs

    def split(self):
        data = dict(self.validated_data)
        client = {
            "name": data.pop("client_name", ""),
            "email": data.pop("client_email", ""),
            "address": data.pop("client_address", ""),
            "gstin": data.pop("client_gstin", "").upper(),
        }
        return client, data
