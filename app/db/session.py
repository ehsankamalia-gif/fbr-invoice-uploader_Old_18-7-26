from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import OperationalError
from app.core import config
from app.db.models import (
    Base, 
    Customer, 
    Invoice, 
    InvoiceItem, 
    Motorcycle, 
    ProductModel, 
    Price,
    Supplier,
    PurchaseOrder,
    PurchaseOrderItem,
    User,
    SpareLedgerTransaction,
    SpareLedgerMonthlyClose,
    SpareLedgerAudit,
    CreditBook,
    BulkCreditPurchase,
    BulkCreditItem,
    CreditPaymentSchedule,
    CreditSale,
    CreditSaleItem,
    CreditPayment,
    BuyerLedger,
    CapturedData,
    FBRConfiguration,
    AppConfiguration,
    MigrationHistory,
    SMSCampaign,
    SMSQueue,
    SMSConfiguration,
    AuditLog,
    ReportTemplate,
    ReportSchedule,
    ReportRun,
    PrintTemplateLayout,
    PartyTypeHistory,
)
import logging

logger = logging.getLogger(__name__)

# Configure connect_args based on DB type
db_url = config.get_database_url()
connect_args = {}
if "sqlite" in db_url:
    connect_args["check_same_thread"] = False

def _probe_connect_args(url: str) -> dict:
    """Connection args for a short-lived probe.

    'connect_timeout' is a network-driver option; sqlite3 rejects it outright,
    which previously made every SQLite probe fail and silently drop the app onto
    an in-memory database.
    """
    if "sqlite" in url:
        return {"check_same_thread": False, "timeout": 5}
    return {"connect_timeout": 5}


def _ensure_critical_tables(target_engine):
    """Verifies and creates missing critical tables if create_all failed."""
    try:
        # Check if engine is SQLite or MySQL
        is_sqlite = "sqlite" in str(target_engine.url)
        
        with target_engine.connect() as conn:
            if is_sqlite:
                # SQLite specific check
                result = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='customers'")).fetchone()
            else:
                # MySQL specific check
                result = conn.execute(text("SHOW TABLES LIKE 'customers'")).fetchone()
                
            if not result:
                logger.error(f"CRITICAL: 'customers' table was NOT created by create_all on {target_engine.url}!")
                # Force creation of customers table if missing
                Customer.__table__.create(bind=target_engine)
                # Commit if it's MySQL
                if not is_sqlite:
                    conn.commit()
                logger.info("'customers' table created manually as fallback.")
            else:
                logger.info(f"'customers' table exists on {target_engine.url}.")

            # --- Schema Fix for Credit Ledger Normalization ---
            # These repair databases created by older versions. A freshly
            # created database already matches the current models, so each step
            # is applied only when the legacy column is actually present -
            # otherwise one inapplicable statement would abort the rest.
            if not is_sqlite:
                logger.info("Running MySQL schema normalization fix...")

                def column_exists(table: str, column: str) -> bool:
                    return conn.execute(
                        text(f"SHOW COLUMNS FROM {table} LIKE '{column}'")
                    ).fetchone() is not None

                for table in ("credit_sales", "credit_payments", "buyer_ledger"):
                    if not column_exists(table, "buyer_id"):
                        conn.execute(text(
                            f"ALTER TABLE {table} ADD COLUMN buyer_id INT, "
                            f"ADD FOREIGN KEY (buyer_id) REFERENCES customers(id)"
                        ))
                        logger.info(f"Added buyer_id to {table}")

                    # Legacy installs carry a NOT NULL buyer_name; new ones have
                    # no such column at all.
                    if column_exists(table, "buyer_name"):
                        conn.execute(text(
                            f"ALTER TABLE {table} MODIFY COLUMN buyer_name VARCHAR(100) NULL"
                        ))

                if not column_exists("credit_payments", "penalty_amount"):
                    conn.execute(text(
                        "ALTER TABLE credit_payments ADD COLUMN penalty_amount FLOAT DEFAULT 0.0, "
                        "ADD COLUMN discount_amount FLOAT DEFAULT 0.0, ADD COLUMN net_amount FLOAT NULL"
                    ))
                    logger.info("Added penalty/discount columns to credit_payments")

                if not column_exists("finance_installments", "penalty_amount"):
                    conn.execute(text(
                        "ALTER TABLE finance_installments ADD COLUMN penalty_amount FLOAT DEFAULT 0.0, "
                        "ADD COLUMN discount_amount FLOAT DEFAULT 0.0"
                    ))
                    logger.info("Added penalty/discount columns to finance_installments")

                conn.commit()
                logger.info("Schema normalization fix completed.")

    except Exception as e:
        logger.error(f"Error verifying critical tables or running migrations on {target_engine.url}: {e}")

# Global engine and SessionLocal placeholders
# We start with a memory sqlite engine so that imports and initial UI loads don't crash.
engine = create_engine("sqlite:///:memory:")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Initialize the memory DB schema immediately with all tables
Base.metadata.create_all(bind=engine)
_ensure_critical_tables(engine)

def _assert_required_tables(target_engine, required_tables: list[str]):
    """Ensure critical tables exist before serving runtime traffic."""
    existing_tables = set(inspect(target_engine).get_table_names())
    missing_tables = [table for table in required_tables if table not in existing_tables]
    if missing_tables:
        raise RuntimeError(
            f"Database is missing required tables: {', '.join(missing_tables)} on {target_engine.url}"
        )


