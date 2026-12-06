"""Only custom reports can be shared (stage 7 review): unshare any fixed-type definition shared before."""

from django.db import migrations


def unshare_fixed(apps, schema_editor):
    apps.get_model("reporting", "ReportDefinition").objects.filter(shared=True).exclude(report_type="custom").update(
        shared=False
    )


class Migration(migrations.Migration):
    dependencies = [("reporting", "0007_report_definition_shared")]
    operations = [migrations.RunPython(unshare_fixed, migrations.RunPython.noop)]
