from django.db import transaction
from django.db.models import ProtectedError
from rest_framework.exceptions import ValidationError


def delete_party(instance, in_use_message: str):
    """Delete a client or vendor, or explain why not.

    Their auto-created account ledger is removed with them if nothing was ever posted to it;
    anything else that still points at them (bills, quotations, receipts, entries) blocks the delete
    with `in_use_message` instead of a server error.
    """
    try:
        with transaction.atomic():
            ledger = getattr(instance, "ledger", None)
            if ledger is not None:
                if ledger.lines.exists():
                    raise ProtectedError(in_use_message, {ledger})
                ledger.delete()
            instance.delete()
    except ProtectedError:
        raise ValidationError(in_use_message)