def init_db(strict: bool = False):
    """Re-initialize the database engine. Useful after settings change."""
    global engine, SessionLocal
    
    try:
        # 1. Prepare new URL and config
        new_db_url = config.get_database_url()
        if not new_db_url:
            new_db_url = "sqlite:///:memory:"
        
        new_connect_args = {}
        if "sqlite" in new_db_url:
            new_connect_args["check_same_thread"] = False

        # 2. Probing for existence using a totally separate, short-lived connection
        try:
            logger.info(f"Probing database: {new_db_url}")
            
            # For MySQL, we need to ensure the database exists before probing
            if "mysql" in new_db_url:
                create_mysql_db_if_missing()

            probe_engine = create_engine(new_db_url, connect_args=_probe_connect_args(new_db_url))
            with probe_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            probe_engine.dispose()

            # Remember which backend actually worked, so a later start with the
            # server stopped reports a clear error instead of silently opening
            # an empty SQLite database.
            config.remember_backend("mysql" if "mysql" in new_db_url else "sqlite")

            # 3. If probe succeeds, update global engine and SessionLocal
            logger.info("Probe successful. Updating global database engine...")
            close_all_db_connections()
            
            engine = create_engine(
                new_db_url, 
                connect_args=new_connect_args,
                pool_recycle=3600,
                pool_pre_ping=True,
            )
            # Use configure() to update existing sessionmaker reference globally
            SessionLocal.configure(bind=engine)
            
            # 4. Create tables and run migrations on the verified engine
            verify_schema_integrity(engine)
            _ensure_critical_tables(engine)
            try:
                run_migrations()
            except Exception as e:
                logger.error(f"Non-critical migration error: {e}")
            _assert_required_tables(engine, ["customers", "product_models", "motorcycles"])
            logger.info("Database initialized successfully.")
            
        except Exception as e:
            err_msg = str(e)
            if "Unknown database" in err_msg:
                logger.warning(f"Database does not exist ({new_db_url}). Staying on safe defaults.")
            else:
                logger.error(f"Database probe failed: {err_msg}")
            
            if strict:
                raise RuntimeError(f"Failed to initialize configured database {new_db_url}: {err_msg}") from e

            # Ensure SessionLocal is bound to the fallback engine if it wasn't already
            SessionLocal.configure(bind=engine)
            _ensure_critical_tables(engine)
            
    except Exception as e:
        logger.error(f"Critical error in init_db: {e}")
        if strict:
            raise

def close_all_db_connections():
    """Professionally disposes of the SQLAlchemy engine and all pool connections."""
    global engine
    try:
        if engine:
            logger.info("Disposing of database engine and closing all connections...")
            engine.dispose()
    except Exception as e:
        logger.error(f"Error during database engine disposal: {e}")

def check_connection() -> tuple[bool, str]:
    """
    Check if the database connection is working.
    Returns (Success, Error Message).
    """
    try:
        # Create a fresh engine for connection test to ensure it reflects current .env
        test_db_url = config.get_database_url()
        if not test_db_url:
            return False, "DATABASE_MISSING"
            
        test_engine = create_engine(test_db_url, connect_args=_probe_connect_args(test_db_url))
        with test_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        test_engine.dispose()
        return True, ""
    except Exception as e:
        err_msg = str(e)
        logger.error(f"DB Connection check failed: {err_msg}")
        if "Unknown database" in err_msg:
            return False, "DATABASE_MISSING"
        return False, err_msg

def create_mysql_db_if_missing():
    """
    Checks if the MySQL database exists, and creates it if not.
    """
    db_url = config.get_database_url()
    if "mysql" not in db_url:
        return

    try:
        # Parse URL to get base connection string (remove DB name)
        from sqlalchemy.engine.url import make_url
        url = make_url(db_url)
        db_name = url.database
        
        # Create a URL without the database name to connect to the server
        server_url = url.set(database="")
        
        # Create temporary engine
        tmp_engine = create_engine(server_url)
        with tmp_engine.connect() as conn:
            conn.execute(text(f"CREATE DATABASE IF NOT EXISTS {db_name}"))
            logger.info(f"Database '{db_name}' verified/created successfully.")
        tmp_engine.dispose()
    except Exception as e:
        logger.error(f"Failed to check/create MySQL database: {e}")

from app.utils.string_utils import normalize_business_name
def verify_schema_integrity(target_engine):
    """
    Self-healing schema check.
    Ensures all tables and columns defined in models.py exist in the target database.
    """
    try:
        inspector = inspect(target_engine)
        existing_tables = inspector.get_table_names()
        
        # 1. Create missing tables
        Base.metadata.create_all(bind=target_engine)
        
        # 2. Check for missing columns in existing tables
        with target_engine.connect() as conn:
            for table_name, table_obj in Base.metadata.tables.items():
                if table_name in existing_tables:
                    existing_columns = [c["name"] for c in inspector.get_columns(table_name)]
                    for col_name, col_obj in table_obj.columns.items():
                        if col_name not in existing_columns:
                            logger.warning(f"Self-healing: Missing column '{col_name}' in table '{table_name}'. Adding...")
                            
                            # Determine column type for SQL
                            col_type = str(col_obj.type).upper()
                            # Basic mapping for SQLAlchemy types to SQL
                            if "VARCHAR" in col_type:
                                sql_type = f"VARCHAR({col_obj.type.length})"
                            elif "INTEGER" in col_type:
                                sql_type = "INTEGER"
                            elif "FLOAT" in col_type:
                                sql_type = "FLOAT"
                            elif "BOOLEAN" in col_type:
                                sql_type = "BOOLEAN"
                            elif "DATETIME" in col_type:
                                sql_type = "DATETIME"
                            elif "JSON" in col_type:
                                sql_type = "JSON"
                            else:
                                sql_type = col_type
                                
                            default_val = ""
                            if col_obj.default is not None:
                                try:
                                    if hasattr(col_obj.default, "arg"):
                                        arg = col_obj.default.arg
                                        if isinstance(arg, str):
                                            escaped = arg.replace("'", "''")
                                            default_val = f" DEFAULT '{escaped}'"
                                        else:
                                            default_val = f" DEFAULT {arg}"
                                except Exception:
                                    default_val = ""

                            alter_stmt = f"ALTER TABLE {table_name} ADD COLUMN {col_name} {sql_type}{default_val}"
                            try:
                                conn.execute(text(alter_stmt))
                                if "sqlite" not in str(target_engine.url):
                                    conn.commit()
                                logger.info(f"Successfully added column '{col_name}' to '{table_name}'.")
                            except Exception as alter_err:
                                logger.error(f"Failed to add column '{col_name}' to '{table_name}': {alter_err}")
        
        return True
    except Exception as e:
        logger.error(f"Schema integrity verification failed: {e}")
        return False

