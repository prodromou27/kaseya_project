"""DSH-01: the built-in permission sets gain the Dashboards feature, as their roles do (see accounts.features)."""

from django.db import migrations

LEVELS = {"Technician": "act", "Senior technician": "act", "Customer administrator": "approve"}


def add(apps, schema_editor):
    PermissionSet = apps.get_model("accounts", "PermissionSet")
    for s in PermissionSet.objects.filter(builtin=True, name__in=list(LEVELS)):
        s.levels = {**s.levels, "dashboards": LEVELS[s.name]}
        s.save(update_fields=["levels"])


def remove(apps, schema_editor):
    PermissionSet = apps.get_model("accounts", "PermissionSet")
    for s in PermissionSet.objects.all():
        if "dashboards" in s.levels:
            s.levels = {k: v for k, v in s.levels.items() if k != "dashboards"}
            s.save(update_fields=["levels"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0005_user_deleted_at")]
    operations = [migrations.RunPython(add, remove)]
