"""Infraestrutura comum dos coletores de fontes públicas.

Cada coletor é um módulo independente que lê uma fonte permitida e devolve `Achado`s.
O executor cuida do resto: deduplicação, registro de auditoria, criação da oportunidade
(ou evento), análise pelo motor de regras/IA e inclusão da próxima ação na agenda.
"""
from __future__ import annotations

import hashlib
import logging
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain import Etapa
from app.models import ExecucaoColetor, ItemColetado

log = logging.getLogger(__name__)


@dataclass
class Achado:
    """Um item relevante encontrado numa fonte."""

    chave: str  # identificador estável para não duplicar
    tipo: str  # "oportunidade" | "evento"
    titulo: str
    url: str | None = None
    publicado_em: datetime | None = None
    dados: dict = field(default_factory=dict)  # campos para criar a oportunidade/evento


@dataclass
class Resultado:
    lidos: int = 0
    novos: int = 0
    criados: list = field(default_factory=list)
    mensagens: list[str] = field(default_factory=list)


class Coletor:
    nome: str = "base"
    titulo: str = "Coletor"
    descricao: str = ""
    frequencia: str = "diaria"  # varias_vezes_ao_dia | diaria | semanal | mensal

    def coletar(self, db: Session) -> list[Achado]:  # pragma: no cover - interface
        raise NotImplementedError


def chave_hash(*partes: str) -> str:
    return hashlib.sha1("|".join(p or "" for p in partes).encode()).hexdigest()


def http_client(**kw) -> httpx.Client:
    cfg = get_settings()
    return httpx.Client(
        headers={"User-Agent": cfg.user_agent, "Accept-Language": "pt-BR,pt;q=0.9"},
        timeout=kw.pop("timeout", 30.0), follow_redirects=True, **kw,
    )


_robots_cache: dict[str, urllib.robotparser.RobotFileParser | None] = {}


def permitido_por_robots(url: str, client: httpx.Client | None = None) -> bool:
    """Respeita o robots.txt do site antes de ler páginas HTML (não se aplica a APIs e feeds oficiais)."""
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots_cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            c = client or http_client(timeout=10.0)
            r = c.get(base + "/robots.txt")
            if r.status_code >= 400:
                rp = None  # sem robots.txt: permitido
            else:
                rp.parse(r.text.splitlines())
        except httpx.HTTPError:
            rp = None
        _robots_cache[base] = rp
    rp = _robots_cache[base]
    return True if rp is None else rp.can_fetch(get_settings().user_agent, url)


def ja_visto(db: Session, chave: str) -> bool:
    return db.scalar(select(ItemColetado.id).where(ItemColetado.chave == chave)) is not None


def executar(db: Session, coletor: Coletor) -> Resultado:
    """Roda um coletor, registra a execução e transforma os achados novos em registros."""
    from app.services import analise
    from app.services import oportunidades as ops

    ex = ExecucaoColetor(coletor=coletor.nome)
    db.add(ex)
    db.commit()
    res = Resultado()
    cfg = get_settings()
    enriquecidas = 0
    try:
        achados = coletor.coletar(db)
        res.lidos = len(achados)
        for a in achados:
            if ja_visto(db, a.chave):
                continue
            resultado = "ignorado"
            if a.tipo == "oportunidade":
                dados = dict(a.dados)
                dados.setdefault("etapa", Etapa.IDENTIFICADA)
                dados.setdefault("fonte_url", a.url)
                dados.setdefault("identificada_em", (a.publicado_em.date() if a.publicado_em else date.today()))
                dados["chave"] = dados.pop("_chave_op", None) or f"{coletor.nome}:{a.chave}"
                existente = ops.buscar_por_chave(db, dados["chave"])
                if existente is not None:
                    # mesma pessoa/empresa com novo sinal: registra no histórico em vez de duplicar
                    existente.notas = ((existente.notas or "") + f"\n[{date.today():%d/%m/%Y}] Novo sinal: {a.titulo} {a.url or ''}").strip()
                    resultado = "atualizada"
                else:
                    op = ops.criar(db, **dados)
                    if op.cnpj and cfg.brasilapi_auto and enriquecidas < cfg.brasilapi_max_por_execucao:
                        enriquecidas += 1
                        _enriquecer_cnpj(db, op, res)
                    analise.analisar_e_aplicar(db, op, sobrescrever=False)
                    analise.criar_tarefa_proxima_acao(db, op)
                    if op.prioridade != "baixa":
                        from app.services import aprovacoes
                        aprovacoes.propor_abordagem(db, op)
                    res.criados.append(op)
                    resultado = "oportunidade"
            elif a.tipo == "evento":
                from app.services import eventos
                ev = eventos.registrar(db, chave=f"{coletor.nome}:{a.chave}", **a.dados)
                if ev is not None:
                    res.criados.append(ev)
                    resultado = "evento"
            db.add(ItemColetado(coletor=coletor.nome, chave=a.chave, titulo=(a.titulo or "")[:500], url=a.url,
                                publicado_em=a.publicado_em, dados=_serializavel(a.dados), resultado=resultado))
            if resultado != "ignorado":
                res.novos += 1
            db.commit()
        ex.status = "ok"
        ex.mensagem = "; ".join(res.mensagens) or None
    except Exception as e:  # registra a falha sem derrubar o agendador
        db.rollback()
        log.exception("Coletor %s falhou", coletor.nome)
        ex.status = "erro"
        ex.mensagem = f"{type(e).__name__}: {e}"[:2000]
    ex.fim = datetime.now()
    ex.itens_lidos = res.lidos
    ex.itens_novos = res.novos
    db.commit()
    return res


def _enriquecer_cnpj(db: Session, op, res: Resultado) -> None:
    """Completa a oportunidade com os dados cadastrais da BrasilAPI. Falhas não interrompem a coleta."""
    from app.services import brasilapi

    try:
        brasilapi.enriquecer(db, op)
    except brasilapi.LimiteExcedido as e:
        res.mensagens.append(str(e))
    except brasilapi.ErroBrasilAPI as e:
        log.info("BrasilAPI: %s", e)


def _serializavel(d: dict) -> dict:
    out = {}
    for k, v in (d or {}).items():
        out[k] = v.isoformat() if isinstance(v, (date, datetime)) else v
    return out
