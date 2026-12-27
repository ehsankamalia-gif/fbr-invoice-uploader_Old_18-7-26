"""Shared organization profile stored in the desktop `companies` row."""

import logging

from django.db import connection

from .models import Company

logger = logging.getLogger(__name__)

FALLBACK_NAME = "Ehsan Trader"
_logo_columns_ready = False


def ensure_company_logo_columns():
    """Add invoice-logo columns if an older companies table is missing them.

    Desktop startup already self-heals these fields. The portal must do the
    same, otherwise unmanaged Company queries fail as soon as the model
    includes logo_data_url and logo_name.
    """
    global _logo_columns_ready
    if _logo_columns_ready:
        return True
    try:
        with connection.cursor() as cursor:
            existing = {
                col.name
                for col in connection.introspection.get_table_description(cursor, "companies")
            }
            alters = []
            if "logo_data_url" not in existing:
                alters.append("ADD COLUMN logo_data_url LONGTEXT NULL")
            if "logo_name" not in existing:
                alters.append("ADD COLUMN logo_name VARCHAR(200) NULL")
            for clause in alters:
                cursor.execute(f"ALTER TABLE companies {clause}")
                logger.info("Added companies column via %s", clause)
        _logo_columns_ready = True
        return True
    except Exception:
        logger.exception("Could not ensure companies logo columns.")
        return False


def get_company():
    ensure_company_logo_columns()
    try:
        return Company.objects.order_by("id").first()
    except Exception:
        logger.exception("Full company read failed; retrying without logo columns.")
        try:
            return (
                Company.objects.only(
                    "id", "name", "ntn", "cnic", "address", "phone", "email", "created_at"
                )
                .order_by("id")
                .first()
            )
        except Exception:
            logger.exception("Company read failed.")
            return None


def organization_name():
    company = get_company()
    name = (company.name if company and company.name else "") or FALLBACK_NAME
    return str(name).strip() or FALLBACK_NAME


def organization_branding():
    company = get_company()
    name = organization_name()
    logo = ""
    logo_name = ""
    if company:
        logo = str(getattr(company, "logo_data_url", None) or "")
        logo_name = str(getattr(company, "logo_name", None) or "")
    return {
        "name": name,
        "logo_data_url": logo,
        "logo_name": logo_name,
    }


def organization_profile():
    company = get_company()
    branding = organization_branding()
    return {
        **branding,
        "address": (company.address if company else "") or "",
        "phone": (company.phone if company else "") or "",
        "email": (company.email if company else "") or "",
        "ntn": (company.ntn if company else "") or "",
        "cnic": (company.cnic if company else "") or "",
        "can_manage": True,
    }


def print_organization():
    company = get_company()
    branding = organization_branding()
    return {
        "name": branding["name"],
        "address": (company.address if company else "") or "",
        "phone": (company.phone if company else "") or "",
        "ntn": (company.ntn if company else "") or "",
        "email": (company.email if company else "") or "",
        "logo_data_url": branding["logo_data_url"],
    }
