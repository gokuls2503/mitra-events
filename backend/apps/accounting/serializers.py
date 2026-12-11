import datetime
import re

from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import Role

from apps.core.fields import IndianPhoneField, KeepCurrentField, RelativeImageField, clean_gstin
from apps.core.images import clean_bill
from apps.crm.models import Booking, Client, Lead
from apps.crm.serializers import EventTypesFieldsMixin, event_types_field
from apps.operations.models import Vendor

from .models import (
    AccountGroup,
    CompanyProfile,
    Expense,
    Invoice,
    InvoiceItem,
    JournalEntry,
    JournalLine,
    Ledger,
    Quotation,
    QuotationEntry,
    QuotationImage,
    QuotationItem,
    Receipt,
    ReceiptAllocation,
    TaxRate,
)
from .states import STATE_NAMES


class RelativeFileField(serializers.FileField):
    def to_representation(self, value):
        return value.url if value else None


# --- Settings -----------------------------------------------------------------


PAN_RE = re.compile(r"[A-Z]{5}\d{4}[A-Z]")
IFSC_RE = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")
UPI_RE = re.compile(r"[\w.\-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}")
PREFIX_RE = re.compile(r"[A-Z0-9][A-Z0-9-]{0,7}")


def current_fy_start(today: datetime.date) -> datetime.date:
    return datetime.date(today.year if today.month >= 4 else today.year - 1, 4, 1)


def check_document_date(serializer, value, field: str, *, max_days_ahead: int = 0):
    """Dates on accounting documents: not in the future (a quotation may look ahead a little), and
    only the Owner may date one in an earlier financial year, since that changes closed figures and
    the numbering of that year. An unchanged date on an existing document always passes."""
    if value is None or (serializer.instance is not None and getattr(serializer.instance, field) == value):
        return value
    today = timezone.localdate()
    latest = today + datetime.timedelta(days=max_days_ahead)
    if value > latest:
        raise serializers.ValidationError("Can't be a future date." if not max_days_ahead else f"Can't be more than {max_days_ahead} days ahead.")
    fy = current_fy_start(today)
    request = serializer.context.get("request")
    user = getattr(request, "user", None)
    if value < fy and user is not None and getattr(user, "role", None) != Role.OWNER:
        raise serializers.ValidationError(f"Only the owner can use a date in an earlier financial year (before {fy:%d %b %Y}).")
    return value


def _formatted(value: str, pattern: re.Pattern, message: str) -> str:
    value = re.sub(r"\s", "", value).upper()
    if value and not pattern.fullmatch(value):
        raise serializers.ValidationError(message)
    return value


def clean_sac(value: str) -> str:
    """SAC (services) / HSN (goods) code: 4, 6 or 8 digits."""
    value = re.sub(r"\s", "", value or "")
    if value and not re.fullmatch(r"\d{4}|\d{6}|\d{8}", value):
        raise serializers.ValidationError("A SAC/HSN code is 4, 6 or 8 digits, e.g. 998596.")
    return value


class CompanyProfileSerializer(serializers.ModelSerializer):
    state_name = serializers.SerializerMethodField()
    phone = IndianPhoneField(required=False, allow_blank=True, pretty=True, landline=True)
    alt_phone = IndianPhoneField(required=False, allow_blank=True, pretty=True, landline=True)

    class Meta:
        model = CompanyProfile
        exclude = ["id", "created_at"]
        read_only_fields = ["updated_at"]

    def get_state_name(self, obj):
        return STATE_NAMES.get(obj.state_code, "")

    def validate_gstin(self, value):
        return clean_gstin(value)

    def validate_pan(self, value):
        return _formatted(value, PAN_RE, "Enter a valid PAN, e.g. ABCDE1234F.")

    def validate_bank_ifsc(self, value):
        return _formatted(value, IFSC_RE, "Enter a valid 11-character IFSC, e.g. SBIN0001234.")

    def validate_bank_account_number(self, value):
        value = re.sub(r"[\s-]", "", value)
        if value and not re.fullmatch(r"\d{9,18}", value):
            raise serializers.ValidationError("A bank account number is 9 to 18 digits.")
        return value

    def validate_upi_id(self, value):
        value = value.strip()
        if value and not UPI_RE.fullmatch(value):
            raise serializers.ValidationError("Enter a valid UPI ID, e.g. mitraevents@okaxis.")
        return value

    def validate_default_sac(self, value):
        return clean_sac(value)

    def validate(self, attrs):
        gstin = attrs.get("gstin", getattr(self.instance, "gstin", ""))
        state = attrs.get("state_code", getattr(self.instance, "state_code", ""))
        pan = attrs.get("pan", getattr(self.instance, "pan", ""))
        if gstin and state and gstin[:2] != state:
            raise serializers.ValidationError({"gstin": f"A GSTIN in state {state} starts with {state}."})
        if gstin and pan and gstin[2:12] != pan:
            raise serializers.ValidationError({"pan": f"This doesn't match the PAN inside the GSTIN ({gstin[2:12]})."})
        for f in ("invoice_prefix", "quotation_prefix", "receipt_prefix", "expense_prefix", "voucher_prefix"):
            if f in attrs:
                attrs[f] = attrs[f].strip().upper()
                if not PREFIX_RE.fullmatch(attrs[f]):
                    raise serializers.ValidationError({f: "Use letters, numbers or '-' only, no spaces, e.g. INV."})
        return attrs


