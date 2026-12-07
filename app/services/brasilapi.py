"""Enriquecimento de oportunidades pelo CNPJ via BrasilAPI (gratuita, sem chave).

Endpoint: https://brasilapi.com.br/api/cnpj/v1/{cnpj}

O que é gravado: razão social, nome fantasia, CNAE principal e secundários, situação cadastral,
natureza jurídica, data de abertura, porte cadastral, endereço comercial e o quadro de sócios e
administradores (nome e qualificação), que a Receita publica por lei.

O que NÃO é gravado nem usado: telefone, e-mail, capital social e faixa etária dos sócios.
O porte (ME/EPP/demais) é uma classificação cadastral da Receita e NÃO indica renda nem patrimônio;
por isso não entra na pontuação da oportunidade.

Limites: a BrasilAPI não publica um limite fixo, mas bloqueia excesso de chamadas (HTTP 429).
Aqui há um intervalo mínimo entre chamadas, novas tentativas com espera crescente em 429/5xx,
cache de 30 dias por CNPJ e um teto de consultas por execução automática.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Oportunidade

log = logging.getLogger(__name__)
URL = "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
CACHE_DIAS = 30
NAO_GUARDAR = {"ddd_telefone_1", "ddd_telefone_2", "ddd_fax", "email", "capital_social"}

_lock = threading.Lock()
_ultima_chamada = 0.0


class ErroBrasilAPI(Exception):
    pass


class CNPJInvalido(ErroBrasilAPI):
    pass


class CNPJNaoEncontrado(ErroBrasilAPI):
    pass


class LimiteExcedido(ErroBrasilAPI):
    pass


def limpar_cnpj(v: str | None) -> str:
    return re.sub(r"\D", "", v or "")


def cnpj_valido(c: str) -> bool:
    c = limpar_cnpj(c)
    if len(c) != 14 or c == c[0] * 14:
        return False

    def dv(base: str) -> str:
        pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2][-len(base):]
        r = sum(int(a) * b for a, b in zip(base, pesos)) % 11
        return "0" if r < 2 else str(11 - r)

    return c[12] == dv(c[:12]) and c[13] == dv(c[:13])


def cnpjs_validos(texto: str) -> list[str]:
    """CNPJs (com dígitos verificadores válidos) citados num texto."""
    from app.coletores.extracao import cnpjs_no_texto

    return [c for c in cnpjs_no_texto(texto) if cnpj_valido(c)]


def formatar(c: str) -> str:
    c = limpar_cnpj(c)
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if len(c) == 14 else c


def _esperar_vez():
    global _ultima_chamada
    intervalo = get_settings().brasilapi_intervalo
    with _lock:
        falta = _ultima_chamada + intervalo - time.monotonic()
        if falta > 0:
            time.sleep(falta)
        _ultima_chamada = time.monotonic()


def consultar(cnpj: str, *, client: httpx.Client | None = None, tentativas: int = 3) -> dict:
    """Consulta a BrasilAPI. Levanta CNPJInvalido, CNPJNaoEncontrado, LimiteExcedido ou ErroBrasilAPI."""
    c = limpar_cnpj(cnpj)
    if not cnpj_valido(c):
        raise CNPJInvalido(f"CNPJ inválido: {cnpj}")
    from app.coletores.base import http_client

    proprio = client is None
    client = client or http_client(timeout=20.0)
    try:
        espera = 2.0
        for tentativa in range(1, tentativas + 1):
            _esperar_vez()
            try:
                r = client.get(get_settings().brasilapi_url.rstrip("/") + f"/{c}", headers={"Accept": "application/json"})
            except httpx.HTTPError as e:
                if tentativa == tentativas:
                    raise ErroBrasilAPI(f"Falha de conexão com a BrasilAPI: {e}") from e
                time.sleep(espera)
                espera *= 2
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                raise CNPJNaoEncontrado(f"CNPJ {formatar(c)} não encontrado na base da Receita")
            if r.status_code == 400:
                raise CNPJInvalido(f"CNPJ recusado pela BrasilAPI: {formatar(c)}")
            if r.status_code == 429 or r.status_code >= 500:
                if tentativa == tentativas:
                    if r.status_code == 429:
                        raise LimiteExcedido("Limite de consultas da BrasilAPI atingido. Tente de novo em alguns minutos.")
                    raise ErroBrasilAPI(f"BrasilAPI indisponível (HTTP {r.status_code})")
                try:
                    espera = max(espera, float(r.headers.get("Retry-After", espera)))
                except ValueError:
                    pass
                time.sleep(min(espera, 60))
                espera *= 2
                continue
            raise ErroBrasilAPI(f"Resposta inesperada da BrasilAPI (HTTP {r.status_code})")
        raise ErroBrasilAPI("Sem resposta da BrasilAPI")
    finally:
        if proprio:
            client.close()


@dataclass
class Empresa:
    cnpj: str
    razao_social: str | None
    nome_fantasia: str | None
    cnae: str | None
    cnae_descricao: str | None
    cnaes_secundarios: list[str]
    situacao: str | None
    natureza: str | None
    abertura: date | None
    porte: str | None
    endereco: str | None
    municipio: str | None
    uf: str | None
    socios: list[dict]
    mei: bool | None


def _texto(v) -> str | None:
    v = (str(v).strip() if v is not None else "")
    return v or None


def _data(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def interpretar(d: dict) -> Empresa:
    """Converte a resposta da BrasilAPI, ignorando campos que não guardamos."""
    end = ", ".join(filter(None, [
        " ".join(filter(None, [_texto(d.get("descricao_tipo_de_logradouro")), _texto(d.get("logradouro"))])),
        _texto(d.get("numero")), _texto(d.get("complemento")), _texto(d.get("bairro")),
    ]))
    if _texto(d.get("cep")):
        end = f"{end} — CEP {d['cep']}" if end else f"CEP {d['cep']}"
    sec = []
    for s in d.get("cnaes_secundarios") or []:
        if isinstance(s, dict) and s.get("codigo") and s.get("descricao"):
            sec.append(f"{s['codigo']} {s['descricao']}")
    socios = []
    for s in d.get("qsa") or []:
        if not isinstance(s, dict) or not _texto(s.get("nome_socio")):
            continue
        socios.append({"nome": s["nome_socio"].strip().title(),
                       "qualificacao": _texto(s.get("qualificacao_socio")),
                       "desde": _texto(s.get("data_entrada_sociedade"))})
    municipio = _texto(d.get("municipio"))
    return Empresa(
        cnpj=limpar_cnpj(d.get("cnpj")),
        razao_social=_texto(d.get("razao_social")),
        nome_fantasia=_texto(d.get("nome_fantasia")),
        cnae=_texto(d.get("cnae_fiscal")),
        cnae_descricao=_texto(d.get("cnae_fiscal_descricao")),
        cnaes_secundarios=sec[:10],
        situacao=_texto(d.get("descricao_situacao_cadastral")),
        natureza=_texto(d.get("natureza_juridica")),
        abertura=_data(d.get("data_inicio_atividade")),
        porte=_texto(d.get("porte")) or _texto(d.get("descricao_porte")),
        endereco=end or None,
        municipio=municipio.title() if municipio else None,
        uf=_texto(d.get("uf")),
        socios=socios,
        mei=d.get("opcao_pelo_mei") if isinstance(d.get("opcao_pelo_mei"), bool) else None,
    )


def _resumo_cache(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in NAO_GUARDAR}


def enriquecer(db: Session, op: Oportunidade, cnpj: str | None = None, *, forcar: bool = False,
               dados: dict | None = None) -> Empresa:
    """Preenche a oportunidade com os dados cadastrais do CNPJ (sem sobrescrever o que você já editou)."""
    c = limpar_cnpj(cnpj or op.cnpj)
    if not c:
        raise CNPJInvalido("Informe o CNPJ")
    bruto = op.dados_brutos or {}
    cache = bruto.get("brasilapi") if isinstance(bruto, dict) else None
    if dados is None and cache and not forcar and limpar_cnpj(cache.get("cnpj")) == c:
        try:
            if datetime.fromisoformat(bruto.get("brasilapi_em", "")) > datetime.now() - timedelta(days=CACHE_DIAS):
                dados = cache
        except ValueError:
            pass
    if dados is None:
        dados = consultar(c)
    e = interpretar(dados)

    op.cnpj = c
    if not op.organizacao or op.organizacao == op.nome:
        op.organizacao = e.razao_social or op.organizacao
    if op.tipo == "empresa" and e.nome_fantasia and (not op.nome or op.nome.startswith("Empresa ")):
        op.nome = e.nome_fantasia.title()
    if not op.setor and e.cnae_descricao:
        op.setor = e.cnae_descricao
    if not op.cidade and e.municipio:
        op.cidade = e.municipio

    linhas = [f"Dados cadastrais (Receita Federal via BrasilAPI, consultado em {date.today():%d/%m/%Y}):",
              f"• CNPJ {formatar(c)} — {e.razao_social or '-'}" + (f" (nome fantasia: {e.nome_fantasia})" if e.nome_fantasia else "")]
    if e.situacao:
        linhas.append(f"• Situação cadastral: {e.situacao}")
    if e.abertura:
        linhas.append(f"• Abertura: {e.abertura:%d/%m/%Y}")
    if e.cnae:
        linhas.append(f"• Atividade principal: {e.cnae} {e.cnae_descricao or ''}".rstrip())
    if e.cnaes_secundarios:
        linhas.append("• Atividades secundárias: " + "; ".join(e.cnaes_secundarios[:5]))
    if e.natureza:
        linhas.append(f"• Natureza jurídica: {e.natureza}")
    if e.porte:
        linhas.append(f"• Porte cadastral: {e.porte} (classificação da Receita; não indica faturamento, renda ou patrimônio)")
    if e.endereco:
        linhas.append(f"• Endereço comercial: {e.endereco}" + (f", {e.municipio}/{e.uf}" if e.municipio else ""))
    if e.socios:
        linhas.append("• Quadro de sócios e administradores: " +
                      "; ".join(f"{s['nome']}" + (f" ({s['qualificacao']})" if s["qualificacao"] else "") for s in e.socios[:8]))
    bloco = "\n".join(linhas)
    fatos = op.fatos or ""
    fatos = re.sub(r"Dados cadastrais \(Receita Federal via BrasilAPI.*?(?=\n\n|\Z)", "", fatos, flags=re.S).strip()
    op.fatos = (fatos + "\n\n" + bloco).strip()

    tags = [t for t in (op.tags or []) if t != "cnpj-verificado"] + ["cnpj-verificado"]
    if e.situacao and e.situacao.upper() != "ATIVA":
        tags.append("cnpj-nao-ativo")
    op.tags = list(dict.fromkeys(tags))
    if e.socios and op.tipo == "empresa":
        contatos = "\n".join(f"Sócio/administrador: {s['nome']}" + (f" — {s['qualificacao']}" if s["qualificacao"] else "")
                             for s in e.socios[:5])
        if contatos not in (op.notas or ""):
            op.notas = ((op.notas or "") + "\nPossíveis contatos (QSA público):\n" + contatos).strip()

    novo = dict(bruto) if isinstance(bruto, dict) else {}
    novo["brasilapi"] = _resumo_cache(dados)
    novo["brasilapi_em"] = datetime.now().isoformat()
    op.dados_brutos = novo
    db.flush()
    return e
