#
# SPDX-License-Identifier: Apache-2.0
#
from django.db import migrations, models


def convert_blank_msp_ids_to_null(apps, schema_editor):
    Organization = apps.get_model("organization", "Organization")
    organizations = Organization.objects.using(schema_editor.connection.alias)
    organizations.filter(msp_id="").update(msp_id=None)


class Migration(migrations.Migration):

    dependencies = [
        ("organization", "0003_alter_organization_agent_url"),
    ]

    operations = [
        migrations.AlterField(
            model_name="organization",
            name="msp_id",
            field=models.CharField(
                blank=True,
                default=None,
                help_text="Fabric MSP ID",
                max_length=256,
                null=True,
                unique=True,
            ),
        ),
        # The old unique, non-null column cannot hold multiple unset IDs.
        migrations.RunPython(convert_blank_msp_ids_to_null),
    ]