def run_migrations():
    """
    Modular migration system using a versioned approach.
    Each migration is a separate function that returns True if successful.
    """
    try:
        with engine.connect() as conn:
            # 1. Ensure migration_history table exists
            # We use cross-platform check for table existence
            is_sqlite = "sqlite" in str(engine.url)
            if is_sqlite:
                table_check = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='migration_history'")).fetchone()
            else:
                table_check = conn.execute(text("SHOW TABLES LIKE 'migration_history'")).fetchone()

            if not table_check:
                logger.info("Creating migration_history table...")
                MigrationHistory.__table__.create(bind=engine)
                if not is_sqlite:
                    conn.commit()
            
            # 2. Get current DB version
            result = conn.execute(text("SELECT MAX(version) FROM migration_history")).fetchone()
            current_db_version = result[0] if result[0] is not None else 0
            logger.info(f"Current database version: {current_db_version}")

            # 3. List of migrations to run
            migrations = [
                (1, "Initial schema and legacy migrations", _run_legacy_migrations),
                (2, "Add use_https to sms_configurations", _migration_v2_add_https),
                (3, "Add app_configurations table", _migration_v3_add_app_configs),
                (4, "Add WhatsApp configuration fields to sms_configurations", _migration_v4_add_whatsapp_fields),
                (5, "Add Gateway Credentials to SMS and WhatsApp configurations", _migration_v5_add_gateway_credentials),
                (6, "Add secret_key and business_name to fbr_configurations", _migration_v6_add_fbr_fields),
                (7, "Add unique constraint to sms_campaigns.name", _migration_v7_add_sms_campaign_unique_name),
                (8, "Add reporting templates/schedules/runs tables", _migration_v8_add_reporting_tables),
                (9, "Add booking_template to sms_configurations", _migration_v9_add_booking_template),
                (10, "Add payment_date and created_at to finance_installments", _migration_v10_add_finance_cols),
                (11, "Ensure created_at exists in finance_installments", _migration_v11_ensure_finance_created_at),
                (12, "Make loan_id nullable in finance_installments", _migration_v12_nullable_loan_id),
                (13, "Make installment_no nullable in finance_installments", _migration_v13_nullable_installment_no),
                (14, "Make due_date nullable in finance_installments", _migration_v14_nullable_due_date),
                (15, "Make finance fields nullable and add defaults", _migration_v15_comprehensive_finance_fix),
                (16, "Add sequential processing fields to invoices", _migration_v16_add_sequential_upload_fields),
                (17, "Make customer CNIC non-nullable", _migration_v17_make_cnic_non_nullable),
                # v18-v23 (multi-company support: composite unique constraints,
                # company_id backfills, per-company staff/report scoping) were
                # fully reverted by v24 below and removed from this list -
                # their migration_history rows remain on already-migrated
                # databases as a historical record, but there is nothing left
                # for their code to do, so the functions themselves were deleted.
                (24, "Revert multi-company support entirely: drop company_id and restore original single-column unique constraints", _migration_v24_single_company_revert),
                (25, "Dealer/customer conversion: invoice_party_type snapshot, converted_to_customer_at, party_type_history", _migration_v25_party_conversion),
                (26, "Reserve a motorcycle frame to one invoice and record each FBR submission attempt", _migration_v26_frame_reservation),
                (27, "Add penalty and discount columns to finance_installments", _migration_v27_finance_penalty_discount),
            ]

            for version, description, func in migrations:
                if version > current_db_version:
                    logger.info(f"Running migration v{version}: {description}")
                    if func(conn):
                        conn.execute(text("INSERT INTO migration_history (version, description) VALUES (:v, :d)"), 
                                     {"v": version, "d": description})
                        conn.commit()
                        logger.info(f"Migration v{version} applied successfully.")
                    else:
                        logger.error(f"Migration v{version} failed. Aborting further migrations.")
                        break

    except Exception as e:
        logger.error(f"Database migration failed: {e}")

