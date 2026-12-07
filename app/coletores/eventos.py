"""Coletor de eventos de networking.

Duas fontes, ambas permitidas:
1. Páginas públicas de agendas (Sympla, entidades empresariais...) configuradas em IC_EVENTOS_PAGINAS.
   Antes de ler, o robots.txt do site é consultado; se não permitir, a página é pulada.
   Lemos apenas os dados estruturados schema.org/Event (JSON-LD) que os sites publicam para buscadores.
2. Notícias (Google News e Bing News RSS) sobre eventos empresariais na região. A data do evento é
   lida do texto ("12 de dezembro às 19h", "dia 12/12"); eventos que já passaram, notícias que contam
   um evento encerrado e notícias antigas (IC_EVENTOS_DIAS) são descartados.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import quote_plus

import feedparser
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.coletores.base import Achado, Coletor, chave_hash, http_client, permitido_por_robots
from app.coletores.extracao import data_evento, extrair, ja_aconteceu
from app.coletores.noticias import _data, _regional, conteudo_entry, limpar_html, link_real, url_bing, url_google
from app.config import get_settings
from app.services.analise import _norm
from app.services.eventos import agora as agora_local
from app.services.eventos import arquivar_passados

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
    """Data ISO do schema.org. Com fuso (ex.: "Z" ou "-03:00"), converte para o horário local configurado."""
    if not v or not isinstance(v, str):
        return None
    try:
        d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            d = datetime.fromisoformat(v.strip()[:10])
        except ValueError:
            return None
    if d.tzinfo is not None:
        try:
            d = d.astimezone(ZoneInfo(get_settings().timezone))
        except Exception:
            pass
        d = d.replace(tzinfo=None)
    return d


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
    descricao = ("Busca palestras, feiras, encontros empresariais e cursos em Juiz de Fora e região, "
                 "só com eventos futuros e notícias recentes.")
    frequencia = "varias_vezes_ao_dia"

    def __init__(self, paginas_html: dict[str, str] | None = None, feeds_xml: dict[str, str] | None = None):
        self._paginas = paginas_html
        self._feeds = feeds_xml

    def coletar(self, db: Session) -> list[Achado]:
        cfg = get_settings()
        achados: dict[str, Achado] = {}
        arquivar_passados(db)  # tira das listas o que já passou antes de buscar novidades
        agora = agora_local()
        horizonte = agora + timedelta(days=cfg.eventos_horizonte_dias)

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
                    if e["fim"] and e["fim"] < agora:
                        continue  # já terminou
                    if not e["fim"] and e["inicio"] and e["inicio"].date() < agora.date():
                        continue  # começou antes de hoje
                    if e["inicio"] and e["inicio"] > horizonte:
                        continue  # longe demais
                    if e["cidade"] and not _regional(e["cidade"]) and not _regional(e["titulo"] + " " + (e["local"] or "")):
                        continue
                    k = chave_hash(_norm(e["titulo"]), e["inicio"].date().isoformat() if e["inicio"] else "")
                    achados.setdefault(k, Achado(chave=k, tipo="evento", titulo=e["titulo"], url=e["url"], publicado_em=None,
                                                 dados={**e, "fonte": url.split("/")[2]}))

            # 2) Notícias sobre eventos (recentes, com data futura quando ela aparece no texto)
            motores = {m.lower() for m in cfg._lista(cfg.noticias_motores)}
            feeds = self._feeds
            if feeds is None:
                feeds = {}
                for q in cfg._lista(cfg.eventos_buscas, "|"):
                    if "google" in motores:
                        feeds[url_google(q, cfg.eventos_dias)] = None
                    if "bing" in motores:
                        feeds[url_bing(q)] = None
            limite = agora - timedelta(days=cfg.eventos_dias)
            itens = []
            for url, xml in feeds.items():
                try:
                    if xml is None:
                        r = c.get(url)
                        r.raise_for_status()
                        xml = r.text
                except Exception:
                    continue
                fonte = "Bing News" if "bing.com" in url else "Google News" if "news.google" in url else url.split("/")[2]
                for it in feedparser.parse(xml).entries:
                    itens.append((it, fonte))
            itens.sort(key=lambda x: _data(x[0]) or datetime.min, reverse=True)  # mais recentes primeiro
            for it, fonte in itens:
                titulo = limpar_html(it.get("title", ""))
                resumo = conteudo_entry(it)
                pub = _data(it)
                texto = f"{titulo}. {resumo}"
                if (pub and pub < limite) or not _regional(texto):
                    continue
                if ja_aconteceu(texto):
                    continue  # notícia sobre evento que já aconteceu
                inicio = data_evento(texto, (pub or agora).date(), agora.date())
                if inicio and (inicio.date() < agora.date() or inicio > horizonte):
                    continue
                titulo_limpo = titulo.rsplit(" - ", 1)[0]
                k = chave_hash(_norm(titulo_limpo))
                if k in achados:
                    continue
                org = extrair(titulo, resumo).organizacao
                nota = "" if inicio else "\n(Data e local a confirmar no link da notícia.)"
                achados[k] = Achado(chave=k, tipo="evento", titulo=titulo, url=link_real(it.get("link")), publicado_em=pub, dados={
                    "titulo": titulo_limpo, "descricao": f"{resumo[:1500]}{nota}", "inicio": inicio, "organizador": org,
                    "cidade": cfg.cidade_base if _norm(cfg.cidade_base) in _norm(texto) else None,
                    "url": link_real(it.get("link")), "fonte": fonte,
                })
        return list(achados.values())
