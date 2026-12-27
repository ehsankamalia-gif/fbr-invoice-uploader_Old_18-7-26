from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0013_backup_modules'),
    ]

    operations = [
        migrations.CreateModel(
            name='AppConfiguration',
            fields=[
                ('id', models.IntegerField(primary_key=True, serialize=False)),
                ('address_shortcodes', models.JSONField(blank=True, null=True)),
            ],
            options={
                'db_table': 'app_configurations',
                'managed': False,
            },
        ),
    ]
