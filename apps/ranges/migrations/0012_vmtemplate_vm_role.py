from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ranges', '0011_vmtemplatenetwork_firewall'),
    ]

    operations = [
        migrations.AddField(
            model_name='vmtemplate',
            name='vm_role',
            field=models.CharField(
                choices=[
                    ('standard', 'Standard VM'),
                    ('gray_matter', 'Gray-Matter WAN Appliance'),
                    ('ghosts', 'GHOSTS NPC Server'),
                ],
                default='standard',
                help_text='Special appliance role for automated wiring and status checks',
                max_length=32,
            ),
        ),
    ]
