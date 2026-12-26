from django.db import migrations


NEW_PERMS = [
    ('view_backup', 'View professional database backups'),
    ('manage_backup', 'Create, restore, and manage database backups'),
]


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0012_communication_modules'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='staffaccess',
            options={
                'default_permissions': (),
                'managed': False,
                'permissions': [
                    ('view_dashboard', 'View admin dashboard'),
                    ('view_customers', 'View customers'),
                    ('view_customer_summary', 'View customer summary'),
                    ('view_sales', 'View credit sales'),
                    ('view_payments', 'View payments'),
                    ('view_inventory', 'View inventory'),
                    ('view_transactions', 'View transaction history'),
                    ('view_portal_accounts', 'View customer portal accounts'),
                    ('manage_portal_accounts', 'Create/reset/block customer portal accounts'),
                    ('view_old_credit_ledger', 'View old running credit ledger'),
                    ('view_finance_credit_ledger', 'View advance separate finance ledger'),
                    ('view_combined_ledger', 'View combined credit ledger'),
                    ('view_spare_ledger', 'View spare parts ledger'),
                    ('export_data', 'Export sales/payments to CSV'),
                    ('manage_customers', 'Add/edit customer records'),
                    ('manage_product_models', 'Add/edit/delete product models'),
                    ('manage_inventory', 'Add/edit/delete motorcycles'),
                    ('manage_finance_sales', 'Add/edit/delete finance credit sales'),
                    ('manage_finance_installments', 'Add/edit/delete finance installments'),
                    ('manage_finance_ledger', 'Add/edit/delete finance ledger entries'),
                    ('view_invoices', 'View submitted sales invoices'),
                    ('create_invoices', 'Create new sales invoices and upload them to FBR'),
                    ('manage_fbr_config', 'View & edit FBR configuration (POS ID, tokens, active environment)'),
                    ('view_prices', 'View motorcycle price list'),
                    ('manage_prices', 'Add/edit motorcycle prices'),
                    ('view_dealers', 'View dealer directory'),
                    ('manage_dealers', 'Add/edit dealer records'),
                    ('view_captured_data', 'View browser-captured customer data'),
                    ('manage_captured_data', 'Soft-delete captured data rows'),
                    ('view_advance_bookings', 'View motorcycle advance bookings'),
                    ('manage_advance_bookings', 'Create/update advance bookings'),
                    ('view_quotations', 'View sales quotations'),
                    ('manage_quotations', 'Create/cancel sales quotations'),
                    ('view_sales_reports', 'View sales & FBR submission reports'),
                    ('view_print_document', 'Lookup and reprint FBR invoices by chassis'),
                    ('view_sms', 'View SMS configuration and campaigns'),
                    ('manage_sms', 'Edit SMS settings and run SMS campaigns'),
                    ('view_whatsapp', 'View WhatsApp connection and campaigns'),
                    ('manage_whatsapp', 'Connect WhatsApp and run WhatsApp campaigns'),
                    *NEW_PERMS,
                ],
            },
        ),
    ]
