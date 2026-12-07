"""Coletor de diários oficiais municipais via API pública do Querido Diário (Open Knowledge Brasil).

API aberta, sem chave; a documentação pede ritmo baixo (referência: 60 req/min). Cada trecho
encontrado com sinal profissional vira uma oportunidade "em pesquisa" (a identificação exata da
empresa/pessoa costuma exigir ler o trecho).
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.coletores.base import Achado, Coletor, chave_hash, http_client
from app.config import get_settings
from app.coletores.extracao import extrair
from app.coletores.noticias import limpar_html
from app.services.analise import detectar_sinais

API = "https://api.queridodiario.ok.org.br/gazettes"


class ColetorDiarioOficial(Coletor):
    nome = "diario_oficial"
    titulo = "Diários oficiais (Querido Diário)"
    descricao = "Procura inaugurações, ampliações, alvarás, habite-se e homologações nos diários oficiais dos municípios monitorados."
    frequencia = "diaria"

    def __init__(self, respostas: list[dict] | None = None):
        self._injetado = respostas  # para testes/uso offline

    def _consultas(self) -> list[dict]:
        if self._injetado is not None:
            return self._injetado
        cfg = get_settings()
        desde = (date.today() - timedelta(days=cfg.diario_dias)).isoformat()
        respostas = []
        with http_client() as c:
            for termo in cfg._lista(cfg.diario_buscas, "|"):
                r = c.get(API, params={
                    "territory_ids": cfg._lista(cfg.diario_territorios), "querystring": termo,
                    "published_since": desde, "excerpt_size": 600, "number_of_excerpts": 5, "size": 20,
                })
                r.raise_for_status()
                respostas.append(r.json())
                time.sleep(1.5)  # respeita o ritmo pedido pela API
        return respostas

    def coletar(self, db: Session) -> list[Achado]:
        achados: list[Achado] = []
        vistos = set()
        for resp in self._consultas():
            for g in resp.get("gazettes", []):
                data_pub = g.get("date")
                try:
                    pub = datetime.fromisoformat(data_pub) if data_pub else None
                except ValueError:
                    pub = None
                municipio = g.get("territory_name") or ""
                for trecho in g.get("excerpts", []) or []:
                    texto = limpar_html(trecho)
                    sinais, _ = detectar_sinais(texto)
                    if not sinais or all(s.codigo in ("tema_financeiro", "reconhecimento") for s in sinais):
                        continue
                    chave = chave_hash(g.get("url") or "", texto[:200])
                    if chave in vistos:
                        continue
                    vistos.add(chave)
                    x = extrair("", texto)
                    entidade = x.organizacao or x.pessoa
                    achados.append(Achado(
                        chave=chave, tipo="oportunidade", titulo=texto[:140], url=g.get("url"), publicado_em=pub,
                        dados={
                            "nome": entidade or f"Diário oficial {municipio} {data_pub}",
                            "tipo": "empresa", "organizacao": entidade, "cidade": municipio or None,
                            "fonte_tipo": "diario_oficial",
                            "fonte_nome": f"Diário Oficial de {municipio} ({data_pub}, ed. {g.get('edition') or '-'})",
                            "contexto": texto, "etapa": "em_pesquisa",
                            "notas": "Trecho de diário oficial: confirme no documento qual empresa/pessoa é citada antes de agir.",
                            **({"cnpj": x.cnpjs[0]} if x.cnpjs else {}),
                        },
                    ))
        return achados