MAX_GST = Decimal("28")  # the highest GST slab


class TaxRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxRate
        fields = ["id", "name", "rate", "is_active"]
        extra_kwargs = {"rate": {"min_value": Decimal("0"), "max_value": MAX_GST}}


class AccountGroupSerializer(serializers.ModelSerializer):
    nature_label = serializers.CharField(source="get_nature_display", read_only=True)
    parent_name = serializers.CharField(source="parent.name", read_only=True, default=None)

    class Meta:
        model = AccountGroup
        fields = ["id", "name", "parent", "parent_name", "nature", "nature_label", "is_system", "order"]
        read_only_fields = ["is_system", "nature"]

    def validate(self, attrs):
        if not attrs.get("parent"):
            raise serializers.ValidationError({"parent": "New groups go under an existing group."})
        return attrs

    def create(self, validated_data):
        validated_data["nature"] = validated_data["parent"].nature
        return super().create(validated_data)


# --- Ledgers -----------------------------------------------------------------------


class LedgerSerializer(serializers.ModelSerializer):
    group_name = serializers.CharField(source="group.name", read_only=True)
    nature = serializers.CharField(source="group.nature", read_only=True)
    balance = serializers.SerializerMethodField()
    is_system = serializers.SerializerMethodField()

    class Meta:
        model = Ledger
        fields = [
            "id",
            "name",
            "group",
            "group_name",
            "nature",
            "system_code",
            "client",
            "vendor",
            "opening_balance",
            "gstin",
            "bank_details",
            "is_active",
            "balance",
            "is_system",
        ]
        read_only_fields = ["system_code", "client", "vendor"]

    def get_balance(self, obj):
        balances = self.context.get("balances")
        if balances is None:
            return None
        amount = balances.get(obj.id, obj.opening_balance)
        return {"amount": abs(amount), "side": "Dr" if amount >= 0 else "Cr"}

    def get_is_system(self, obj):
        return bool(obj.system_code)

    def validate_gstin(self, value):
        return clean_gstin(value)

    def validate(self, attrs):
        if self.instance and self.instance.system_code and "group" in attrs and attrs["group"] != self.instance.group:
            raise serializers.ValidationError({"group": "System ledgers can't move to another group."})
        # Invoices, receipts, GST and round-off post to these automatically; switching one off breaks them.
        if self.instance and self.instance.system_code and attrs.get("is_active") is False:
            raise serializers.ValidationError({"is_active": "System ledgers are used automatically and can't be made inactive."})
        return attrs


# --- Line items & sales documents ------------------------------------------------------


class ItemSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=1000)
    sac = serializers.CharField(max_length=8, required=False, allow_blank=True, default="")
    quantity = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    unit = serializers.CharField(max_length=20, required=False, allow_blank=True, default="Nos")
    rate = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))
    discount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False, default=Decimal("0"))
    tax_rate = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=MAX_GST)
    # Read-only computed values
    taxable_amount = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    cgst = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    sgst = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    igst = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    def validate_sac(self, value):
        return clean_sac(value)


TOTAL_FIELDS = ["subtotal", "discount_total", "taxable_total", "cgst_total", "sgst_total", "igst_total", "round_off", "total"]


