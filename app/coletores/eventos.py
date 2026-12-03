"""Coletor de eventos de networking.

Duas fontes, ambas permitidas:
1. Páginas públicas de agendas (Sympla, entidades empresariais...) configuradas em IC_EVENTOS_PAGINAS.
   Antes de ler, o robots.txt do site é consultado; se não permitir, a página é pulada.
   Lemos apenas os dados estruturados schema.org/Event (JSON-LD) que os sites publicam para buscadores.
2. Google News RSS com buscas sobre eventos empresariais na região (data a confirmar no link).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from urllib.parse import quote_plus

import feedparser
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.coletores.base import Achado, Coletor, chave_hash, http_client, permitido_por_robots
from app.coletores.noticias import GOOGLE_NEWS, _data, _regional, limpar_html
from app.config import get_settings
from app.services.analise import _norm

TIPOS_EVENTO = {"event", "businessevent", "educationevent", "socialevent", "exhibitionevent", "festival"}


def _iter_jsonld(obj):
    if isinstance(obj, list):
        for o in obj:
            yield from _iter_jsonld(o)
    elif isinstance(obj, dict):
        if "@graph" in obj:
            yield from _iter_jsonld(obj["@graph"])
        tipo = obj.get("@type")
        tipos = tipo if isinstance(tipo, list) else [tipo]
        if any(isinstance(t, str) and t.lower() in TIPOS_EVENTO for t in tipos):
            yield obj
        for k in ("itemListElement", "item", "subEvent"):
            if k in obj:
                yield from _iter_jsonld(obj[k])


def _dt(v) -> datetime | None:
    if not v or not isinstance(v, str):
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d.replace(tzinfo=None)
    except ValueError:
        return None


def _nome(v) -> str | None:
    if isinstance(v, dict):
        return v.get("name")
    if isinstance(v, list) and v:
        return _nome(v[0])
    return v if isinstance(v, str) else None


def eventos_de_html(html: str, url_pagina: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for s in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            dados = json.loads(s.string or s.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        for ev in _iter_jsonld(dados):
            loc = ev.get("location") or {}
            if isinstance(loc, list):
                loc = loc[0] if loc else {}
            end = loc.get("address") if isinstance(loc, dict) else None
            cidade = end.get("addressLocality") if isinstance(end, dict) else None
            local = loc.get("name") if isinstance(loc, dict) else None
            if isinstance(end, str):
                local = ", ".join(filter(None, [local, end]))
            out.append({
                "titulo": limpar_html(ev.get("name") or ""), "inicio": _dt(ev.get("startDate")), "fim": _dt(ev.get("endDate")),
                "local": local, "cidade": cidade, "url": ev.get("url") or url_pagina,
                "organizador": _nome(ev.get("organizer")), "descricao": limpar_html(ev.get("description") or "")[:1500],
            })
    return [e for e in out if e["titulo"]]


class ColetorEventos(Coletor):
    nome = "eventos"
    titulo = "Eventos e networking (agendas públicas e notícias)"
    descricao = "Busca palestras, feiras, encontros empresariais e cursos em Juiz de Fora e região."
    frequencia = "diaria"

    def __init__(self, paginas_html: dict[str, str] | None = None, feeds_xml: dict[str, str] | None = None):
        self._paginas = paginas_html
        self._feeds = feeds_xml

    def coletar(self, db: Session) -> list[Achado]:
        cfg = get_settings()
        achados: dict[str, Achado] = {}

        # 1) Agendas com dados estruturados
        paginas = self._paginas if self._paginas is not None else None
        urls = list(paginas) if paginas is not None else cfg._lista(cfg.eventos_paginas)
        with http_client() as c:
            for url in urls:
                try:
                    if paginas is not None:
                        html = paginas[url]
                    else:
                        if not permitido_por_robots(url, c):
                            continue
                        r = c.get(url)
                        r.raise_for_status()
                        html = r.text
                except Exception:
                    continue
                for e in eventos_de_html(html, url):
                    if e["cidade"] and not _regional(e["cidade"]) and not _regional(e["titulo"] + " " + (e["local"] or "")):
                        continue
                    k = chave_hash(_norm(e["titulo"]), e["inicio"].date().isoformat() if e["inicio"] else "")
                    achados.setdefault(k, Achado(chave=k, tipo="evento", titulo=e["titulo"], url=e["url"], publicado_em=None,
                                                 dados={**e, "fonte": url.split("/")[2]}))

            # 2) Notícias sobre eventos
            feeds = self._feeds if self._feeds is not None else {
                GOOGLE_NEWS.format(q=quote_plus(q)): None for q in cfg._lista(cfg.eventos_buscas, "|")}
            limite = datetime.now() - timedelta(days=30)
            for url, xml in feeds.items():
                try:
                    if xml is None:
                        r = c.get(url)
                        r.raise_for_status()
                        xml = r.text
                except Exception:
                    continue
                for it in feedparser.parse(xml).entries:
                    titulo = limpar_html(it.get("title", ""))
                    resumo = limpar_html(it.get("summary", ""))
                    pub = _data(it)
                    if (pub and pub < limite) or not _regional(f"{titulo} {resumo}"):
                        continue
                    k = chave_hash(_norm(titulo.rsplit(" - ", 1)[0]))
                    achados.setdefault(k, Achado(chave=k, tipo="evento", titulo=titulo, url=it.get("link"), publicado_em=pub, dados={
                        "titulo": titulo.rsplit(" - ", 1)[0], "descricao": f"{resumo}\n(Data e local a confirmar no link da notícia.)",
                        "cidade": cfg.cidade_base if _norm(cfg.cidade_base) in _norm(titulo + resumo) else None,
                        "url": it.get("link"), "fonte": "Google News",
                    }))
        return list(achados.values())
