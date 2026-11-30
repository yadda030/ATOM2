from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ranges', '0010_alter_vmtemplatenetwork_interface_index_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='vmtemplatenetwork',
            name='firewall',
            field=models.BooleanField(
                default=True,
                help_text='Enable Proxmox NIC firewall (disable for WAN/router/AnyIP appliances)',
            ),
        ),
    ]
