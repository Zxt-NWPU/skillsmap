import hashlib, secrets, time
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from sqlalchemy import select, func
from skillsmap.models.entities import SessionToken, User, AuthAttempt
from skillsmap.core.errors import ApiFailure, new_id

COOKIE = "skillsmap_session"
passwords = PasswordHasher()
DUMMY = passwords.hash(secrets.token_urlsafe(32))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def origin(request, settings):
    if request.headers.get("origin") not in settings.origins:
        raise ApiFailure("FORBIDDEN", "请求来源不允许", 403)


def current_session(db_session, request, settings, write=False, user_required=True):
    row = db_session.get(SessionToken, digest(request.cookies.get(COOKIE, "")))
    if (
        row is None
        or row.expires_at < time.time()
        or (user_required and row.user_id is None)
    ):
        raise ApiFailure("UNAUTHENTICATED", "请先登录", 401)
    if write:
        origin(request, settings)
        if not secrets.compare_digest(
            request.headers.get("x-csrf-token", ""), row.csrf
        ):
            raise ApiFailure("FORBIDDEN", "会话校验失败，请刷新后重试", 403)
    return row


def issue(session, response, settings, user_id=None):
    token = secrets.token_urlsafe(32)
    row = SessionToken(
        token_hash=digest(token),
        user_id=user_id,
        csrf=secrets.token_urlsafe(32),
        expires_at=time.time() + settings.session_seconds,
    )
    session.add(row)
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_seconds,
        httponly=True,
        secure=settings.secure_cookie,
        samesite="strict",
        path="/",
    )
    return row


def auth_view(session, row, settings):
    user = session.get(User, row.user_id) if row.user_id else None
    return {
        "user": {"user_id": user.id, "username": user.username} if user else None,
        "csrf_token": row.csrf,
        "algorithm_mode": "mock" if settings.enable_mock else "not_configured",
    }


def rate_limit(db, request):
    ip_hash = digest(request.client.host if request.client else "unknown")
    with db.transaction() as session:
        # Serialize attempts per address on PostgreSQL, including failed login attempts.
        if db.engine.dialect.name == "postgresql":
            from sqlalchemy import text

            session.execute(
                text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": int(ip_hash[:15], 16)},
            )
        count = session.scalar(
            select(func.count())
            .select_from(AuthAttempt)
            .where(
                AuthAttempt.address_hash == ip_hash, AuthAttempt.at > time.time() - 300
            )
        )
        if count >= 20:
            raise ApiFailure("RATE_LIMITED", "请求过于频繁，请稍后重试", 429, True)
        session.add(AuthAttempt(id=new_id(), address_hash=ip_hash, at=time.time()))


def verify_password(hash, password):
    try:
        return passwords.verify(hash, password)
    except (VerifyMismatchError, VerificationError):
        return False
