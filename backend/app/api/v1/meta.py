from fastapi import APIRouter

from app.core.disclaimer import DISCLAIMER_VERSION, Lang, get_disclaimer
from app.schemas.meta import Disclaimer

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/disclaimer", response_model=Disclaimer, summary="Legal disclaimer text")
async def disclaimer(lang: Lang = Lang.TR) -> Disclaimer:
    return Disclaimer(lang=lang, version=DISCLAIMER_VERSION, text=get_disclaimer(lang))