class SalesDocumentSerializer(serializers.ModelSerializer):
    items = ItemSerializer(many=True)
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all())
    booking = serializers.PrimaryKeyRelatedField(queryset=Booking.objects.all(), required=False, allow_null=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    client_phone = serializers.CharField(source="client.phone", read_only=True)
    # Number for this document only; blank means the client's own number.
    phone = IndianPhoneField(required=False, allow_blank=True)
    client_gstin = serializers.CharField(source="client.gstin", read_only=True)
    booking_title = serializers.CharField(source="booking.title", read_only=True, default=None)
    booking_number = serializers.CharField(source="booking.number", read_only=True, default=None)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    place_of_supply_name = serializers.SerializerMethodField()

    def get_place_of_supply_name(self, obj):
        return STATE_NAMES.get(obj.place_of_supply, "")

    def validate(self, attrs):
        booking, client = attrs.get("booking"), attrs.get("client", getattr(self.instance, "client", None))
        if booking and client and booking.client_id != client.id:
            raise serializers.ValidationError({"booking": "That event belongs to a different client."})
        return attrs


class QuotationImageSerializer(serializers.ModelSerializer):
    image = RelativeImageField(read_only=True)

    class Meta:
        model = QuotationImage
        fields = ["id", "image", "kind"]


class QuotationEntrySerializer(serializers.Serializer):
    """A quotation row. On save, `id` keeps an existing row (and its photos); `clear_images` lists
    the photo slots (1-3) to empty. Photos themselves are uploaded per row and slot after saving.
    `images` is always three slots, each a URL or null."""

    id = serializers.IntegerField(required=False)
    description = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="", trim_whitespace=True)
    rate = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), required=False, allow_null=True, default=None)
    clear_image = serializers.BooleanField(required=False, default=False, write_only=True)  # = clear_images [1]
    clear_images = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=3), required=False, default=list, write_only=True, max_length=3)
    image = RelativeImageField(read_only=True)
    images = serializers.SerializerMethodField()
    # Printed size of each photo in cm (owner only; blank = standard size). The page is 17 cm wide.
    photo_width = serializers.DecimalField(max_digits=4, decimal_places=1, min_value=Decimal("1"), max_value=Decimal("17"), required=False, allow_null=True, default=None)
    photo_height = serializers.DecimalField(max_digits=4, decimal_places=1, min_value=Decimal("1"), max_value=Decimal("20"), required=False, allow_null=True, default=None)

    def validate(self, attrs):
        if (attrs.get("photo_width") is None) != (attrs.get("photo_height") is None):
            raise serializers.ValidationError("Give the photo size as both width and height, or leave both blank.")
        return attrs

    def get_images(self, entry):
        return [f.url if f else None for f in (getattr(entry, s) for s in QuotationEntry.PHOTO_SLOTS)]


class QuotationSerializer(EventTypesFieldsMixin, SalesDocumentSerializer):
    # From a lead, the client may be left out: the lead's client is found or created on save.
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all(), required=False)
    # The older GST line format; new quotations send `entries` instead.
    items = ItemSerializer(many=True, required=False)
    entries = QuotationEntrySerializer(many=True, required=False, max_length=200)
    lead = serializers.PrimaryKeyRelatedField(queryset=Lead.objects.all(), required=False, allow_null=True)
    lead_name = serializers.CharField(source="lead.name", read_only=True, default=None)
    event_types = event_types_field()
    event_type_label = serializers.CharField(source="event_types_label", read_only=True)
    images = QuotationImageSerializer(many=True, read_only=True)
    # The invoice made from this quotation (not cancelled), if any.
    invoice = serializers.SerializerMethodField()

    def get_invoice(self, q):
        inv = next((i for i in q.invoices.all() if i.status != Invoice.Status.CANCELLED), None)
        return {"id": inv.id, "number": inv.number, "status": inv.status} if inv else None

    def validate(self, attrs):
        attrs = self.sync_event_types(super().validate(attrs))
        if not self.instance and not attrs.get("client") and not attrs.get("lead"):
            raise serializers.ValidationError({"client": "Choose a client."})
        if "lead" in attrs and self.instance and self.instance.lead_id and attrs["lead"] != self.instance.lead:
            raise serializers.ValidationError({"lead": "A quotation can't move to another lead."})
        return attrs

    def validate_date(self, value):
        return check_document_date(self, value, "date", max_days_ahead=90)

    class Meta:
        model = Quotation
        fields = [
            "id", "number", "client", "client_name", "client_phone", "phone", "client_gstin", "booking", "booking_title", "booking_number",
            "lead", "lead_name", "event_type", "event_types", "event_type_label", "date", "valid_until", "status", "status_label", "place_of_supply", "place_of_supply_name",
            "venue", "notes", "terms", "items", "entries", "images", "invoice", *TOTAL_FIELDS, "created_at",
        ]
        read_only_fields = ["number", "status", *TOTAL_FIELDS, "created_at"]
        extra_kwargs = {"date": {"required": False}, "terms": {"required": False}}


