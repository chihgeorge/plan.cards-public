"""Scheduled jobs. Vercel Cron (backend/vercel.json) or a host crontab calls
these with `Authorization: Bearer <CRON_SECRET>`. Without a matching secret
every route answers 404, like an unknown path."""
import hmac

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.routers.auth import _get_auth_mode
from app.services import plaid_service, plaid_sync

router = APIRouter(prefix="/api/cron", tags=["cron"])


def _require_cron_secret(authorization: str = Header("")) -> None:
    expected = settings.cron_secret
    if not expected or not hmac.compare_digest(authorization.encode(), f"Bearer {expected}".encode()):
        raise HTTPException(status_code=404, detail="Not Found")


@router.get("/plaid-sync", dependencies=[Depends(_require_cron_secret)])
def plaid_sync_job(db: Session = Depends(get_db)):
    if not plaid_service.plaid_enabled(_get_auth_mode(db)):
        raise HTTPException(status_code=404, detail="Not Found")
    return plaid_sync.sync_all(db)
