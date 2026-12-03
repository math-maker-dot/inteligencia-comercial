"""Coletor de notícias: Google News RSS (buscas) e feeds RSS de portais locais.

Feeds RSS são publicados justamente para leitura automatizada; não há raspagem de páginas.
Só vira oportunidade a notícia que tenha sinal profissional (abertura, expansão, cargo...) e
relação com a região configurada.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import quote_plus

import feedparser
from sqlalchemy.orm import Session

from app.coletores.base import Achado, Coletor, chave_hash, http_client
from app.config import get_settings
from app.services.analise import _norm, detectar_sinais

GOOGLE_NEWS = "https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419"

# Palavras que começam com maiúscula mas não são nomes de empresa/pessoa.
_IGNORAR = {"juiz", "de", "fora", "zona", "da", "mata", "minas", "gerais", "mg", "prefeitura", "governo", "brasil",
            "a", "o", "as", "os", "em", "no", "na", "nesta", "neste", "nova", "novo", "com", "e", "do", "dos", "das",
            "segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo", "jf", "rio", "câmara", "estado"}
_CONECTORES = {"de", "da", "do", "das", "dos", "e", "&"}


def limpar_html(txt: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", txt or ""))).strip()


def extrair_entidade(titulo: str) -> str | None:
    """Heurística simples: primeira sequência de palavras capitalizadas que não seja a cidade/órgão público."""
    titulo = re.sub(r"\s+-\s+[^-]+$", "", titulo or "")  # remove " - Nome do Portal" do Google News
    palavras = re.findall(r"[\wÀ-ÿ&'.]+", titulo)
    melhor: list[str] = []
    atual: list[str] = []
    for w in palavras + ["."]:
        cap = w[:1].isupper() or w.isupper() and len(w) > 1
        if cap and w.lower() not in _IGNORAR:
            atual.append(w)
        elif atual and w.lower() in _CONECTORES:
            atual.append(w)
        else:
            while atual and atual[-1].lower() in _CONECTORES:
                atual.pop()
            if len(atual) > len(melhor):
                melhor = atual
            atual = []
    nome = " ".join(melhor).strip()
    return nome if len(nome) >= 3 else None


def _data(entry) -> datetime | None:
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime(*t[:6], tzinfo=timezone.utc).replace(tzinfo=None) if t else None


def _regional(texto: str) -> bool:
    cfg = get_settings()
    t = _norm(texto)
    return any(_norm(c) in t for c in cfg.cidades) or "zona da mata" in t


class ColetorNoticias(Coletor):
    nome = "noticias"
    titulo = "Notícias (Google News e portais locais)"
    descricao = "Busca notícias de abertura, expansão, investimentos e mudanças de cargo na região."
    frequencia = "diaria"

    def __init__(self, feeds_xml: dict[str, str] | None = None):
        # feeds_xml permite injetar conteúdo (testes ou uso offline): {url: xml}
        self._injetado = feeds_xml

    def urls(self) -> list[tuple[str, str, bool]]:
        """(url, nome_fonte, exige_mencao_regional)"""
        cfg = get_settings()
        out = [(GOOGLE_NEWS.format(q=quote_plus(q)), "Google News", True) for q in cfg._lista(cfg.noticias_buscas, "|")]
        out += [(u, None, True) for u in cfg._lista(cfg.noticias_feeds)]
        return out

    def _baixar(self, url: str) -> str | None:
        if self._injetado is not None:
            return self._injetado.get(url)
        with http_client() as c:
            r = c.get(url)
            r.raise_for_status()
            return r.text

    def coletar(self, db: Session) -> list[Achado]:
        cfg = get_settings()
        limite = datetime.now() - timedelta(days=cfg.noticias_dias)
        achados: dict[str, Achado] = {}
        for url, nome_fonte, exige_regional in self.urls():
            try:
                xml = self._baixar(url)
            except Exception:  # uma fonte fora do ar não interrompe as demais
                continue
            if not xml:
                continue
            feed = feedparser.parse(xml)
            fonte_feed = nome_fonte or limpar_html(feed.feed.get("title", "")) or url
            for e in feed.entries:
                titulo = limpar_html(e.get("title", ""))
                resumo = limpar_html(e.get("summary", ""))
                link = e.get("link")
                pub = _data(e)
                if pub and pub < limite:
                    continue
                texto = f"{titulo}. {resumo}"
                if exige_regional and not _regional(texto):
                    continue
                sinais, fatos = detectar_sinais(texto)
                if not sinais or all(s.codigo == "tema_financeiro" for s in sinais):
                    continue  # sem sinal profissional concreto
                portal = fonte_feed
                if nome_fonte == "Google News" and " - " in titulo:
                    portal = titulo.rsplit(" - ", 1)[1]
                entidade = extrair_entidade(titulo)
                chave = chave_hash(_norm(re.sub(r"\s+-\s+[^-]+$", "", titulo)))  # mesma manchete em portais diferentes
                if chave in achados:
                    continue
                achados[chave] = Achado(
                    chave=chave, tipo="oportunidade", titulo=titulo, url=link, publicado_em=pub,
                    dados={
                        "nome": entidade or titulo[:120],
                        "tipo": "empresa",
                        "organizacao": entidade,
                        "cidade": cfg.cidade_base if _norm(cfg.cidade_base) in _norm(texto) else None,
                        "fonte_tipo": "noticia",
                        "fonte_nome": portal,
                        "contexto": texto,
                        "etapa": "identificada" if entidade else "em_pesquisa",
                        "notas": None if entidade else "Nome extraído automaticamente não confiável: confirme quem é a pessoa/empresa na matéria.",
                    },
                )
        return list(achados.values())
