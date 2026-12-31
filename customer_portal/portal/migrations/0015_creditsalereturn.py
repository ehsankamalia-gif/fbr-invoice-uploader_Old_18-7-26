from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0014_appconfiguration'),
    ]

    operations = [
        migrations.CreateModel(
            name='CreditSaleReturn',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('old', 'Old Running Credit'), ('finance', 'Finance')], max_length=20)),
                ('sale_id', models.IntegerField()),
                ('sale_label', models.CharField(blank=True, default='', max_length=50)),
                ('customer_id', models.IntegerField()),
                ('customer_name', models.CharField(max_length=100)),
                ('chassis_number', models.CharField(max_length=50, unique=True)),
                ('model', models.CharField(blank=True, default='', max_length=50)),
                ('color', models.CharField(blank=True, default='', max_length=30)),
                ('credit_price', models.FloatField(default=0.0)),
                ('remaining_reversed', models.FloatField(default=0.0)),
                ('amount_paid', models.FloatField(default=0.0)),
                ('reason', models.CharField(blank=True, default='', max_length=255)),
                ('return_date', models.DateTimeField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('created_by_id', models.IntegerField(blank=True, null=True)),
            ],
            options={
                'db_table': 'portal_credit_sale_returns',
                'ordering': ['-return_date', '-id'],
            },
        ),
    ]