class AllocationReadSerializer(serializers.ModelSerializer):
    receipt_number = serializers.CharField(source="receipt.number", read_only=True)
    receipt_date = serializers.DateField(source="receipt.date", read_only=True)
    receipt_cancelled = serializers.BooleanField(source="receipt.is_cancelled", read_only=True)
    invoice_number = serializers.CharField(source="invoice.number", read_only=True)

    class Meta:
        model = ReceiptAllocation
        fields = ["id", "receipt", "receipt_number", "receipt_date", "receipt_cancelled", "invoice", "invoice_number", "amount"]


class InvoiceItemSerializer(ItemSerializer):
    """An invoice line; lines made from a quotation row also carry its photos and printed size."""

    id = serializers.IntegerField(read_only=True)
    source_entry = serializers.IntegerField(source="source_entry_id", read_only=True, allow_null=True)
    images = serializers.SerializerMethodField()
    photo_width = serializers.DecimalField(max_digits=4, decimal_places=1, read_only=True, allow_null=True)
    photo_height = serializers.DecimalField(max_digits=4, decimal_places=1, read_only=True, allow_null=True)

    def get_images(self, item):
        if not hasattr(item, "PHOTO_SLOTS"):
            return [None] * 3
        return [f.url if f else None for f in (getattr(item, s) for s in item.PHOTO_SLOTS)]


class InvoiceRowSerializer(serializers.Serializer):
    entry = serializers.IntegerField()
    # The row's photo slots (1-3) to print on the invoice; left out = all of its photos.
    photos = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=3), required=False, allow_null=True, default=None, max_length=3)
    description = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    rate = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))


class InvoiceFromQuotationSerializer(serializers.Serializer):
    """The rows picked from a quotation (in print order), the rate billed for each, one discount."""

    rows = InvoiceRowSerializer(many=True, max_length=200)
    discount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0"), required=False, default=Decimal("0"))
    invoice_date = serializers.DateField(required=False)
    due_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class InvoiceSerializer(SalesDocumentSerializer):
    items = InvoiceItemSerializer(many=True)
    balance_due = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    allocations = AllocationReadSerializer(many=True, read_only=True)
    quotation_number = serializers.CharField(source="quotation.number", read_only=True, default=None)

    class Meta:
        model = Invoice
        fields = [
            "id", "number", "client", "client_name", "client_phone", "phone", "client_gstin", "booking", "booking_title", "booking_number",
            "quotation", "quotation_number", "invoice_date", "due_date", "status", "status_label",
            "place_of_supply", "place_of_supply_name", "notes", "terms", "items", *TOTAL_FIELDS,
            "amount_paid", "balance_due", "billing_name", "billing_address", "billing_gstin", "billing_phone",
            "issued_at", "cancel_reason", "allocations", "created_at", "from_rows",
        ]
        read_only_fields = [
            "number", "status", "quotation", *TOTAL_FIELDS, "amount_paid", "billing_name", "billing_address",
            "billing_gstin", "billing_phone", "issued_at", "cancel_reason", "created_at", "from_rows",
        ]
        extra_kwargs = {"invoice_date": {"required": False}, "terms": {"required": False}}

    def validate_invoice_date(self, value):
        return check_document_date(self, value, "invoice_date")


# --- Receipts ---------------------------------------------------------------------------

class AllocationInputSerializer(serializers.Serializer):
    invoice = serializers.PrimaryKeyRelatedField(queryset=Invoice.objects.all())
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))


class ReceiptSerializer(serializers.ModelSerializer):
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all())
    booking = serializers.PrimaryKeyRelatedField(queryset=Booking.objects.all(), required=False, allow_null=True)
    deposit_to = serializers.PrimaryKeyRelatedField(queryset=Ledger.objects.filter(is_active=True))
    allocations = AllocationReadSerializer(many=True, read_only=True)
    apply_to = AllocationInputSerializer(many=True, write_only=True, required=False)
    client_name = serializers.CharField(source="client.name", read_only=True)
    deposit_to_name = serializers.CharField(source="deposit_to.name", read_only=True)
    mode_label = serializers.CharField(source="get_mode_display", read_only=True)
    booking_title = serializers.CharField(source="booking.title", read_only=True, default=None)
    allocated = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    unapplied = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Receipt
        fields = [
            "id", "number", "client", "client_name", "booking", "booking_title", "date", "amount", "mode", "mode_label",
            "deposit_to", "deposit_to_name", "reference", "notes", "is_cancelled", "allocations", "apply_to",
            "allocated", "unapplied", "created_at",
        ]
        read_only_fields = ["number", "is_cancelled", "created_at"]
        extra_kwargs = {"date": {"required": False}}

    def validate(self, attrs):
        client = attrs.get("client", getattr(self.instance, "client", None))
        booking = attrs.get("booking", getattr(self.instance, "booking", None))
        if booking and client and booking.client_id != client.id:
            raise serializers.ValidationError({"booking": "That event belongs to a different client."})
        return attrs

    def validate_date(self, value):
        return check_document_date(self, value, "date")


