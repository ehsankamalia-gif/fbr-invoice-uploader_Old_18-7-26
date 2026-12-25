"""Add finance installment penalty/discount columns when the shared table is behind."""

import logging

from django.db import connection

logger = logging.getLogger(__name__)


def ensure_finance_installment_adjustment_columns():
    try:
        with connection.cursor() as cursor:
            cursor.execute('SHOW COLUMNS FROM finance_installments')
            existing = {row[0] for row in cursor.fetchall()}
            missing = [name for name in ('penalty_amount', 'discount_amount') if name not in existing]
            for name in missing:
                cursor.execute(
                    f'ALTER TABLE finance_installments ADD COLUMN {name} FLOAT DEFAULT 0.0'
                )
                logger.info('Added %s to finance_installments', name)
    except Exception:
        logger.exception('Could not ensure finance installment penalty/discount columns')
