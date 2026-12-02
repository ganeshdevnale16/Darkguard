"""Subscription plans and their limits. Enforced in the API service layer, never only in the UI."""
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DigitalAsset, Membership, Organization, ScanJob

PLANS = {
    # price in INR per month, ex-GST (blueprint section 21)
    "trial": {"price_inr": 0, "assets": 2, "scans_per_month": 20, "users": 3, "marketplaces": 1, "excel": True,
              "ai": True, "scheduled": True},
    "starter": {"price_inr": 4999, "assets": 1, "scans_per_month": 20, "users": 3, "marketplaces": 0, "excel": False,
                "ai": True, "scheduled": False},
    "growth": {"price_inr": 14999, "assets": 5, "scans_per_month": 150, "users": 10, "marketplaces": 1, "excel": True,
               "ai": True, "scheduled": True},
    "professional": {"price_inr": 29999, "assets": 15, "scans_per_month": 500, "users": 25, "marketplaces": 5,
                     "excel": True, "ai": True, "scheduled": True},
    "enterprise": {"price_inr": None, "assets": 10_000, "scans_per_month": 100_000, "users": 10_000,
                   "marketplaces": 100, "excel": True, "ai": True, "scheduled": True},
}


def limits(db: Session, org_id) -> dict:
    org = db.get(Organization, org_id)
    return PLANS.get(org.plan, PLANS["starter"])


def usage(db: Session, org_id) -> dict:
    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    from app.models import MarketplaceConnection

    return {
        "assets": db.scalar(select(func.count()).select_from(DigitalAsset).where(
            DigitalAsset.org_id == org_id, DigitalAsset.deleted_at.is_(None))),
        "scans_per_month": db.scalar(select(func.count()).select_from(ScanJob).where(
            ScanJob.org_id == org_id, ScanJob.created_at >= month_start)),
        "users": db.scalar(select(func.count()).select_from(Membership).where(
            Membership.org_id == org_id, Membership.status == "active")),
        "marketplaces": db.scalar(select(func.count()).select_from(MarketplaceConnection).where(
            MarketplaceConnection.org_id == org_id)),
    }


def enforce(db: Session, org_id, resource: str) -> None:
    lim, used = limits(db, org_id), usage(db, org_id)
    if used[resource] >= lim[resource]:
        org = db.get(Organization, org_id)
        raise HTTPException(402, f"plan limit reached: {resource} ({used[resource]}/{lim[resource]} on plan '{org.plan}')")
