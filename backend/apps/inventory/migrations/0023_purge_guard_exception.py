"""USR-04: the group-move guard allows DELETE only inside a customer purge, and only for that customer.

The purge job sets the transaction-local setting ``okp.purge_customer`` to the customer id before deleting. Any
other DELETE (or a purge flag for a different customer) is still refused. Reverse restores the original guard.
"""

import importlib

from django.db import migrations

_original = importlib.import_module("apps.inventory.migrations.0010_guard_group_moves").FORWARD
ORIGINAL = _original.split("CREATE TRIGGER")[0].replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)

_DELETE_BLOCK = """    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Group move proposals are retained audit records';
    END IF;"""
_PURGE_DELETE_BLOCK = """    IF TG_OP = 'DELETE' THEN
        IF current_setting('okp.purge_customer', true) = OLD.customer_id::text THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'Group move proposals are retained audit records';
    END IF;"""
assert _DELETE_BLOCK in ORIGINAL
PURGE = ORIGINAL.replace(_DELETE_BLOCK, _PURGE_DELETE_BLOCK)


class Migration(migrations.Migration):
    dependencies = [("inventory", "0022_durable_move_batches")]
    operations = [migrations.RunSQL(PURGE, ORIGINAL)]
