"""Coletor de notícias: buscas no Google News e no Bing News (RSS) e feeds RSS de portais locais.

- Tempestivo: as buscas usam o filtro de recência do mecanismo (when:Nd), o período padrão é curto
  (IC_NOTICIAS_DIAS) e a coleta roda várias vezes ao dia (IC_COLETA_FREQUENTE_HORAS).
- Nomes: empresa, pessoa e cargo saem do texto completo (manchete + resumo + conteúdo do feed e,
  quando o robots.txt do portal permite, o corpo da matéria), não só da manchete.
- Só vira oportunidade a notícia com sinal profissional concreto e relação com a região.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qs, quote_plus, urlparse

import feedparser
from sqlalchemy.orm import Session

from app.coletores.base import Achado, Coletor, chave_hash, http_client, permitido_por_robots
from app.coletores.extracao import Extracao, extrair
from app.config import get_settings
from app.services.analise import _norm, detectar_sinais

GOOGLE_NEWS = "https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
BING_NEWS = "https://www.bing.com/news/search?q={q}&format=rss&setlang=pt-BR&cc=BR&qft=sortbydate%3d%221%22"

# Palavras que começam com maiúscula mas não são nomes de empresa/pessoa.
_IGNORAR = {"juiz", "de", "fora", "zona", "da", "mata", "minas", "gerais", "mg", "prefeitura", "governo", "brasil",
            "a", "o", "as", "os", "em", "no", "na", "nesta", "neste", "nova", "novo", "com", "e", "do", "dos", "das",
            "segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo", "jf", "rio", "câmara", "estado"}
_CONECTORES = {"de", "da", "do", "das", "dos", "e", "&"}


def limpar_html(txt: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", txt or ""))).strip()


def extrair_entidade(titulo: str, texto: str = "") -> str | None:
    """Nome da empresa/pessoa citada. Usa o texto completo (extracao.extrair) e, sem resultado, a manchete."""
    return extrair(titulo, texto).nome or _entidade_manchete(titulo)


def _entidade_manchete(titulo: str) -> str | None:
    """Heurística antiga: maior sequência de palavras capitalizadas da manchete."""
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


def url_google(q: str, dias: int) -> str:
    return GOOGLE_NEWS.format(q=quote_plus(f"{q} when:{max(1, dias)}d"))


def url_bing(q: str) -> str:
    return BING_NEWS.format(q=quote_plus(q))


def link_real(link: str | None) -> str | None:
    """O Bing News entrega links de redirecionamento (apiclick.aspx?url=...): devolve o endereço da matéria."""
    if link and "bing.com" in link:
        u = parse_qs(urlparse(link).query).get("url")
        if u:
            return u[0]
    return link


def conteudo_entry(entry) -> str:
    """Resumo + conteúdo completo do item do feed (content:encoded), sem HTML."""
    partes = [limpar_html(entry.get("summary", ""))]
    for c in entry.get("content", []) or []:
        v = limpar_html(c.get("value", ""))
        if v and v not in partes:
            partes.append(v)
    return " ".join(p for p in partes if p)


def texto_da_pagina(html: str, limite: int = 6000) -> str:
    """Extrai o corpo de uma matéria: <article> ou parágrafos <p>, mais a descrição og:description."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        tag.decompose()
    meta = soup.find("meta", attrs={"property": "og:description"}) or soup.find("meta", attrs={"name": "description"})
    desc = (meta.get("content") or "").strip() if meta else ""
    raiz = soup.find("article") or soup.find("main") or soup
    paragrafos = [p.get_text(" ", strip=True) for p in raiz.find_all("p")]
    corpo = " ".join(p for p in paragrafos if len(p) > 40)
    return re.sub(r"\s+", " ", f"{desc} {corpo}").strip()[:limite]


def dados_da_extracao(x: Extracao, titulo: str) -> dict:
    """Converte a extração em campos da oportunidade (pessoa vira o nome; a empresa vai em organização)."""
    if x.pessoa:
        return {"nome": x.pessoa, "tipo": "pessoa", "organizacao": x.organizacao, "cargo": x.cargo}
    if x.organizacao:
        return {"nome": x.organizacao, "tipo": "empresa", "organizacao": x.organizacao}
    return {"nome": re.sub(r"\s+-\s+[^-]+$", "", titulo)[:120], "tipo": "empresa", "organizacao": None}