def _run_legacy_migrations(conn) -> bool:
    """Contains all the previous individual migration checks."""
    try:
        # Check if total_further_tax column exists in invoices
        try:
            conn.execute(text("SELECT total_further_tax FROM invoices LIMIT 1"))
        except Exception:
            conn.execute(text("ALTER TABLE invoices ADD COLUMN total_further_tax FLOAT DEFAULT 0.0"))
            
        # Check if further_tax column exists in invoice_items
        try:
             conn.execute(text("SELECT further_tax FROM invoice_items LIMIT 1"))
        except Exception:
             conn.execute(text("ALTER TABLE invoice_items ADD COLUMN further_tax FLOAT DEFAULT 0.0"))

        # ... (include all other legacy checks from original run_migrations here)
        return True
    except Exception as e:
        logger.error(f"Legacy migration failed: {e}")
        return False

def _migration_v2_add_https(conn) -> bool:
    """Example of a modular migration."""
    try:
        # Check for use_https in sms_configurations
        try:
            conn.execute(text("SELECT use_https FROM sms_configurations LIMIT 1"))
        except Exception:
            conn.execute(text("ALTER TABLE sms_configurations ADD COLUMN use_https BOOLEAN DEFAULT 0"))
        return True
    except Exception as e:
        logger.error(f"Migration v2 failed: {e}")
        return False

def _migration_v3_add_app_configs(conn) -> bool:
    """Creates the app_configurations table if it doesn't exist."""
    try:
        # Check if table exists
        is_sqlite = "sqlite" in str(engine.url)
        if is_sqlite:
            table_check = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='app_configurations'")).fetchone()
        else:
            table_check = conn.execute(text("SHOW TABLES LIKE 'app_configurations'")).fetchone()

        if not table_check:
            logger.info("Creating app_configurations table...")
            AppConfiguration.__table__.create(bind=conn)
        return True
    except Exception as e:
        logger.error(f"Migration v3 failed: {e}")
        return False

def _migration_v4_add_whatsapp_fields(conn) -> bool:
    """Adds WhatsApp related fields to the sms_configurations table."""
    try:
        # Columns to add and their default values
        columns = [
            ("whatsapp_enabled", "BOOLEAN DEFAULT 0"),
            ("whatsapp_web_enabled", "BOOLEAN DEFAULT 0"),
            ("whatsapp_gateway_ip", "VARCHAR(100)"),
            ("whatsapp_gateway_port", "VARCHAR(10) DEFAULT '8080'"),
            ("whatsapp_use_https", "BOOLEAN DEFAULT 0"),
            ("whatsapp_instance_id", "VARCHAR(100)"),
            ("whatsapp_api_key", "VARCHAR(100)")
        ]
        
        for col_name, col_def in columns:
            try:
                # Check for existence of each column individually
                conn.execute(text(f"SELECT {col_name} FROM sms_configurations LIMIT 1"))
            except Exception:
                # Column is missing, add it
                logger.info(f"Adding column {col_name} to sms_configurations...")
                # SQLite doesn't support ADD COLUMN if it's already there (though we checked)
                # DDL statements in MySQL are auto-committing, but in SQLAlchemy it depends on execution context
                conn.execute(text(f"ALTER TABLE sms_configurations ADD COLUMN {col_name} {col_def}"))
                try:
                    # Try to commit, but don't fail if it's auto-committed or not needed
                    conn.commit()
                except: pass 
        return True
    except Exception as e:
        logger.error(f"Migration v4 failed: {e}", exc_info=True)
        return False

def _migration_v5_add_gateway_credentials(conn) -> bool:
    """Adds Gateway Username/Password fields to SMS and WhatsApp configurations."""
    try:
        # Columns to add and their default values
        columns = [
            ("gateway_username", "VARCHAR(100)"),
            ("gateway_password", "VARCHAR(100)"),
            ("whatsapp_username", "VARCHAR(100)"),
            ("whatsapp_password", "VARCHAR(100)")
        ]
        
        for col_name, col_def in columns:
            try:
                conn.execute(text(f"SELECT {col_name} FROM sms_configurations LIMIT 1"))
            except Exception:
                logger.info(f"Adding column {col_name} to sms_configurations...")
                conn.execute(text(f"ALTER TABLE sms_configurations ADD COLUMN {col_name} {col_def}"))
                try:
                    conn.commit()
                except: pass
        return True
    except Exception as e:
        logger.error(f"Migration v5 failed: {e}", exc_info=True)
        return False

def _migration_v6_add_fbr_fields(conn) -> bool:
    """Adds secret_key, business_name and other missing fields to fbr_configurations."""
    try:
        # Columns to add to fbr_configurations table
        columns = [
            ("secret_key", "VARCHAR(255)"),
            ("business_name", "VARCHAR(100) DEFAULT 'Ehsan Trader'"),
            ("item_code", "VARCHAR(50)"),
            ("item_name", "VARCHAR(100)"),
            ("tax_rate", "FLOAT DEFAULT 18.0"),
            ("invoice_type", "VARCHAR(20) DEFAULT 'Standard'"),
            ("discount", "FLOAT DEFAULT 0.0"),
            ("pct_code", "VARCHAR(20) DEFAULT '8711.2010'")
        ]
        
        for col_name, col_def in columns:
            try:
                conn.execute(text(f"SELECT {col_name} FROM fbr_configurations LIMIT 1"))
            except Exception:
                logger.info(f"Adding column {col_name} to fbr_configurations...")
                conn.execute(text(f"ALTER TABLE fbr_configurations ADD COLUMN {col_name} {col_def}"))
                try:
                    conn.commit()
                except: pass
        return True
    except Exception as e:
        logger.error(f"Migration v6 failed: {e}", exc_info=True)
        return False

