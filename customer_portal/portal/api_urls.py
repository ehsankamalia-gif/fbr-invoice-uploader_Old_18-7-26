import logging

from django.urls import path

from . import (
    api_views, api_crud_views, api_fbr_config_views, api_address_shortcode_views, api_invoice_views,
    api_staff_views, api_parity_views, api_credit_sale_views,
    api_inventory_scrape_views, api_organization_views,
    api_authority_letter_views,
)

logger = logging.getLogger(__name__)

urlpatterns = [
    path('auth/session/', api_views.session_view, name='api_session'),
    path('organization/', api_organization_views.organization_branding_view, name='api_organization_branding'),
    path('admin/organization/', api_organization_views.organization_config_view, name='api_organization_config'),
    path('auth/customer/login/', api_views.customer_login_view, name='api_customer_login'),
    path('auth/customer/logout/', api_views.customer_logout_view, name='api_customer_logout'),
    path('auth/staff/login/', api_views.staff_login_view, name='api_staff_login'),
    path('auth/staff/logout/', api_views.staff_logout_view, name='api_staff_logout'),

    path('customer/dashboard/', api_views.customer_dashboard_view, name='api_customer_dashboard'),
    path('customer/loans/<str:loan_type>/<int:loan_id>/', api_views.customer_loan_detail_view, name='api_customer_loan_detail'),
    path('customer/payments/', api_views.customer_payments_view, name='api_customer_payments'),
    path('customer/profile/', api_views.customer_profile_view, name='api_customer_profile'),
    path('customer/motorcycles/', api_views.customer_motorcycles_view, name='api_customer_motorcycles'),
    path('customer/running-ledger/', api_views.customer_running_ledger_view, name='api_customer_running_ledger'),
    path('customer/authority-letter-requests/', api_authority_letter_views.customer_authority_letter_requests_view, name='api_customer_authority_letter_requests'),

    path('admin/dashboard/', api_views.admin_dashboard_view, name='api_admin_dashboard'),
    path('admin/customers/', api_views.admin_customers_view, name='api_admin_customers'),
    path('admin/customer-summary/', api_views.admin_customer_summary_view, name='api_admin_customer_summary'),
    path('admin/customer-summary/<int:customer_id>/', api_views.admin_customer_detail_view, name='api_admin_customer_detail'),
    path('admin/customer-summary/<int:customer_id>/ledger/', api_views.admin_customer_ledger_view, name='api_admin_customer_ledger'),
    path('admin/credit-sale-dashboard/', api_views.admin_credit_sale_dashboard_view, name='api_admin_credit_sale_dashboard'),
    path('admin/bank-statement/', api_views.admin_bank_statement_view, name='api_admin_bank_statement'),
    path('admin/sales/', api_views.admin_sales_view, name='api_admin_sales'),
    path('admin/sales/<str:kind>/<int:sale_id>/', api_views.admin_sale_detail_view, name='api_admin_sale_detail'),
    path('admin/payments/', api_views.admin_payments_view, name='api_admin_payments'),
    path('admin/inventory/', api_views.admin_inventory_view, name='api_admin_inventory'),
    path('admin/transactions/', api_views.admin_transactions_view, name='api_admin_transactions'),
    path('admin/ledgers/old-credit/', api_views.admin_old_credit_ledger_view, name='api_admin_old_credit_ledger'),
    path('admin/ledgers/finance-credit/', api_views.admin_finance_credit_ledger_view, name='api_admin_finance_credit_ledger'),
    path('admin/ledgers/combined/', api_views.admin_combined_ledger_view, name='api_admin_combined_ledger'),
    path('admin/spare-ledger/transactions/', api_views.admin_spare_ledger_transactions_view, name='api_admin_spare_ledger_transactions'),
    path('admin/spare-ledger/monthly-report/', api_views.admin_spare_ledger_monthly_report_view, name='api_admin_spare_ledger_monthly_report'),
    path('admin/spare-ledger/monthly-summary/', api_views.admin_spare_ledger_monthly_summary_view, name='api_admin_spare_ledger_monthly_summary'),
    path('admin/spare-ledger/entry/', api_views.admin_spare_ledger_entry_view, name='api_admin_spare_ledger_entry'),

    # --- Phase 3: admin CRUD ("Manage Data") ---
    path('admin/options/customers/', api_crud_views.customer_options_view, name='api_customer_options'),
    path('admin/options/finance-sales/', api_crud_views.finance_sale_options_view, name='api_finance_sale_options'),

    path('admin/manage/customers/', api_crud_views.CustomerListCreateView.as_view(), name='api_manage_customers'),
    path('admin/manage/customers/<int:pk>/', api_crud_views.CustomerDetailView.as_view(), name='api_manage_customer_detail'),
    path('admin/manage/customers/<int:pk>/toggle-deleted/', api_crud_views.customer_toggle_deleted_view, name='api_manage_customer_toggle_deleted'),
    path('admin/manage/customers/<int:pk>/invoices/', api_crud_views.customer_invoices_view, name='api_manage_customer_invoices'),

    path('admin/manage/product-models/', api_crud_views.ProductModelListCreateView.as_view(), name='api_manage_product_models'),
    path('admin/manage/product-models/<int:pk>/', api_crud_views.ProductModelDetailView.as_view(), name='api_manage_product_model_detail'),

    path('admin/manage/motorcycles/', api_crud_views.MotorcycleCreateView.as_view(), name='api_manage_motorcycle_create'),
    path('admin/manage/motorcycles/<int:pk>/', api_crud_views.MotorcycleDetailView.as_view(), name='api_manage_motorcycle_detail'),

    path('admin/manage/finance-sales/', api_crud_views.FinanceCreditSaleCreateView.as_view(), name='api_manage_finance_sale_create'),
    path('admin/manage/finance-sales/<int:pk>/', api_crud_views.FinanceCreditSaleDetailView.as_view(), name='api_manage_finance_sale_detail'),

    path('admin/manage/finance-installments/', api_crud_views.FinanceInstallmentListCreateView.as_view(), name='api_manage_finance_installments'),
    path('admin/manage/finance-installments/buyers/', api_crud_views.finance_installment_buyers_view, name='api_manage_finance_installment_buyers'),
    path('admin/manage/finance-installments/accounts/', api_crud_views.finance_installment_accounts_view, name='api_manage_finance_installment_accounts'),
    path('admin/manage/finance-installments/<int:pk>/', api_crud_views.FinanceInstallmentDetailView.as_view(), name='api_manage_finance_installment_detail'),

    path('admin/manage/finance-ledger/', api_crud_views.FinanceLedgerListCreateView.as_view(), name='api_manage_finance_ledger'),
    path('admin/manage/finance-ledger/<int:pk>/', api_crud_views.FinanceLedgerDetailView.as_view(), name='api_manage_finance_ledger_detail'),

    path('admin/manage/portal-accounts/', api_crud_views.PortalAuthListCreateView.as_view(), name='api_manage_portal_accounts'),
    path('admin/manage/portal-accounts/eligible-customers/', api_crud_views.portal_auth_eligible_customers_view, name='api_manage_portal_accounts_eligible'),
    path('admin/manage/portal-accounts/<int:pk>/', api_crud_views.PortalAuthDetailView.as_view(), name='api_manage_portal_account_detail'),
    path('admin/manage/portal-accounts/<int:pk>/reset-password/', api_crud_views.portal_auth_reset_password_view, name='api_manage_portal_account_reset_password'),
    path('admin/manage/portal-accounts/<int:pk>/toggle-active/', api_crud_views.portal_auth_toggle_active_view, name='api_manage_portal_account_toggle_active'),

    # --- Invoices (create + upload to FBR) ---
    path('admin/invoices/', api_invoice_views.InvoiceListView.as_view(), name='api_invoice_list'),
    path('admin/invoices/create/', api_invoice_views.invoice_create_view, name='api_invoice_create'),
    path('admin/invoices/options/', api_invoice_views.invoice_form_options_view, name='api_invoice_options'),
    path('admin/invoices/stats/', api_invoice_views.invoice_stats_view, name='api_invoice_stats'),
    path('admin/invoices/price-preview/<int:motorcycle_id>/', api_invoice_views.invoice_price_preview_view, name='api_invoice_price_preview'),
    path('admin/invoices/price-preview-by-model/<int:product_model_id>/', api_invoice_views.invoice_price_preview_by_model_view, name='api_invoice_price_preview_by_model'),
    path('admin/invoices/customer-lookup/', api_invoice_views.invoice_customer_lookup_view, name='api_invoice_customer_lookup'),
    path('admin/invoices/recent-customers/', api_invoice_views.invoice_recent_customers_view, name='api_invoice_recent_customers'),
    path('admin/invoices/business-lookup/', api_invoice_views.invoice_business_lookup_view, name='api_invoice_business_lookup'),

    # --- FBR Configuration (shared with the desktop app's Settings screen) ---
    path('admin/address-shortcodes/', api_address_shortcode_views.address_shortcodes_view, name='api_address_shortcodes'),
    path('admin/fbr-config/', api_fbr_config_views.fbr_config_list_view, name='api_fbr_config_list'),
    path('admin/fbr-config/<str:environment>/', api_fbr_config_views.fbr_config_update_view, name='api_fbr_config_update'),
    path('admin/fbr-config/<str:environment>/activate/', api_fbr_config_views.fbr_config_activate_view, name='api_fbr_config_activate'),

    # --- Phase 4: Staff Management ---
    path('admin/staff/', api_staff_views.StaffListView.as_view(), name='api_staff_list'),
    path('admin/staff/create/', api_staff_views.staff_create_view, name='api_staff_create'),
    path('admin/staff/<int:user_id>/permissions/', api_staff_views.StaffPermissionsView.as_view(), name='api_staff_permissions'),
    path('admin/staff/<int:user_id>/toggle-active/', api_staff_views.staff_toggle_active_view, name='api_staff_toggle_active'),
    path('admin/staff/<int:user_id>/reset-password/', api_staff_views.staff_reset_password_view, name='api_staff_reset_password'),

    # --- Desktop parity modules ---
    path('admin/inventory/enhanced/', api_parity_views.inventory_enhanced_view, name='api_inventory_enhanced'),
    path('admin/inventory/export.csv', api_parity_views.inventory_export_csv_view, name='api_inventory_export_csv'),
    path('admin/inventory/scrape/', api_inventory_scrape_views.inventory_scrape_defaults_view, name='api_inventory_scrape_defaults'),
    path('admin/inventory/scrape/status/', api_inventory_scrape_views.inventory_scrape_status_view, name='api_inventory_scrape_status'),
    path('admin/inventory/scrape/save-url/', api_inventory_scrape_views.inventory_scrape_save_url_view, name='api_inventory_scrape_save_url'),
    path('admin/inventory/scrape/save-credentials/', api_inventory_scrape_views.inventory_scrape_save_credentials_view, name='api_inventory_scrape_save_credentials'),
    path('admin/inventory/scrape/launch/', api_inventory_scrape_views.inventory_scrape_launch_view, name='api_inventory_scrape_launch'),
    path('admin/inventory/scrape/run/', api_inventory_scrape_views.inventory_scrape_run_view, name='api_inventory_scrape_run'),
    path('admin/inventory/scrape/import/', api_inventory_scrape_views.inventory_scrape_import_view, name='api_inventory_scrape_import'),

    path('admin/prices/', api_parity_views.PriceListCreateView.as_view(), name='api_prices'),
    path('admin/prices/<int:pk>/', api_parity_views.PriceDetailView.as_view(), name='api_price_detail'),

    path('admin/dealers/', api_parity_views.dealers_list_view, name='api_dealers'),

    path('admin/captured-data/', api_parity_views.captured_data_list_view, name='api_captured_data'),
    path('admin/captured-data/<int:pk>/soft-delete/', api_parity_views.captured_data_soft_delete_view, name='api_captured_data_soft_delete'),

    path('admin/advance-bookings/', api_parity_views.advance_bookings_view, name='api_advance_bookings'),
    path('admin/advance-bookings/<str:booking_number>/action/', api_parity_views.advance_booking_action_view, name='api_advance_booking_action'),

    path('admin/quotations/', api_parity_views.quotations_view, name='api_quotations'),
    path('admin/quotations/<str:quotation_number>/', api_parity_views.quotation_detail_view, name='api_quotation_detail'),

    path('admin/sales-reports/', api_parity_views.sales_reports_view, name='api_sales_reports'),
    path('admin/print-document/chassis/', api_parity_views.print_document_chassis_view, name='api_print_document_chassis'),
    path('admin/print-document/layout/', api_parity_views.honda_invoice_layout_view, name='api_print_document_layout'),
    path('admin/print-document/authority-layout/', api_parity_views.honda_authority_layout_view, name='api_print_document_authority_layout'),
    path('admin/print-document/', api_parity_views.print_document_lookup_view, name='api_print_document'),

    path('admin/credit-sales/buyers/', api_credit_sale_views.credit_sale_buyers_view, name='api_credit_sale_buyers'),
    path('admin/credit-sales/chassis/', api_credit_sale_views.credit_sale_chassis_view, name='api_credit_sale_chassis'),
    path('admin/credit-sales/', api_credit_sale_views.credit_sale_create_view, name='api_credit_sale_create'),
    path('admin/credit-accounts/activate/', api_credit_sale_views.credit_account_activate_view, name='api_credit_account_activate'),
    path('admin/credit-returns/open/', api_credit_sale_views.credit_return_open_view, name='api_credit_return_open'),
    path('admin/credit-returns/', api_credit_sale_views.credit_returns_view, name='api_credit_returns'),
    path('admin/authority-letter-requests/unread/', api_authority_letter_views.admin_authority_letter_unread_view, name='api_admin_authority_letter_unread'),
    path('admin/authority-letter-requests/issue-by-chassis/', api_authority_letter_views.admin_authority_letter_issue_by_chassis_view, name='api_admin_authority_letter_issue_by_chassis'),
    path('admin/authority-letter-requests/', api_authority_letter_views.admin_authority_letter_requests_view, name='api_admin_authority_letter_requests'),
    path('admin/authority-letter-requests/<int:pk>/issue/', api_authority_letter_views.admin_authority_letter_issue_view, name='api_admin_authority_letter_issue'),
]

