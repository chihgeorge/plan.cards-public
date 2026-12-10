from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.card_certificate import CardCertificate
from app.models.user import User
from app.routers.auth import require_auth
from app.routers.benefits import _get_card
from app.schemas.card_certificate import CardValueOut, CertificateCreate, CertificateOut, CertificateUpdate
from app.services import value_service
from app.utils.timezone import get_today

router = APIRouter(prefix="/api/cards/{card_id}", tags=["certificates"])


def _get_cert(cert_id: int, card_id: int, db: Session) -> CardCertificate:
    cert = db.query(CardCertificate).filter(CardCertificate.id == cert_id, CardCertificate.card_id == card_id).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")
    return cert


@router.get("/certificates", response_model=list[CertificateOut])
def list_certificates_endpoint(card_id: int, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    return value_service.list_certificates(db, _get_card(card_id, user, db), user.id)


@router.post("/certificates", response_model=CertificateOut, status_code=201)
def create_certificate_endpoint(
    card_id: int, data: CertificateCreate, user: User = Depends(require_auth), db: Session = Depends(get_db)
):
    card = _get_card(card_id, user, db)
    cert = CardCertificate(card_id=card.id, issued_estimated=False, **data.model_dump())
    db.add(cert)
    db.commit()
    db.refresh(cert)
    return cert


@router.put("/certificates/{cert_id}", response_model=CertificateOut)
def update_certificate_endpoint(
    card_id: int, cert_id: int, data: CertificateUpdate,
    user: User = Depends(require_auth), db: Session = Depends(get_db),
):
    _get_card(card_id, user, db)
    cert = _get_cert(cert_id, card_id, db)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name") is None:
        changes.pop("name", None)
    if changes.get("issued_on") is None:
        changes.pop("issued_on", None)
    if changes:
        cert.issued_estimated = False  # an owner-edited row is theirs: never re-dated or dropped
    if changes.get("redeemed_on") and changes["redeemed_on"] > get_today(db, user.id):
        raise HTTPException(status_code=400, detail="A certificate cannot be used in the future")
    if changes.get("redeemed_on", 0) is None:
        changes["redeemed_value_cents"] = None  # unmarking drops the entered price too
    for field, value in changes.items():
        setattr(cert, field, value)
    db.commit()
    db.refresh(cert)
    return cert


@router.delete("/certificates/{cert_id}", status_code=204)
def delete_certificate_endpoint(card_id: int, cert_id: int, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    card = _get_card(card_id, user, db)
    cert = _get_cert(cert_id, card_id, db)
    if cert.template_key in value_service.template_award_keys(card):
        # It would come back on the next read; mark it used or edit it instead.
        raise HTTPException(status_code=400, detail="Certificates from the card template cannot be deleted")
    db.delete(cert)
    db.commit()


@router.get("/value", response_model=CardValueOut | None)
def card_value_endpoint(card_id: int, back: int = 0, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    if back < 0 or back > 30:
        raise HTTPException(status_code=400, detail="back must be between 0 and 30")
    return value_service.card_value(db, _get_card(card_id, user, db), user.id, back)


summary_router = APIRouter(prefix="/api/value", tags=["certificates"])


@summary_router.get("", response_model=list[CardValueOut])
def portfolio_value_endpoint(profile_id: int | None = None, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    return value_service.portfolio_values(db, user.id, profile_id)


@summary_router.get("/certificates", response_model=list[CertificateOut])
def certificates_in_hand_endpoint(profile_id: int | None = None, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    return value_service.certificates_in_hand(db, user.id, profile_id)