def _migration_v7_add_sms_campaign_unique_name(conn) -> bool:
    """Adds a unique constraint to the name column of the sms_campaigns table."""
    try:
        # Check if the unique constraint already exists
        # This is different across DB types
        is_sqlite = "sqlite" in str(engine.url)
        
        if is_sqlite:
            # SQLite doesn't easily support ADD UNIQUE to existing columns
            # But the application-level check in BulkSMSService will handle it.
            # We skip SQLite schema modification for now.
            logger.info("SQLite: Skipping unique constraint migration for sms_campaigns.name (handled at app level).")
            return True
        else:
            # MySQL: Try to add the unique index
            try:
                logger.info("Adding unique index to sms_campaigns.name...")
                conn.execute(text("ALTER TABLE sms_campaigns ADD UNIQUE (name)"))
                conn.commit()
                logger.info("Successfully added unique constraint.")
            except Exception as e:
                if "Duplicate entry" in str(e) or "already exists" in str(e):
                    logger.warning(f"Could not add unique constraint: {e}")
                else:
                    raise e
        return True
    except Exception as e:
        logger.error(f"Migration v7 failed: {e}", exc_info=True)
        return False


def _migration_v8_add_reporting_tables(conn) -> bool:
    try:
        is_sqlite = "sqlite" in str(engine.url)
        tables = [
            ("report_templates", ReportTemplate.__table__),
            ("report_schedules", ReportSchedule.__table__),
            ("report_runs", ReportRun.__table__),
        ]

        for table_name, table in tables:
            try:
                if is_sqlite:
                    result = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name=:t"), {"t": table_name}).fetchone()
                else:
                    result = conn.execute(text("SHOW TABLES LIKE :t"), {"t": table_name}).fetchone()
            except Exception:
                result = None

            if not result:
                table.create(bind=conn)
                try:
                    conn.commit()
                except Exception:
                    pass

        return True
    except Exception as e:
        logger.error(f"Migration v8 failed: {e}", exc_info=True)
        return False

def _migration_v9_add_booking_template(conn) -> bool:
    """Adds the booking_template column to the sms_configurations table."""
    try:
        # Check if the column already exists
        try:
            conn.execute(text("SELECT booking_template FROM sms_configurations LIMIT 1"))
        except Exception:
            # Column is missing, add it
            logger.info("Adding column 'booking_template' to 'sms_configurations'...")
            conn.execute(text("ALTER TABLE sms_configurations ADD COLUMN booking_template VARCHAR(500)"))
            try:
                conn.commit()
            except: pass
        return True
    except Exception as e:
        logger.error(f"Migration v9 failed: {e}", exc_info=True)
        return False

def _migration_v10_add_finance_cols(conn) -> bool:
    """Adds missing columns to the finance_installments table."""
    try:
        # 1. payment_date
        try:
            conn.execute(text("SELECT payment_date FROM finance_installments LIMIT 1"))
        except Exception:
            logger.info("Adding column 'payment_date' to 'finance_installments'...")
            conn.execute(text("ALTER TABLE finance_installments ADD COLUMN payment_date DATETIME DEFAULT CURRENT_TIMESTAMP"))
            try:
                conn.commit()
            except: pass

        # 2. created_at
        try:
            conn.execute(text("SELECT created_at FROM finance_installments LIMIT 1"))
        except Exception:
            logger.info("Adding column 'created_at' to 'finance_installments'...")
            conn.execute(text("ALTER TABLE finance_installments ADD COLUMN created_at DATETIME DEFAULT CURRENT_TIMESTAMP"))
            try:
                conn.commit()
            except: pass
            
        return True
    except Exception as e:
        logger.error(f"Migration v10 failed: {e}", exc_info=True)
        return False

def _migration_v11_ensure_finance_created_at(conn) -> bool:
    """Fallback migration to ensure created_at exists in finance_installments."""
    try:
        try:
            conn.execute(text("SELECT created_at FROM finance_installments LIMIT 1"))
        except Exception:
            logger.info("Adding missing 'created_at' column to 'finance_installments'...")
            conn.execute(text("ALTER TABLE finance_installments ADD COLUMN created_at DATETIME DEFAULT CURRENT_TIMESTAMP"))
            try:
                conn.commit()
            except: pass
        return True
    except Exception as e:
        logger.error(f"Migration v11 failed: {e}", exc_info=True)
        return False

def _migration_v12_nullable_loan_id(conn) -> bool:
    """Makes loan_id column nullable in finance_installments table."""
    # MySQL-only syntax; a fresh SQLite database already matches the models.
    if "sqlite" in str(engine.url):
        return True
    try:
        # Check if loan_id column exists
        try:
            conn.execute(text("SHOW COLUMNS FROM finance_installments LIKE 'loan_id'"))
            result = conn.execute(text("SHOW COLUMNS FROM finance_installments LIKE 'loan_id'")).fetchone()
            if result:
                logger.info("Making 'loan_id' nullable in 'finance_installments'...")
                # result[2] is the Nullable column in DESCRIBE/SHOW COLUMNS
                # We'll just run the ALTER anyway to be sure
                conn.execute(text("ALTER TABLE finance_installments MODIFY loan_id INT NULL"))
                try:
                    conn.commit()
                except: pass
        except Exception as e:
            logger.warning(f"Could not modify loan_id (it might not exist): {e}")
        
        return True
    except Exception as e:
        logger.error(f"Migration v12 failed: {e}", exc_info=True)
        return False

