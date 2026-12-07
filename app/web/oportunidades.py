"""Telas de oportunidades (CRM)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.domain import Etapa
from app.models import Oportunidade
from urllib.parse import quote

from app.services import analise, aprovacoes, brasilapi
from app.services import oportunidades as svc
from app.web.common import limpar, lista_tags, parse_date, redirect, render

router = APIRouter(prefix="/oportunidades")


def _get(db: Session, op_id: int) -> Oportunidade:
    op = db.get(Oportunidade, op_id)
    if not op:
        raise HTTPException(404, "Oportunidade não encontrada")
    return op


def _enriquecer(db: Session, op: Oportunidade, *, forcar: bool = False) -> str:
    """Consulta a BrasilAPI e devolve a mensagem para a tela (sucesso ou motivo da falha)."""
    try:
        e = brasilapi.enriquecer(db, op, forcar=forcar)
    except brasilapi.ErroBrasilAPI as erro:
        return f"Não foi possível consultar o CNPJ: {erro}"
    return f"Dados cadastrais do CNPJ {brasilapi.formatar(e.cnpj)} incluídos em Fatos confirmados."


def _dados_form(form) -> dict:
    return {
        "nome": (form.get("nome") or "").strip(),
        "tipo": form.get("tipo") or "pessoa",
        "organizacao": limpar(form.get("organizacao")),
        "cargo": limpar(form.get("cargo")),
        "setor": limpar(form.get("setor")),
        "cidade": limpar(form.get("cidade")),
        "cnpj": brasilapi.limpar_cnpj(form.get("cnpj")) or None,
        "fonte_tipo": form.get("fonte_tipo") or "manual",
        "fonte_nome": limpar(form.get("fonte_nome")),
        "fonte_url": limpar(form.get("fonte_url")),
        "identificada_em": parse_date(form.get("identificada_em")),
        "contexto": limpar(form.get("contexto")),
        "fatos": limpar(form.get("fatos")),
        "hipoteses": limpar(form.get("hipoteses")),
        "justificativa": limpar(form.get("justificativa")),
        "servicos": form.getlist("servicos"),
        "prioridade": form.get("prioridade") or "media",
        "confianca": form.get("confianca") or "media",
        "abordagem": limpar(form.get("abordagem")),
        "etapa": form.get("etapa") or Etapa.IDENTIFICADA,
        "proxima_acao": limpar(form.get("proxima_acao")),
        "proxima_acao_data": parse_date(form.get("proxima_acao_data")),
        "canais": limpar(form.get("canais")),
        "tags": lista_tags(form.get("tags")),
        "notas": limpar(form.get("notas")),
    }


@router.get("")
def lista(request: Request, q: str = "", etapa: str = "", prioridade: str = "", servico: str = "",
          fonte: str = "", db: Session = Depends(get_session)):
    itens = svc.listar(db, texto=q or None, etapa=etapa or None, prioridade=prioridade or None,
                       servico=servico or None, fonte=fonte or None, somente_ativas=not etapa)
    return render(request, "oportunidades/lista.html", itens=itens,
                  filtros={"q": q, "etapa": etapa, "prioridade": prioridade, "servico": servico, "fonte": fonte},
                  contagem=svc.contagem_por_etapa(db))


@router.get("/exportar.csv")
def exportar(db: Session = Depends(get_session)):
    import csv
    import io

    from fastapi.responses import Response

    from app.domain import ETAPAS_LABEL, FONTES_LABEL, NIVEL_LABEL, SERVICOS_LABEL, label
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["id", "nome", "organizacao", "cargo", "cidade", "fonte", "fonte_url", "identificada_em", "servicos",
                "prioridade", "pontuacao", "confianca", "etapa", "proxima_acao", "proxima_acao_data"])
    for o in svc.listar(db):
        w.writerow([o.id, o.nome, o.organizacao or "", o.cargo or "", o.cidade or "", label(FONTES_LABEL, o.fonte_tipo),
                    o.fonte_url or "", o.identificada_em or "", ", ".join(label(SERVICOS_LABEL, x) for x in o.servicos or []),
                    label(NIVEL_LABEL, o.prioridade), o.pontuacao, label(NIVEL_LABEL, o.confianca),
                    label(ETAPAS_LABEL, o.etapa), o.proxima_acao or "", o.proxima_acao_data or ""])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="oportunidades.csv"'})


@router.get("/nova")
def nova(request: Request, fonte_tipo: str = "", fonte_nome: str = "", fonte_url: str = ""):
    pre = {"fonte_tipo": fonte_tipo, "fonte_nome": fonte_nome, "fonte_url": fonte_url}
    return render(request, "oportunidades/form.html", op=None, pre=pre)


@router.post("/nova")
async def criar(request: Request, db: Session = Depends(get_session)):
    form = await request.form()
    dados = _dados_form(form)
    if not dados["nome"]:
        return render(request, "oportunidades/form.html", op=None, erro="Informe o nome.")
    if not dados["identificada_em"]:
        dados.pop("identificada_em")
    dados["analise_origem"] = "manual"
    if not dados["cnpj"]:
        achados = brasilapi.cnpjs_validos(f"{dados.get('contexto') or ''} {dados.get('fatos') or ''}")
        dados["cnpj"] = achados[0] if achados else None
    op = svc.criar(db, **dados)
    aviso = _enriquecer(db, op) if op.cnpj else ""
    if form.get("analisar"):
        analise.analisar_e_aplicar(db, op, sobrescrever=False)
        analise.criar_tarefa_proxima_acao(db, op)
    aprovacoes.propor_abordagem(db, op)
    db.commit()
    return redirect(f"/oportunidades/{op.id}" + (f"?aviso={quote(aviso)}" if aviso else ""))


@router.get("/{op_id}")
def detalhe(request: Request, op_id: int, aviso: str = "", db: Session = Depends(get_session)):
    return render(request, "oportunidades/detalhe.html", op=_get(db, op_id), aviso=aviso[:300])


@router.post("/{op_id}/enriquecer")
def enriquecer(op_id: int, db: Session = Depends(get_session)):
    op = _get(db, op_id)
    if not op.cnpj:
        aviso = "Informe o CNPJ em Editar antes de consultar."
    else:
        aviso = _enriquecer(db, op, forcar=True)
        db.commit()
    return redirect(f"/oportunidades/{op.id}?aviso={quote(aviso)}")


@router.get("/{op_id}/editar")
def editar(request: Request, op_id: int, db: Session = Depends(get_session)):
    return render(request, "oportunidades/form.html", op=_get(db, op_id))


@router.post("/{op_id}/editar")
async def salvar(request: Request, op_id: int, db: Session = Depends(get_session)):
    op = _get(db, op_id)
    dados = _dados_form(await request.form())
    if not dados["nome"]:
        return render(request, "oportunidades/form.html", op=op, erro="Informe o nome.")
    if not dados["identificada_em"]:
        dados.pop("identificada_em")
    svc.atualizar(db, op, **dados)
    db.commit()
    return redirect(f"/oportunidades/{op.id}")


@router.post("/{op_id}/etapa")
async def mudar_etapa(request: Request, op_id: int, db: Session = Depends(get_session)):
    op = _get(db, op_id)
    form = await request.form()
    etapa = form.get("etapa")
    if etapa in {e.value for e in Etapa}:
        op.etapa = etapa
        db.commit()
    return redirect(form.get("voltar") or f"/oportunidades/{op.id}")


@router.post("/{op_id}/interacao")
async def interacao(request: Request, op_id: int, db: Session = Depends(get_session)):
    op = _get(db, op_id)
    form = await request.form()
    resumo = limpar(form.get("resumo"))
    if resumo:
        svc.registrar_interacao(db, op, resumo=resumo, canal=limpar(form.get("canal")),
                                resultado=limpar(form.get("resultado")), data=parse_date(form.get("data")))
        prox = limpar(form.get("proxima_acao"))
        if prox:
            op.proxima_acao = prox
            op.proxima_acao_data = parse_date(form.get("proxima_acao_data"))
        db.commit()
    return redirect(f"/oportunidades/{op.id}")


@router.post("/{op_id}/propor")
def propor(op_id: int, db: Session = Depends(get_session)):
    aprovacoes.propor_abordagem(db, _get(db, op_id))
    db.commit()
    return redirect("/aprovacoes")


@router.post("/{op_id}/integrar")
def integrar(op_id: int, db: Session = Depends(get_session)):
    aprovacoes.propor_integracao(db, _get(db, op_id))
    db.commit()
    return redirect("/aprovacoes")


@router.post("/{op_id}/analisar")
def reanalisar(op_id: int, db: Session = Depends(get_session)):
    op = _get(db, op_id)
    analise.analisar_e_aplicar(db, op, sobrescrever=True)
    analise.criar_tarefa_proxima_acao(db, op)
    aprovacoes.propor_abordagem(db, op)
    db.commit()
    return redirect(f"/oportunidades/{op.id}")


@router.post("/{op_id}/excluir")
def excluir(op_id: int, db: Session = Depends(get_session)):
    db.delete(_get(db, op_id))
    db.commit()
    return redirect("/oportunidades")
