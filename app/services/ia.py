"""Camada de IA opcional (Claude API) para refinar a análise das regras.

Só roda se IC_ANTHROPIC_API_KEY estiver configurada. Qualquer falha devolve a análise das
regras intacta: o sistema nunca depende da IA para funcionar.
"""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from app.config import get_settings
from app.domain import SERVICOS_LABEL, Nivel, Servico
from app.services.analise import Analise

log = logging.getLogger(__name__)

SYSTEM = f"""Você apoia um assessor de investimentos (F5 Capital | XP, Juiz de Fora/MG) a analisar oportunidades de
relacionamento a partir de informações públicas. Escreva em português do Brasil.

Regras obrigatórias:
- Nunca presuma renda, patrimônio, perfil de investidor ou interesse em produtos financeiros a partir de profissão,
  aparência, publicações, bens ou estilo de vida.
- Use apenas sinais profissionais/empresariais públicos. Ignore vida pessoal, família, saúde, religião, política.
- "fatos" são somente afirmações presentes no texto da fonte. Tudo o mais é "hipótese a validar em conversa".
- Serviços são hipóteses de oportunidade, nunca conclusões. Escolha no máximo 4 entre: {", ".join(s.value for s in Servico)}.
  Significados: {"; ".join(f"{k.value} = {v}" for k, v in SERVICOS_LABEL.items())}.
- A abordagem é uma primeira mensagem curta, natural e específica ao fato, sem oferecer produto, sem prometer
  rentabilidade e sem pedir reunião de cara. Inclua no final uma linha "Como usar:" com a orientação de canal.
- Não invente fatos, pessoas, eventos ou números.
"""


class AnaliseIA(BaseModel):
    fatos: list[str] = Field(description="Afirmações literais ou quase literais presentes na fonte")
    hipoteses: list[str] = Field(description="Hipóteses a validar em conversa, sem presumir renda ou patrimônio")
    servicos: list[str] = Field(description="Códigos de serviço pertinentes (hipótese), máximo 4")
    justificativa: str
    abordagem: str
    proxima_acao: str
    confianca: str = Field(description="alta, media ou baixa: solidez da base factual")


def disponivel() -> bool:
    return bool(get_settings().anthropic_api_key)


def refinar(op, base: Analise) -> Analise:
    if not disponivel():
        return base
    try:
        import anthropic
    except ImportError:  # pragma: no cover
        return base

    cfg = get_settings()
    client = anthropic.Anthropic(api_key=cfg.anthropic_api_key, timeout=60.0)
    prompt = (
        f"Oportunidade: {op.nome} ({op.tipo})\n"
        f"Organização: {op.organizacao or '-'} | Cargo: {op.cargo or '-'} | Setor: {op.setor or '-'} | Cidade: {op.cidade or '-'}\n"
        f"Fonte: {op.fonte_tipo} {op.fonte_nome or ''} {op.fonte_url or ''} (identificada em {op.identificada_em})\n\n"
        f"Texto da fonte:\n{op.contexto or '(sem texto)'}\n\n"
        f"Pré-análise das regras (pode corrigir):\n"
        f"- sinais: {', '.join(s.nome for s in base.sinais) or 'nenhum'}\n"
        f"- serviços: {', '.join(base.servicos) or 'nenhum'}\n"
        f"- próxima ação: {base.proxima_acao}\n"
    )
    try:
        resp = client.messages.parse(
            model=cfg.anthropic_model,
            max_tokens=4000,
            system=SYSTEM,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": prompt}],
            output_format=AnaliseIA,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            return base
        r: AnaliseIA = resp.parsed_output
    except anthropic.APIStatusError as e:
        log.warning("IA indisponível (%s): usando só regras", e.status_code)
        return base
    except anthropic.APIConnectionError:
        log.warning("Sem conexão com a IA: usando só regras")
        return base
    except Exception:  # resposta fora do esquema etc.
        log.exception("Falha ao interpretar resposta da IA: usando só regras")
        return base

    validos = {s.value for s in Servico}
    base.fatos = r.fatos or base.fatos
    base.hipoteses = r.hipoteses or base.hipoteses
    base.servicos = [s for s in r.servicos if s in validos][:4] or base.servicos
    base.justificativa = r.justificativa or base.justificativa
    base.abordagem = r.abordagem or base.abordagem
    base.proxima_acao = r.proxima_acao or base.proxima_acao
    if r.confianca in {n.value for n in Nivel}:
        # A IA só pode reduzir a confiança das regras, nunca inflar.
        ordem = [Nivel.BAIXA, Nivel.MEDIA, Nivel.ALTA]
        base.confianca = min(base.confianca, r.confianca, key=lambda n: ordem.index(Nivel(n)))
    base.origem = "regras+ia"
    return base