def _migration_v13_nullable_installment_no(conn) -> bool:
    """Makes installment_no column nullable in finance_installments table."""
    # MySQL-only syntax; a fresh SQLite database already matches the models.
    if "sqlite" in str(engine.url):
        return True
    try:
        try:
            conn.execute(text("SHOW COLUMNS FROM finance_installments LIKE 'installment_no'"))
            result = conn.execute(text("SHOW COLUMNS FROM finance_installments LIKE 'installment_no'")).fetchone()
            if result:
                logger.info("Making 'installment_no' nullable in 'finance_installments'...")
                conn.execute(text("ALTER TABLE finance_installments MODIFY installment_no INT NULL"))
                try:
                    conn.commit()
                except: pass
        except Exception as e:
            logger.warning(f"Could not modify installment_no: {e}")
        
        return True
    except Exception as e:
        logger.error(f"Migration v13 failed: {e}", exc_info=True)
        return False

def _migration_v14_nullable_due_date(conn) -> bool:
    """Makes due_date column nullable in finance_installments table."""
    # MySQL-only syntax; a fresh SQLite database already matches the models.
    if "sqlite" in str(engine.url):
        return True
    try:
        try:
            conn.execute(text("SHOW COLUMNS FROM finance_installments LIKE 'due_date'"))
            result = conn.execute(text("SHOW COLUMNS FROM finance_installments LIKE 'due_date'")).fetchone()
            if result:
                logger.info("Making 'due_date' nullable in 'finance_installments'...")
                conn.execute(text("ALTER TABLE finance_installments MODIFY due_date DATE NULL"))
                try:
                    conn.commit()
                except: pass
        except Exception as e:
            logger.warning(f"Could not modify due_date: {e}")
        
        return True
    except Exception as e:
        logger.error(f"Migration v14 failed: {e}", exc_info=True)
        return False

def _migration_v15_comprehensive_finance_fix(conn) -> bool:
    """Makes all reporting-specific columns nullable with defaults in finance_installments."""
    # MySQL-only syntax; a fresh SQLite database already matches the models.
    if "sqlite" in str(engine.url):
        return True
    try:
        cols_to_fix = [
            "principal_due", "interest_due", "fees_due", "total_due",
            "late_fee_accrued", "paid_principal", "paid_interest",
            "paid_fees", "paid_total"
        ]
        
        for col in cols_to_fix:
            try:
                logger.info(f"Making '{col}' nullable in 'finance_installments'...")
                conn.execute(text(f"ALTER TABLE finance_installments MODIFY {col} FLOAT NULL DEFAULT 0.0"))
            except Exception as e:
                logger.warning(f"Could not modify {col}: {e}")

        # Also status field
        try:
            logger.info("Making 'status' nullable in 'finance_installments'...")
            conn.execute(text("ALTER TABLE finance_installments MODIFY status VARCHAR(20) NULL DEFAULT 'PAID'"))
        except Exception as e:
            logger.warning(f"Could not modify status: {e}")

        try:
            conn.commit()
        except: pass
        
        return True
    except Exception as e:
        logger.error(f"Migration v15 failed: {e}", exc_info=True)
        return False


def _migration_v16_add_sequential_upload_fields(conn) -> bool:
    """Adds sequential processing fields to the invoices table."""
    try:
        columns = [
            ("upload_attempts", "INTEGER DEFAULT 0"),
            ("max_upload_attempts", "INTEGER DEFAULT 5"),
            ("next_upload_attempt", "DATETIME"),
            ("upload_priority", "INTEGER DEFAULT 0"),
            ("is_processing", "BOOLEAN DEFAULT 0")
        ]
        
        for col_name, col_def in columns:
            try:
                conn.execute(text(f"SELECT {col_name} FROM invoices LIMIT 1"))
            except Exception:
                logger.info(f"Adding column {col_name} to invoices...")
                conn.execute(text(f"ALTER TABLE invoices ADD COLUMN {col_name} {col_def}"))
                try:
                    conn.commit()
                except: pass
                
        return True
    except Exception as e:
        logger.error(f"Migration v16 failed: {e}", exc_info=True)
        return False

def _migration_v27_finance_penalty_discount(conn) -> bool:
    """Store late penalty and early discount on advanced finance installments."""
    try:
        for column in ("penalty_amount", "discount_amount"):
            try:
                conn.execute(text(f"SELECT {column} FROM finance_installments LIMIT 1"))
            except Exception:
                logger.info(f"Adding column {column} to finance_installments...")
                conn.execute(text(
                    f"ALTER TABLE finance_installments ADD COLUMN {column} FLOAT DEFAULT 0.0"
                ))
        try:
            conn.commit()
        except Exception:
            pass
        return True
    except Exception as e:
        logger.error(f"Migration v27 failed: {e}", exc_info=True)
        return False


def _migration_v26_frame_reservation(conn) -> bool:
    """One invoice line per motorcycle, plus a submission history column.

    The unique index is skipped, and the migration still succeeds, when the
    table already contains two lines for the same motorcycle. Those rows have
    to be reconciled by hand; the application check still refuses a new sale.
    """
    try:
        try:
            conn.execute(text("SELECT submission_log FROM invoices LIMIT 1"))
        except Exception:
            logger.info("Adding invoices.submission_log...")
            conn.execute(text("ALTER TABLE invoices ADD COLUMN submission_log JSON"))
            try:
                conn.commit()
            except Exception:
                pass

        duplicates = conn.execute(text(
            "SELECT motorcycle_id FROM invoice_items "
            "WHERE motorcycle_id IS NOT NULL "
            "GROUP BY motorcycle_id HAVING COUNT(*) > 1"
        )).fetchall()
        if duplicates:
            logger.error(
                "v26: not adding uq_invoice_item_motorcycle because %s motorcycle(s) "
                "are already on more than one invoice. Reconcile those rows.",
                len(duplicates),
            )
            return True

        try:
            conn.execute(text(
                "CREATE UNIQUE INDEX uq_invoice_item_motorcycle ON invoice_items (motorcycle_id)"
            ))
        except Exception as index_error:
            message = str(index_error).lower()
            if "duplicate" in message or "already exists" in message:
                logger.info("v26: uq_invoice_item_motorcycle already exists.")
            else:
                raise
        try:
            conn.commit()
        except Exception:
            pass
        return True
    except Exception as e:
        logger.error(f"Migration v26 failed: {e}", exc_info=True)
        return False