# --- Expenses ------------------------------------------------------------------------------


class ExpenseSerializer(serializers.ModelSerializer):
    # Active ledgers only for new picks; an expense keeps a ledger deactivated after it was recorded.
    expense_ledger = KeepCurrentField(Ledger.objects.filter(is_active=True), "expense_ledger")
    paid_from = KeepCurrentField(Ledger.objects.filter(is_active=True), "paid_from", required=False, allow_null=True)
    vendor = serializers.PrimaryKeyRelatedField(queryset=Vendor.objects.all(), required=False, allow_null=True)
    booking = serializers.PrimaryKeyRelatedField(queryset=Booking.objects.all(), required=False, allow_null=True)
    attachment = RelativeFileField(required=False, allow_null=True)
    expense_ledger_name = serializers.CharField(source="expense_ledger.name", read_only=True)
    paid_from_name = serializers.CharField(source="paid_from.name", read_only=True, default=None)
    vendor_name = serializers.CharField(source="vendor.name", read_only=True, default=None)
    booking_title = serializers.CharField(source="booking.title", read_only=True, default=None)

    class Meta:
        model = Expense
        fields = [
            "id", "number", "date", "expense_ledger", "expense_ledger_name", "vendor", "vendor_name", "booking",
            "booking_title", "description", "bill_number", "amount", "tax_rate", "is_interstate", "cgst", "sgst",
            "igst", "total", "paid_from", "paid_from_name", "attachment", "is_cancelled", "created_at",
        ]
        read_only_fields = ["number", "cgst", "sgst", "igst", "total", "is_cancelled", "created_at"]
        extra_kwargs = {"tax_rate": {"min_value": Decimal("0"), "max_value": MAX_GST}}

    def validate_date(self, value):
        return check_document_date(self, value, "date")

    def validate_vendor(self, vendor):
        # An inactive vendor stays on their old bills, but can't be picked for a new one.
        if vendor and not vendor.is_active and getattr(self.instance, "vendor_id", None) != vendor.id:
            raise serializers.ValidationError("This vendor is inactive. Mark them active again to record a new bill.")
        return vendor

    def validate_attachment(self, f):
        if not f:
            return f
        if f.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("Attachment must be under 10 MB.")
        try:
            return clean_bill(f)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)


# --- Vouchers ---------------------------------------------------------------------------------


class JournalLineSerializer(serializers.ModelSerializer):
    ledger = serializers.PrimaryKeyRelatedField(queryset=Ledger.objects.filter(is_active=True))
    ledger_name = serializers.CharField(source="ledger.name", read_only=True)

    class Meta:
        model = JournalLine
        fields = ["id", "ledger", "ledger_name", "debit", "credit", "note"]


class JournalEntrySerializer(serializers.ModelSerializer):
    lines = JournalLineSerializer(many=True)
    voucher_type_label = serializers.CharField(source="get_voucher_type_display", read_only=True)
    source = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()

    class Meta:
        model = JournalEntry
        fields = [
            "id", "number", "date", "voucher_type", "voucher_type_label", "narration", "is_manual", "is_cancelled",
            "lines", "source", "total", "created_at",
        ]
        read_only_fields = ["number", "is_manual", "is_cancelled", "created_at"]

    def validate_date(self, value):
        return check_document_date(self, value, "date")

    def get_total(self, obj):
        return sum((l.debit for l in obj.lines.all()), Decimal("0"))

    def get_source(self, obj):
        """Which document posted this entry, so the day book can link to it."""
        for kind in ("invoice", "receipt", "expense"):
            doc = getattr(obj, kind, None)  # missing reverse one-to-one raises an AttributeError subclass
            if doc is not None:
                return {"kind": kind, "id": doc.id}
        return None
