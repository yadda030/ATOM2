from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('config_server', '0005_delete_deployedvmvariable'),
    ]

    operations = [
        migrations.AddField(
            model_name='machineconfig',
            name='checkin_log',
            field=models.TextField(
                blank=True,
                default='',
                help_text='Optional output/error log reported by VM',
            ),
        ),
        migrations.AddField(
            model_name='machineconfig',
            name='checkin_status',
            field=models.CharField(
                choices=[
                    ('pending', 'Pending'),
                    ('running', 'Running'),
                    ('success', 'Success'),
                    ('failed', 'Failed'),
                ],
                default='pending',
                max_length=20,
            ),
        ),
    ]