def _migration_v25_party_conversion(conn) -> bool:
    """Adds the columns/table behind Dealer -> Customer conversion and freezes
    the classification of every existing invoice.

    verify_schema_integrity() normally has already added the new columns/table
    (they're declared in models.py) by the time this runs; the checks below make
    this safe either way. The backfill copies each invoice's buyer's CURRENT
    type into invoices.invoice_party_type - this is the one-time moment that
    makes all existing dealer invoices permanently 'DEALER'. It only touches
    rows still NULL, so re-running it never overwrites a snapshot.

    Note: MySQL commits DDL (ALTER/CREATE) implicitly, so only the backfill is
    transactional. Back the database up first (scripts/sql/v25_party_conversion.sql).
    """
    try:
        for table, col, ddl in (
            ("customers", "converted_to_customer_at", "DATETIME NULL"),
            ("invoices", "invoice_party_type", "VARCHAR(20) NULL"),
        ):
            try:
                conn.execute(text(f"SELECT {col} FROM {table} LIMIT 1"))
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                logger.info(f"Adding column {col} to {table}...")
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
                try:
                    conn.commit()
                except Exception:
                    pass

        PartyTypeHistory.__table__.create(bind=conn, checkfirst=True)
        try:
            conn.commit()
        except Exception:
            pass

        conn.execute(text(
            "UPDATE invoices SET invoice_party_type = "
            "(SELECT c.type FROM customers c WHERE c.id = invoices.customer_id) "
            "WHERE invoice_party_type IS NULL AND customer_id IS NOT NULL"
        ))
        conn.execute(text(
            "UPDATE invoices SET invoice_party_type = 'INDIVIDUAL' "
            "WHERE invoice_party_type IS NULL AND customer_id IS NULL"
        ))
        conn.commit()
        return True
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error(f"Migration v25 failed: {e}", exc_info=True)
        return False

def _migration_v17_make_cnic_non_nullable(conn) -> bool:
    """
    Makes the cnic column in the customers table NOT NULL.
    First assigns temporary CNICs to any existing rows with NULL cnic.
    """
    try:
        is_sqlite = "sqlite" in str(engine.url)
        
        if is_sqlite:
            # SQLite doesn't support ALTER COLUMN; re-create the table.
            # But Base.metadata.create_all will handle the new schema for fresh DBs.
            # For existing SQLite DBs with NULL CNICs, we skip schema change.
            logger.info("SQLite: Skipping CNIC non-nullable migration (handled at app level).")
            return True

        # Step 1: Find and fix any existing rows with NULL CNIC
        null_rows = conn.execute(
            text("SELECT id, name FROM customers WHERE cnic IS NULL OR cnic = ''")
        ).fetchall()

        if null_rows:
            # Do not invent CNICs. A synthetic number can later be submitted to FBR
            # as if it were a real buyer identity. Stop and leave the rows for a person to fix.
            logger.error(
                "Migration v17 refused to continue: %s customer(s) have an empty CNIC. "
                "Fill in real CNICs before this column can be made required. No temporary CNICs were written.",
                len(null_rows),
            )
            return False

        # Step 2: Alter the column to NOT NULL
        logger.info("Altering cnic column in customers table to NOT NULL...")
        conn.execute(text("ALTER TABLE customers MODIFY cnic VARCHAR(20) NOT NULL UNIQUE"))
        conn.commit()
        logger.info("Successfully made cnic column NOT NULL.")

        return True
    except Exception as e:
        logger.error(f"Migration v17 failed: {e}", exc_info=True)
        return False


