"""Authentication: registration, login with lockout, TOTP MFA, refresh-token rotation, sessions."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, audit_ctx, get_db, get_principal, get_user
from app.core import audit, mailer
from app.core.config import get_settings
from app.core.crypto import decrypt_json, encrypt_json
from app.core.security import (
    create_access_token,
    create_mfa_challenge_token,
    decode_token,
    hash_password,
    new_opaque_token,
    new_totp_secret,
    sha256_hex,
    totp_uri,
    verify_password,
    verify_totp,
)
from app.models import AuthEvent, AuthSession, Membership, Organization, User

router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(prefix="/me", tags=["me"])
REFRESH_COOKIE = "dg_refresh"


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    full_name: str = Field(min_length=1, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class MfaIn(BaseModel):
    challenge_token: str
    code: str


class CodeIn(BaseModel):
    code: str


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    password: str = Field(min_length=12, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    mfa: bool
    user: dict


def _user_out(u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "full_name": u.full_name, "email_verified": u.email_verified,
            "mfa_enabled": u.mfa_enabled, "is_platform_admin": u.is_platform_admin}


def _auth_event(db: Session, request: Request, event: str, success: bool, user: User | None = None, email=None):
    db.add(AuthEvent(user_id=user.id if user else None, email=email or (user.email if user else None), event=event,
                     success=success, ip=request.client.host if request.client else None,
                     user_agent=request.headers.get("user-agent")))


def _dev_echo(payload: dict) -> dict:
    """Outside production, echo one-time tokens so local setups work without an email server."""
    return payload if get_settings().env != "production" else {}


def _issue(db: Session, request: Request, response: Response, user: User, mfa_passed: bool) -> TokenOut:
    s = get_settings()
    refresh = new_opaque_token()
    sess = AuthSession(user_id=user.id, refresh_hash=sha256_hex(refresh), mfa_passed=mfa_passed,
                       ip=request.client.host if request.client else None,
                       user_agent=request.headers.get("user-agent"),
                       expires_at=datetime.now(UTC) + timedelta(days=s.refresh_token_days))
    db.add(sess)
    db.flush()
    response.set_cookie(REFRESH_COOKIE, refresh, httponly=True, secure=s.cookie_secure, samesite="strict",
                        max_age=s.refresh_token_days * 86400, path="/api/v1/auth")
    return TokenOut(access_token=create_access_token(user.id, sess.id, mfa_passed), mfa=mfa_passed,
                    user=_user_out(user))


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(409, "an account with this email already exists")
    required = get_settings().email_verification_required
    token = new_opaque_token()
    user = User(email=email, full_name=body.full_name, password_hash=hash_password(body.password),
                email_verified=not required, email_verify_token_hash=sha256_hex(token) if required else None)
    db.add(user)
    db.flush()
    if required:
        mailer.send(email, "Verify your DarkGuard AI email", f"Your verification token: {token}")
    audit.record(db, audit_ctx(request, Principal(user, None)), "auth.registered", resource_type="user",
                 resource_id=user.id, after={"email_verification_required": required})
    out = {"user": _user_out(user), "verification_required": required}
    return {**out, **_dev_echo({"dev_verification_token": token})} if required else out


@router.post("/verify-email")
def verify_email(body: dict, request: Request, db: Session = Depends(get_db)):
    token = str(body.get("token", ""))
    user = db.scalar(select(User).where(User.email_verify_token_hash == sha256_hex(token)))
    if not token or not user:
        raise HTTPException(400, "invalid verification token")
    user.email_verified, user.email_verify_token_hash = True, None
    audit.record(db, audit_ctx(request, Principal(user, None)), "auth.email_verified", resource_type="user",
                 resource_id=user.id)
    return {"verified": True}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    email = body.email.lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    generic = HTTPException(401, "invalid email or password")
    if not user:
        _auth_event(db, request, "login", False, email=email)
        db.commit()
        raise generic
    now = datetime.now(UTC)
    if user.locked_until and user.locked_until > now:
        _auth_event(db, request, "login_locked", False, user)
        db.commit()
        raise HTTPException(423, "account temporarily locked; try again later")
    if user.status != "active" or not verify_password(user.password_hash, body.password):
        _auth_event(db, request, "login", False, user)
        db.flush()
        window = now - timedelta(minutes=s.lockout_window_minutes)
        fails = db.scalar(select(func.count()).select_from(AuthEvent).where(
            AuthEvent.user_id == user.id, AuthEvent.event == "login", AuthEvent.success.is_(False),
            AuthEvent.created_at > window))
        if fails >= s.lockout_threshold:
            user.locked_until = now + timedelta(minutes=s.lockout_window_minutes)
            audit.record(db, audit_ctx(request, Principal(user, None)), "auth.account_locked",
                         resource_type="user", resource_id=user.id)
        db.commit()
        raise generic
    if not user.email_verified and get_settings().email_verification_required:
        raise HTTPException(403, "verify your email before signing in")
    _auth_event(db, request, "login", True, user)
    if user.mfa_enabled:
        return {"mfa_required": True, "challenge_token": create_mfa_challenge_token(user.id)}
    out = _issue(db, request, response, user, mfa_passed=False)
    audit.record(db, audit_ctx(request, Principal(user, None)), "auth.login", resource_type="user",
                 resource_id=user.id)
    return out


@router.post("/mfa/verify")
def mfa_verify(body: MfaIn, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        data = decode_token(body.challenge_token, "mfa_challenge")
    except Exception:
        raise HTTPException(401, "challenge expired; sign in again")
    user = db.get(User, uuid.UUID(data["sub"]))
    secret = decrypt_json(user.mfa_secret_enc).get("secret") if user else None
    if not user or not secret or not verify_totp(secret, body.code):
        if user:
            _auth_event(db, request, "mfa", False, user)
            db.commit()
        raise HTTPException(401, "invalid code")
    _auth_event(db, request, "mfa", True, user)
    out = _issue(db, request, response, user, mfa_passed=True)
    audit.record(db, audit_ctx(request, Principal(user, None)), "auth.login", resource_type="user",
                 resource_id=user.id, after={"mfa": True})
    return out


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    if request.headers.get("x-requested-with") != "darkguard":  # CSRF guard for the cookie-authenticated call
        raise HTTPException(403, "missing anti-CSRF header")
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise HTTPException(401, "no refresh token")
    h = sha256_hex(token)
    sess = db.scalar(select(AuthSession).where(AuthSession.refresh_hash == h))
    now = datetime.now(UTC)
    if not sess:
        reused = db.scalar(select(AuthSession).where(AuthSession.previous_hashes.contains([h])))
        if reused and not reused.revoked_at:
            # An old token came back: treat as theft and end the whole session family.
            reused.revoked_at = now
            user = db.get(User, reused.user_id)
            audit.record(db, audit_ctx(request, Principal(user, reused.id)), "auth.refresh_reuse_detected",
                         resource_type="session", resource_id=reused.id, result="denied")
            db.commit()
        raise HTTPException(401, "refresh token invalid")
    if sess.revoked_at or sess.expires_at < now:
        raise HTTPException(401, "session ended")
    user = db.get(User, sess.user_id)
    new = new_opaque_token()
    sess.previous_hashes = (sess.previous_hashes or [])[-20:] + [h]
    sess.refresh_hash, sess.last_seen_at = sha256_hex(new), now
    s = get_settings()
    response.set_cookie(REFRESH_COOKIE, new, httponly=True, secure=s.cookie_secure, samesite="strict",
                        max_age=s.refresh_token_days * 86400, path="/api/v1/auth")
    return TokenOut(access_token=create_access_token(user.id, sess.id, sess.mfa_passed), mfa=sess.mfa_passed,
                    user=_user_out(user))


@router.post("/logout")
def logout(request: Request, response: Response, principal: Principal = Depends(get_principal),
           db: Session = Depends(get_db)):
    sess = db.get(AuthSession, principal.session_id) if principal.session_id else None
    if sess:
        sess.revoked_at = datetime.now(UTC)
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    audit.record(db, audit_ctx(request, principal), "auth.logout", resource_type="session",
                 resource_id=principal.session_id)
    return {"ok": True}


@router.post("/password/forgot")
def forgot(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    echo = {}
    if user:
        token = new_opaque_token()
        user.password_reset_token_hash = sha256_hex(token)
        user.password_reset_expires = datetime.now(UTC) + timedelta(minutes=30)
        mailer.send(user.email, "Reset your DarkGuard AI password", f"Reset token (valid 30 minutes): {token}")
        audit.record(db, audit_ctx(request, Principal(user, None)), "auth.password_reset_requested",
                     resource_type="user", resource_id=user.id)
        echo = _dev_echo({"dev_reset_token": token})
    return {"ok": True, **echo}  # same response whether or not the account exists


@router.post("/password/reset")
def reset(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.password_reset_token_hash == sha256_hex(body.token)))
    if not user or not user.password_reset_expires or user.password_reset_expires < datetime.now(UTC):
        raise HTTPException(400, "invalid or expired reset token")
    user.password_hash = hash_password(body.password)
    user.password_reset_token_hash = user.password_reset_expires = None
    user.locked_until = None
    for sess in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))):
        sess.revoked_at = datetime.now(UTC)
    audit.record(db, audit_ctx(request, Principal(user, None)), "auth.password_reset", resource_type="user",
                 resource_id=user.id)
    return {"ok": True}


@router.post("/mfa/enroll")
def mfa_enroll(request: Request, user: User = Depends(get_user), db: Session = Depends(get_db)):
    if user.mfa_enabled:
        raise HTTPException(409, "MFA already enabled")
    secret = new_totp_secret()
    user.mfa_secret_enc = encrypt_json({"secret": secret, "pending": True})
    return {"otpauth_uri": totp_uri(secret, user.email), "secret": secret}


@router.post("/mfa/confirm")
def mfa_confirm(body: CodeIn, request: Request, principal: Principal = Depends(get_principal),
                db: Session = Depends(get_db)):
    user = principal.user
    secret = decrypt_json(user.mfa_secret_enc).get("secret") if user and user.mfa_secret_enc else None
    if not secret or not verify_totp(secret, body.code):
        raise HTTPException(400, "invalid code")
    user.mfa_secret_enc = encrypt_json({"secret": secret})
    user.mfa_enabled = True
    sess = db.get(AuthSession, principal.session_id)
    sess.mfa_passed = True
    audit.record(db, audit_ctx(request, principal), "auth.mfa_enabled", resource_type="user", resource_id=user.id)
    return {"mfa_enabled": True, "access_token": create_access_token(user.id, sess.id, True)}


@router.post("/mfa/disable")
def mfa_disable(body: CodeIn, request: Request, principal: Principal = Depends(get_principal),
                db: Session = Depends(get_db)):
    user = principal.user
    secret = decrypt_json(user.mfa_secret_enc).get("secret") if user.mfa_secret_enc else None
    if not user.mfa_enabled or not secret or not verify_totp(secret, body.code):
        raise HTTPException(400, "invalid code")
    user.mfa_enabled, user.mfa_secret_enc = False, None
    audit.record(db, audit_ctx(request, principal), "auth.mfa_disabled", resource_type="user", resource_id=user.id)
    return {"mfa_enabled": False}


# ---------------------------------------------------------------- /me
@me_router.get("")
def me(user: User = Depends(get_user)):
    return _user_out(user)


@me_router.get("/orgs")
def my_orgs(user: User = Depends(get_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Membership, Organization).join(Organization, Organization.id == Membership.org_id)
        .where(Membership.user_id == user.id, Membership.status == "active", Organization.deleted_at.is_(None))
    ).all()
    return [{"id": str(o.id), "name": o.name, "org_type": o.org_type, "roles": m.role_codes, "plan": o.plan,
             "status": o.status, "is_demo": o.is_demo, "hidden_nav": o.hidden_nav or []} for m, o in rows]


@me_router.get("/sessions")
def my_sessions(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuthSession).where(AuthSession.user_id == principal.user.id,
                                                AuthSession.revoked_at.is_(None)).order_by(AuthSession.last_seen_at.desc()))
    return [{"id": str(s.id), "ip": s.ip, "user_agent": s.user_agent, "last_seen_at": s.last_seen_at,
             "created_at": s.created_at, "current": s.id == principal.session_id} for s in rows]


@me_router.delete("/sessions/{session_id}")
def revoke_session(session_id: uuid.UUID, request: Request, principal: Principal = Depends(get_principal),
                   db: Session = Depends(get_db)):
    sess = db.get(AuthSession, session_id)
    if not sess or sess.user_id != principal.user.id:
        raise HTTPException(404, "session not found")
    sess.revoked_at = datetime.now(UTC)
    audit.record(db, audit_ctx(request, principal), "auth.session_revoked", resource_type="session",
                 resource_id=session_id)
    return {"ok": True}


@me_router.get("/login-history")
def login_history(user: User = Depends(get_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuthEvent).where(AuthEvent.user_id == user.id).order_by(AuthEvent.created_at.desc()).limit(50))
    return [{"event": e.event, "success": e.success, "ip": e.ip, "user_agent": e.user_agent, "at": e.created_at}
            for e in rows]