class ColetorNoticias(Coletor):
    nome = "noticias"
    titulo = "Notícias (Google News, Bing News e portais locais)"
    descricao = ("Busca notícias recentes de abertura, expansão, investimentos e mudanças de cargo na região e "
                 "identifica empresa, pessoa e cargo pelo texto completo.")
    frequencia = "varias_vezes_ao_dia"

    def __init__(self, feeds_xml: dict[str, str] | None = None, paginas: dict[str, str] | None = None):
        # feeds_xml/paginas permitem injetar conteúdo (testes ou uso offline): {url: xml/html}
        self._injetado = feeds_xml
        self._paginas = paginas

    def urls(self) -> list[tuple[str, str | None, bool]]:
        """(url, nome_fonte, exige_mencao_regional)"""
        cfg = get_settings()
        motores = {m.lower() for m in cfg._lista(cfg.noticias_motores)}
        out = []
        for q in cfg._lista(cfg.noticias_buscas, "|"):
            if "google" in motores:
                out.append((url_google(q, cfg.noticias_dias), "Google News", True))
            if "bing" in motores:
                out.append((url_bing(q), "Bing News", True))
        out += [(u, None, True) for u in cfg._lista(cfg.noticias_feeds)]
        return out

    def _baixar(self, url: str) -> str | None:
        if self._injetado is not None:
            return self._injetado.get(url)
        with http_client() as c:
            r = c.get(url)
            r.raise_for_status()
            return r.text

    def _ler_pagina(self, url: str | None, client) -> str:
        """Corpo da matéria, só se permitido pelo robots.txt. Links do Google News (redirecionamento) são pulados."""
        if not url:
            return ""
        if self._paginas is not None:
            html = self._paginas.get(url)
            return texto_da_pagina(html) if html else ""
        if "news.google.com" in url:
            return ""
        try:
            if not permitido_por_robots(url, client):
                return ""
            r = client.get(url, timeout=15.0)
            if r.status_code >= 400 or "html" not in r.headers.get("content-type", "html"):
                return ""
            return texto_da_pagina(r.text)
        except Exception:
            return ""

    def coletar(self, db: Session) -> list[Achado]:
        cfg = get_settings()
        limite = datetime.now() - timedelta(days=cfg.noticias_dias)
        candidatos: dict[str, tuple] = {}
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
                conteudo = conteudo_entry(e)
                link = link_real(e.get("link"))
                pub = _data(e)
                if pub and pub < limite:
                    continue
                texto = f"{titulo}. {conteudo}"
                if exige_regional and not _regional(texto):
                    continue
                sinais, _ = detectar_sinais(texto)
                if not sinais or all(s.codigo == "tema_financeiro" for s in sinais):
                    continue  # sem sinal profissional concreto
                portal = fonte_feed
                if nome_fonte in ("Google News", "Bing News") and " - " in titulo:
                    portal = titulo.rsplit(" - ", 1)[1]
                chave = chave_hash(_norm(re.sub(r"\s+-\s+[^-]+$", "", titulo)))  # mesma manchete em portais diferentes
                atual = candidatos.get(chave)
                # mantém a versão com mais texto (ex.: feed do portal costuma trazer o conteúdo completo)
                if atual is None or len(conteudo) > len(atual[1]):
                    candidatos[chave] = (titulo, conteudo, link, pub, portal)

        # mais recentes primeiro: as novidades do dia entram (e são lidas) antes
        ordenados = sorted(candidatos.items(), key=lambda kv: kv[1][3] or datetime.min, reverse=True)
        achados: list[Achado] = []
        lidas = 0
        with http_client(timeout=15.0) as client:
            for chave, (titulo, conteudo, link, pub, portal) in ordenados:
                x = extrair(titulo, conteudo)
                corpo_pagina = ""
                if cfg.noticias_ler_pagina and x.confianca != "alta" and lidas < cfg.noticias_max_paginas:
                    corpo_pagina = self._ler_pagina(link, client)
                    lidas += 1
                    if corpo_pagina:
                        x2 = extrair(titulo, f"{conteudo} {corpo_pagina}")
                        if x2.nome and (not x.nome or x2.confianca != "baixa"):
                            x = x2
                texto = f"{titulo}. {conteudo}".strip()
                campos = dados_da_extracao(x, titulo)
                notas = None
                if x.confianca == "baixa" or not x.nome:
                    notas = "Nome extraído automaticamente com baixa confiança: confirme na matéria quem é a pessoa/empresa."
                dados = {
                    **campos,
                    "cidade": cfg.cidade_base if _norm(cfg.cidade_base) in _norm(texto + " " + corpo_pagina) else None,
                    "fonte_tipo": "noticia",
                    "fonte_nome": portal,
                    "contexto": texto if not corpo_pagina else f"{texto}\n\nTrecho da matéria: {corpo_pagina[:1200]}",
                    "etapa": "identificada" if x.nome and x.confianca != "baixa" else "em_pesquisa",
                    "notas": notas,
                }
                if x.cnpjs:
                    dados["cnpj"] = x.cnpjs[0]
                achados.append(Achado(chave=chave, tipo="oportunidade", titulo=titulo, url=link, publicado_em=pub, dados=dados))
        return achados