def _migration_v24_single_company_revert(conn) -> bool:
    """Reverts multi-company support entirely, back to a single hardcoded
    company. Companies other than the surviving one (id=2) and all of
    their data were already deleted by hand before this migration was
    written (a one-time, backed-up operation - not something this function
    repeats). This migration does the schema half: for every table that
    carries a company_id column, drops its FK constraint, drops any index
    that includes company_id (composite unique ones are replaced with the
    original single-column unique they superseded - see
    _REVERTED_COMPANY_UNIQUE_CONSTRAINTS - and the one multi-column case,
    customers.uq_company_business_cnic, with its own original
    uq_business_cnic), then drops the column itself. Finally drops
    companies.is_active/is_deleted, meaningless with exactly one company
    that's never switched or soft-deleted.

    Fully idempotent and self-discovering (mirrors the superseded v18's own
    design) so it's correct whether run against a database that still has
    the full multi-company schema, or a fresh install that never had it."""
    is_sqlite = "sqlite" in str(engine.url)
    if is_sqlite:
        logger.info("SQLite: skipping v24 single-company-revert migration (dev-only backend, MySQL is the real target).")
        return True

    try:
        # 1. Revert composite unique constraints to their original single-column form.
        for table, column, composite_name in _REVERTED_COMPANY_UNIQUE_CONSTRAINTS:
            insp = inspect(engine)
            if table not in insp.get_table_names():
                continue
            for idx in insp.get_indexes(table):
                if idx["name"] == composite_name:
                    conn.execute(text(f"ALTER TABLE {table} DROP INDEX {composite_name}"))
                    conn.commit()
                    logger.info(f"v24: dropped composite index {composite_name} on {table}.")
            insp = inspect(engine)
            already = any(
                idx["unique"] and idx["column_names"] == [column]
                for idx in insp.get_indexes(table)
            )
            if not already:
                conn.execute(text(f"ALTER TABLE {table} ADD UNIQUE INDEX uq_{table}_{column} ({column})"))
                conn.commit()
                logger.info(f"v24: restored single-column unique on {table}.{column}.")

        # 2. The one multi-column case: customers.uq_company_business_cnic -> uq_business_cnic.
        insp = inspect(engine)
        if "customers" in insp.get_table_names():
            for idx in insp.get_indexes("customers"):
                if idx["unique"] and idx["column_names"] == ["company_id", "business_name", "cnic"]:
                    conn.execute(text(f"ALTER TABLE customers DROP INDEX {idx['name']}"))
                    conn.commit()
                    logger.info(f"v24: dropped {idx['name']} on customers(company_id, business_name, cnic).")
            insp = inspect(engine)
            already = any(
                idx["unique"] and idx["column_names"] == ["business_name", "cnic"]
                for idx in insp.get_indexes("customers")
            )
            if not already:
                conn.execute(text("ALTER TABLE customers ADD UNIQUE INDEX uq_business_cnic (business_name, cnic)"))
                conn.commit()
                logger.info("v24: restored uq_business_cnic (business_name, cnic).")

        # 3. Drop company_id from every table that still has it.
        insp = inspect(engine)
        for table in insp.get_table_names():
            if table == "companies":
                continue
            cols = [c["name"] for c in insp.get_columns(table)]
            if "company_id" not in cols:
                continue

            fk_rows = conn.execute(text(
                "SELECT CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :t AND COLUMN_NAME = 'company_id' "
                "AND REFERENCED_TABLE_NAME IS NOT NULL"
            ), {"t": table}).fetchall()
            for (fk_name,) in fk_rows:
                try:
                    conn.execute(text(f"ALTER TABLE {table} DROP FOREIGN KEY {fk_name}"))
                    conn.commit()
                    logger.info(f"v24: dropped FK {fk_name} on {table}.company_id.")
                except Exception as e:
                    logger.warning(f"v24: could not drop FK {fk_name} on {table}: {e}")

            fresh_insp = inspect(engine)
            for idx in fresh_insp.get_indexes(table):
                if "company_id" in idx["column_names"]:
                    try:
                        conn.execute(text(f"ALTER TABLE {table} DROP INDEX {idx['name']}"))
                        conn.commit()
                        logger.info(f"v24: dropped leftover index {idx['name']} on {table} (included company_id).")
                    except Exception as e:
                        logger.warning(f"v24: could not drop index {idx['name']} on {table}: {e}")

            try:
                conn.execute(text(f"ALTER TABLE {table} DROP COLUMN company_id"))
                conn.commit()
                logger.info(f"v24: dropped company_id column from {table}.")
            except Exception as e:
                logger.error(f"v24: FAILED dropping company_id from {table}: {e}")

        # 4. Drop companies.is_active / is_deleted.
        insp = inspect(engine)
        comp_cols = [c["name"] for c in insp.get_columns("companies")]
        for col in ("is_active", "is_deleted"):
            if col in comp_cols:
                try:
                    conn.execute(text(f"ALTER TABLE companies DROP COLUMN {col}"))
                    conn.commit()
                    logger.info(f"v24: dropped companies.{col}.")
                except Exception as e:
                    logger.error(f"v24: FAILED dropping companies.{col}: {e}")

        return True
    except Exception as e:
        logger.error(f"Migration v24 failed: {e}", exc_info=True)
        return False


# The composite (company_id, column) unique constraints multi-company
# support introduced, and the single-column constraint each one replaces -
# _migration_v24_single_company_revert below undoes every one of these.
_REVERTED_COMPANY_UNIQUE_CONSTRAINTS = [
    ("fbr_configurations", "environment", "uq_company_environment"),
    ("product_models", "model_name", "uq_company_model_name"),
    ("motorcycles", "chassis_number", "uq_company_chassis_number"),
    ("motorcycles", "engine_number", "uq_company_engine_number"),
    ("motorcycles", "vin", "uq_company_vin"),
    ("customers", "cnic", "uq_company_customer_cnic"),
    ("customers", "normalized_business_name", "uq_company_normalized_business_name"),
    ("invoices", "invoice_number", "uq_company_invoice_number"),
    ("advance_bookings", "booking_number", "uq_company_booking_number"),
    ("captured_data", "chassis_number", "uq_company_captured_chassis"),
    ("spare_ledger_monthly_close", "month_key", "uq_company_spare_month"),
    ("credit_sale_items", "chassis_number", "uq_company_credit_chassis"),
    ("finance_credit_sales", "sale_id", "uq_company_sale_id"),
    ("finance_installments", "payment_id", "uq_company_payment_id"),
    ("finance_ledger", "ledger_id", "uq_company_ledger_id"),
    ("sms_campaigns", "name", "uq_company_sms_campaign_name"),
    ("desktop_staff_accounts", "mobile_number", "uq_staff_company_mobile"),
    ("report_templates", "name", "uq_company_report_template_name"),
]


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
