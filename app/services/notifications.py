import json
import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Notification, PushSubscription, Subscription, User
from .eligibility import build_profile, chance_score, evaluate_scheme

log = logging.getLogger("schemego")


def send_email(to: str, subject: str, body: str) -> None:
    if not settings.smtp_host:
        log.warning("SMTP not configured; email to %s: %s | %s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
            s.starttls()
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_password)
            s.send_message(msg)
    except Exception as e:  # never break the request because mail failed
        log.error("Email send failed: %s", e)


def send_push(db: Session, user_id: int, title: str, body: str, url: str | None = None) -> int:
    if not (settings.vapid_private_key and settings.vapid_public_key):
        return 0
    from pywebpush import WebPushException, webpush
    sent = 0
    for sub in db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id)).all():
        try:
            webpush(
                subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=json.dumps({"title": title, "body": body, "url": url}),
                vapid_private_key=settings.vapid_private_key,
                vapid_claims={"sub": settings.vapid_claim_email},
                timeout=5,
            )
            sent += 1
        except WebPushException as e:
            if e.response is not None and e.response.status_code in (404, 410):
                db.delete(sub)  # browser unsubscribed
            else:
                log.error("Push failed: %s", e)
        except Exception as e:
            log.error("Push failed: %s", e)
    return sent


def notify_group_new_schemes(db: Session, group, schemes: list) -> dict:
    """For each NEW scheme, check every group member's saved profile and alert those who qualify."""
    members = [db.get(User, s.user_id) for s in db.scalars(select(Subscription).where(Subscription.group_id == group.id)).all()]
    alerts = pushes = 0
    for scheme in schemes:
        for user in filter(None, members):
            profile = build_profile(user)
            ev = evaluate_scheme(scheme.eligibility, profile)
            if ev["status"] != "eligible":
                continue
            if db.scalar(select(Notification.id).where(Notification.user_id == user.id, Notification.scheme_id == scheme.id)):
                continue
            pct, _ = chance_score(scheme, ev, profile)
            title = f"New scheme for you: {scheme.name}"
            msg = f"{scheme.benefits or scheme.description} Your estimated chance: {pct}%."
            if scheme.last_date:
                msg += f" Last date to apply: {scheme.last_date.isoformat()}."
            db.add(Notification(user_id=user.id, scheme_id=scheme.id, title=title, message=msg, last_date=scheme.last_date))
            alerts += 1
            pushes += send_push(db, user.id, title, msg, scheme.official_link)
    db.commit()
    return {"new_schemes": len(schemes), "in_app_alerts": alerts, "push_sent": pushes}