try:
    from . import api_communication_views
    urlpatterns += [
        path('admin/sms/config/', api_communication_views.sms_config_view, name='api_sms_config'),
        path('admin/sms/config/test-connection/', api_communication_views.sms_test_connection_view, name='api_sms_test_connection'),
        path('admin/sms/config/test-send/', api_communication_views.sms_test_send_view, name='api_sms_test_send'),
        path('admin/sms/template.xlsx', api_communication_views.sms_template_download_view, name='api_sms_template'),
        path('admin/sms/bulk/preview/', api_communication_views.sms_bulk_preview_view, name='api_sms_bulk_preview'),
        path('admin/sms/bulk/start/', api_communication_views.sms_bulk_start_view, name='api_sms_bulk_start'),
        path('admin/sms/campaigns/', api_communication_views.sms_campaigns_view, name='api_sms_campaigns'),
        path('admin/sms/campaigns/<int:campaign_id>/', api_communication_views.sms_campaign_detail_view, name='api_sms_campaign_detail'),
        path('admin/sms/campaigns/<int:campaign_id>/action/', api_communication_views.sms_campaign_action_view, name='api_sms_campaign_action'),
        path('admin/whatsapp/status/', api_communication_views.whatsapp_status_view, name='api_whatsapp_status'),
        path('admin/whatsapp/reset/', api_communication_views.whatsapp_reset_view, name='api_whatsapp_reset'),
        path('admin/whatsapp/test/', api_communication_views.whatsapp_test_view, name='api_whatsapp_test'),
        path('admin/whatsapp/preview/', api_communication_views.whatsapp_preview_view, name='api_whatsapp_preview'),
        path('admin/whatsapp/campaigns/', api_communication_views.whatsapp_campaigns_view, name='api_whatsapp_campaigns'),
        path('admin/whatsapp/campaigns/start/', api_communication_views.whatsapp_campaign_start_view, name='api_whatsapp_campaign_start'),
        path('admin/whatsapp/campaigns/<int:campaign_id>/', api_communication_views.whatsapp_campaign_detail_view, name='api_whatsapp_campaign_detail'),
        path('admin/whatsapp/campaigns/<int:campaign_id>/action/', api_communication_views.whatsapp_campaign_action_view, name='api_whatsapp_campaign_action'),
    ]
except Exception as exc:
    logger.warning("Communication API not loaded: %s", exc)

try:
    from . import api_backup_views
    urlpatterns += [
        path('admin/backup/', api_backup_views.backup_overview_view, name='api_backup_overview'),
        path('admin/backup/job/', api_backup_views.backup_job_view, name='api_backup_job'),
        path('admin/backup/config/', api_backup_views.backup_config_view, name='api_backup_config'),
        path('admin/backup/folders/', api_backup_views.backup_folders_view, name='api_backup_folders'),
        path('admin/backup/create/', api_backup_views.backup_create_view, name='api_backup_create'),
        path('admin/backup/restore/', api_backup_views.backup_restore_view, name='api_backup_restore'),
        path('admin/backup/delete/', api_backup_views.backup_delete_view, name='api_backup_delete'),
        path('admin/backup/download/', api_backup_views.backup_download_view, name='api_backup_download'),
        path('admin/backup/keys/export/', api_backup_views.backup_keys_export_view, name='api_backup_keys_export'),
        path('admin/backup/keys/import/', api_backup_views.backup_keys_import_view, name='api_backup_keys_import'),
    ]
except Exception as exc:
    logger.warning("Backup API not loaded: %s", exc)
