from fastapi import APIRouter

from app.core.disclaimer import DISCLAIMER_VERSION, Lang, get_disclaimer
from app.core.language import current_lang
from app.schemas.meta import Disclaimer

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/disclaimer", response_model=Disclaimer, summary="Legal disclaimer text")
async def disclaimer(lang: Lang | None = None) -> Disclaimer:
    """`lang` overrides the request language (`Accept-Language`)."""
    chosen = lang or current_lang()
    return Disclaimer(lang=chosen, version=DISCLAIMER_VERSION, text=get_disclaimer(chosen))
