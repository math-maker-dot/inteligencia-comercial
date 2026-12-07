"""Integração com outros sistemas (ex.: ai-sdr-voice) por API REST e webhook.

Formato de lead estável e versionado ("schema": "inteligencia-comercial/lead@1"), pensado para
ser consumido pelo CRM do ai-sdr-voice (nome, empresa, score, origem, contexto, serviços).
O envio por webhook só acontece depois da sua aprovação na fila (pode disparar ações externas,
como ligações do SDR de voz).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging

from app.coletores.base import http_client
from app.config import get_settings
from app.domain import ETAPAS_LABEL, NIVEL_LABEL, SERVICOS_LABEL, label
from app.models import Evento, Oportunidade, Tarefa

log = logging.getLogger(__name__)
SCHEMA = "inteligencia-comercial/lead@1"


def lead(o: Oportunidade) -> dict:
    return {
        "schema": SCHEMA,
        "id": o.id,
        "nome": o.nome,
        "tipo": o.tipo,
        "empresa": o.organizacao,
        "cargo": o.cargo,
        "setor": o.setor,
        "cidade": o.cidade,
        "cnpj": o.cnpj,
        "score": o.pontuacao,
        "prioridade": o.prioridade,
        "prioridade_label": label(NIVEL_LABEL, o.prioridade),
        "confianca": o.confianca,
        "etapa": o.etapa,
        "etapa_label": label(ETAPAS_LABEL, o.etapa),
        "origem": {"tipo": o.fonte_tipo, "nome": o.fonte_nome, "url": o.fonte_url,
                   "identificada_em": o.identificada_em.isoformat() if o.identificada_em else None},
        "contexto": o.contexto,
        "fatos": o.fatos,
        "hipoteses": o.hipoteses,
        "justificativa": o.justificativa,
        "servicos": [{"codigo": s, "nome": label(SERVICOS_LABEL, s)} for s in (o.servicos or [])],
        "abordagem_sugerida": o.abordagem,
        "proxima_acao": o.proxima_acao,
        "proxima_acao_data": o.proxima_acao_data.isoformat() if o.proxima_acao_data else None,
        "canais_profissionais": o.canais,
        "tags": o.tags or [],
        "atualizado_em": o.updated_at.isoformat() if o.updated_at else None,
    }


def evento(e: Evento) -> dict:
    return {"id": e.id, "titulo": e.titulo, "inicio": e.inicio.isoformat() if e.inicio else None, "cidade": e.cidade,
            "local": e.local, "url": e.url, "relevancia": e.relevancia, "publico": e.publico, "status": e.status,
            "objetivo": e.objetivo}


def tarefa(t: Tarefa) -> dict:
    return {"id": t.id, "titulo": t.titulo, "tipo": t.tipo, "prioridade": t.prioridade, "status": t.status,
            "vencimento": t.vencimento.isoformat() if t.vencimento else None, "oportunidade_id": t.oportunidade_id,
            "evento_id": t.evento_id}


def assinatura(corpo: bytes) -> str:
    segredo = (get_settings().api_token or "").encode()
    return hmac.new(segredo, corpo, hashlib.sha256).hexdigest()


def enviar_webhook(o: Oportunidade) -> None:
    """Envia o lead ao webhook configurado. Chamado só após aprovação."""
    url = get_settings().webhook_url
    if not url:
        raise RuntimeError("IC_WEBHOOK_URL não configurado.")
    corpo = json.dumps({"evento": "lead.aprovado", "lead": lead(o)}, ensure_ascii=False).encode()
    with http_client(timeout=20.0) as c:
        r = c.post(url, content=corpo, headers={"Content-Type": "application/json",
                                                 "X-Assinatura-SHA256": assinatura(corpo)})
        r.raise_for_status()
