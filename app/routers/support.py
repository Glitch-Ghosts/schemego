from fastapi import APIRouter

from ..constants import FAQ, TERMS_TEXT

router = APIRouter(prefix="/support", tags=["help & support"])


@router.get("/terms")
def terms():
    return {"title": "Terms and Conditions", "text": TERMS_TEXT}


@router.get("/faq")
def faq():
    return {"title": "Help & Support", "faq": FAQ, "delete_account_endpoint": "DELETE /me"}
