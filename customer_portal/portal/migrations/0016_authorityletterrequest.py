from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0015_creditsalereturn'),
    ]

    operations = [
        migrations.CreateModel(
            name='AuthorityLetterRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('customer_id', models.IntegerField()),
                ('customer_account_name', models.CharField(max_length=100)),
                ('chassis_number', models.CharField(max_length=50)),
                ('engine_number', models.CharField(max_length=50)),
                ('name', models.CharField(max_length=150)),
                ('father_name', models.CharField(max_length=150)),
                ('address', models.CharField(max_length=255)),
                ('phone', models.CharField(blank=True, default='', max_length=20)),
                ('status', models.CharField(choices=[('PENDING', 'Pending'), ('ISSUED', 'Issued')], default='PENDING', max_length=20)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('seen_at', models.DateTimeField(blank=True, null=True)),
                ('issued_at', models.DateTimeField(blank=True, null=True)),
                ('issued_by_id', models.IntegerField(blank=True, null=True)),
            ],
            options={
                'db_table': 'portal_authority_letter_requests',
                'ordering': ['-created_at', '-id'],
            },
        ),
    ]
