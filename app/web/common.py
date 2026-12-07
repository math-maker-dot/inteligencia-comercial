"""Utilidades compartilhadas pelas rotas da interface."""
from datetime import date, datetime

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app import domain
from app.config import BASE_DIR

templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))


def _fmt_data(v) -> str:
    if not v:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    return str(v)


templates.env.filters["data"] = _fmt_data


def _fmt_cnpj(v) -> str:
    from app.services.brasilapi import formatar

    return formatar(v or "")


templates.env.filters["cnpj"] = _fmt_cnpj


def _pendentes_aprovacao() -> int:
    from app.db import SessionLocal
    from app.services.aprovacoes import contar_pendentes

    db = SessionLocal()
    try:
        return contar_pendentes(db)
    except Exception:
        return 0
    finally:
        db.close()


templates.env.globals.update(
    pendentes_aprovacao=_pendentes_aprovacao,
    d=domain,
    label=domain.label,
    hoje=date.today,
)


def render(request: Request, nome: str, **ctx):
    return templates.TemplateResponse(request, nome, ctx)


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def parse_date(v: str | None) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def parse_datetime(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def limpar(v: str | None) -> str | None:
    v = (v or "").strip()
    return v or None


def lista_tags(v: str | None) -> list[str]:
    return [t.strip() for t in (v or "").split(",") if t.strip()]
