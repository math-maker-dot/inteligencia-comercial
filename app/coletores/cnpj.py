"""Coletor de empresas recém-abertas a partir dos Dados Abertos do CNPJ (Receita Federal).

Base pública e oficial, atualizada mensalmente. O coletor:
1. Localiza o mês mais recente publicado (ou usa uma pasta local com os .zip já baixados).
2. Resolve os códigos dos municípios monitorados (arquivo Municipios).
3. Varre os arquivos Estabelecimentos* em streaming, sem guardar o arquivo inteiro, filtrando:
   situação ativa, município monitorado, início de atividade recente e CNAE de interesse.
4. Exclui MEI por padrão (arquivo Simples) e busca a razão social (arquivos Empresas).

Privacidade: telefone, e-mail e capital social NÃO são armazenados. Capital social e porte não
são usados para presumir patrimônio. Só ficam dados cadastrais da empresa.
"""
from __future__ import annotations

import csv
import io
import logging
import os
import shutil
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.coletores.base import Achado, Coletor, http_client
from app.config import get_settings
from app.services.analise import _norm

log = logging.getLogger(__name__)
csv.field_size_limit(10_000_000)

# Layout oficial (LAYOUT_DADOS_ABERTOS_CNPJ): posições das colunas usadas.
EST = {
    "cnpj_basico": 0, "cnpj_ordem": 1, "cnpj_dv": 2, "matriz_filial": 3, "nome_fantasia": 4,
    "situacao": 5, "data_inicio": 10, "cnae": 11, "cnae_sec": 12, "tipo_logradouro": 13, "logradouro": 14,
    "bairro": 17, "cep": 18, "uf": 19, "municipio": 20,
}
EMP = {"cnpj_basico": 0, "razao_social": 1, "natureza": 2}
SIMPLES = {"cnpj_basico": 0, "opcao_mei": 4}
SITUACAO_ATIVA = "02"


def _linhas(caminho_zip: Path) -> Iterator[list[str]]:
    with zipfile.ZipFile(caminho_zip) as z:
        for membro in z.namelist():
            with z.open(membro) as f:
                txt = io.TextIOWrapper(f, encoding="latin-1", newline="")
                yield from csv.reader(txt, delimiter=";", quotechar='"')


def _data(v: str) -> date | None:
    try:
        return datetime.strptime(v, "%Y%m%d").date()
    except (ValueError, TypeError):
        return None


def formatar_cnpj(c: str) -> str:
    c = (c or "").strip()
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:14]}" if len(c) == 14 else c


class FonteArquivos:
    """Abre os arquivos do mês, de uma pasta local ou baixando do servidor da Receita."""

    def __init__(self, pasta_local: str = "", base_url: str = "", token: str = ""):
        self.pasta_local = Path(pasta_local) if pasta_local else None
        self.base_url = base_url.rstrip("/") + "/" if base_url else ""
        self.token = token
        self.mes: str | None = None
        self._tmp = Path(tempfile.mkdtemp(prefix="cnpj_"))

    def _auth(self):
        return (self.token, "") if self.token else None

    def descobrir_mes(self) -> str:
        if self.pasta_local:
            subpastas = sorted([p.name for p in self.pasta_local.iterdir() if p.is_dir() and len(p.name) == 7], reverse=True)
            self.mes = subpastas[0] if subpastas else ""
            return self.mes
        hoje = date.today().replace(day=1)
        with http_client(timeout=30.0) as c:
            for i in range(4):
                m = (hoje - timedelta(days=28 * i)).strftime("%Y-%m")
                r = c.head(f"{self.base_url}{m}/Cnaes.zip", auth=self._auth())
                if r.status_code < 400:
                    self.mes = m
                    return m
        raise RuntimeError("Nenhum mês recente encontrado no servidor da Receita. Verifique IC_CNPJ_BASE_URL/IC_CNPJ_TOKEN "
                           "ou use IC_CNPJ_PASTA_LOCAL com os arquivos baixados manualmente.")

    @contextmanager
    def arquivo(self, nome: str):
        if self.pasta_local:
            for cand in (self.pasta_local / (self.mes or "") / nome, self.pasta_local / nome):
                if cand.exists():
                    yield cand
                    return
            raise FileNotFoundError(nome)
        destino = self._tmp / nome
        with http_client(timeout=None) as c, c.stream("GET", f"{self.base_url}{self.mes}/{nome}", auth=self._auth()) as r:
            r.raise_for_status()
            with open(destino, "wb") as f:
                for bloco in r.iter_bytes(1 << 20):
                    f.write(bloco)
        try:
            yield destino
        finally:
            destino.unlink(missing_ok=True)

    def existe(self, nome: str) -> bool:
        if self.pasta_local:
            return (self.pasta_local / (self.mes or "") / nome).exists() or (self.pasta_local / nome).exists()
        return True

    def limpar(self):
        shutil.rmtree(self._tmp, ignore_errors=True)


class ColetorCNPJ(Coletor):
    nome = "cnpj"
    titulo = "Empresas abertas recentemente (Dados Abertos CNPJ)"
    descricao = "Novas empresas e novas filiais nos municípios monitorados, a partir da base oficial da Receita Federal."
    frequencia = "mensal"

    def __init__(self, fonte: FonteArquivos | None = None, hoje: date | None = None):
        cfg = get_settings()
        self.fonte = fonte or FonteArquivos(cfg.cnpj_pasta_local, cfg.cnpj_base_url, cfg.cnpj_token)
        self.hoje = hoje or date.today()

    def _municipios(self) -> dict[str, str]:
        cfg = get_settings()
        fixos = cfg._lista(cfg.cnpj_codigos_municipio)
        alvos = {_norm(c): c for c in cfg._lista(cfg.cnpj_cidades)}
        cods: dict[str, str] = {}
        with self.fonte.arquivo("Municipios.zip") as z:
            for linha in _linhas(z):
                if len(linha) >= 2 and (linha[0] in fixos or _norm(linha[1]) in alvos):
                    cods[linha[0]] = alvos.get(_norm(linha[1]), linha[1].title())
        return cods

    def _cnaes(self) -> dict[str, str]:
        if not self.fonte.existe("Cnaes.zip"):
            return {}
        with self.fonte.arquivo("Cnaes.zip") as z:
            return {l[0]: l[1] for l in _linhas(z) if len(l) >= 2}

    def coletar(self, db: Session) -> list[Achado]:
        cfg = get_settings()
        try:
            self.fonte.descobrir_mes()
            municipios = self._municipios()
            if not municipios:
                raise RuntimeError(f"Municípios não encontrados na base: {cfg.cnpj_cidades}")
            cnaes = self._cnaes()
            prefixos = tuple(cfg._lista(cfg.cnpj_cnaes))
            corte = self.hoje - timedelta(days=cfg.cnpj_dias)

            candidatos: dict[str, dict] = {}
            for i in range(10):
                nome = f"Estabelecimentos{i}.zip"
                if not self.fonte.existe(nome):
                    continue
                with self.fonte.arquivo(nome) as z:
                    for l in _linhas(z):
                        if len(l) <= EST["municipio"] or l[EST["municipio"]] not in municipios:
                            continue
                        if l[EST["situacao"]] != SITUACAO_ATIVA:
                            continue
                        inicio = _data(l[EST["data_inicio"]])
                        if not inicio or inicio < corte:
                            continue
                        if prefixos and not l[EST["cnae"]].startswith(prefixos):
                            continue
                        cnpj = l[EST["cnpj_basico"]] + l[EST["cnpj_ordem"]] + l[EST["cnpj_dv"]]
                        candidatos[cnpj] = {
                            "basico": l[EST["cnpj_basico"]], "cnpj": cnpj, "fantasia": l[EST["nome_fantasia"]].strip(),
                            "filial": l[EST["matriz_filial"]] == "2", "inicio": inicio, "cnae": l[EST["cnae"]],
                            "bairro": l[EST["bairro"]].strip().title(), "municipio": municipios[l[EST["municipio"]]],
                            "uf": l[EST["uf"]],
                        }
            if not candidatos:
                return []
            basicos = {c["basico"] for c in candidatos.values()}

            meis: set[str] = set()
            if not cfg.cnpj_incluir_mei and self.fonte.existe("Simples.zip"):
                with self.fonte.arquivo("Simples.zip") as z:
                    for l in _linhas(z):
                        if l and l[0] in basicos and len(l) > SIMPLES["opcao_mei"] and l[SIMPLES["opcao_mei"]] == "S":
                            meis.add(l[0])

            razoes: dict[str, str] = {}
            for i in range(10):
                nome = f"Empresas{i}.zip"
                if not self.fonte.existe(nome):
                    continue
                with self.fonte.arquivo(nome) as z:
                    for l in _linhas(z):
                        if l and l[0] in basicos:
                            razoes[l[0]] = l[EMP["razao_social"]].strip()

            achados = []
            for c in sorted(candidatos.values(), key=lambda x: x["inicio"], reverse=True):
                if c["basico"] in meis:
                    continue
                razao = razoes.get(c["basico"], "")
                nome = c["fantasia"] or razao or f"Empresa {formatar_cnpj(c['cnpj'])}"
                atividade = cnaes.get(c["cnae"], f"CNAE {c['cnae']}")
                contexto = (
                    f"{'Nova filial' if c['filial'] else 'Empresa aberta'} em {c['inicio']:%d/%m/%Y} em {c['municipio']}"
                    f"{' (bairro ' + c['bairro'] + ')' if c['bairro'] else ''}. Atividade principal: {atividade}."
                    f"{' Filial de empresa já existente: nova unidade.' if c['filial'] else ''}"
                    f" Razão social: {razao or 'não informada'}. CNPJ {formatar_cnpj(c['cnpj'])}."
                )
                achados.append(Achado(
                    chave=c["cnpj"], tipo="oportunidade", titulo=nome,
                    url=None, publicado_em=datetime.combine(c["inicio"], datetime.min.time()),
                    dados={
                        "nome": nome, "tipo": "empresa", "organizacao": razao or nome, "setor": atividade,
                        "cnpj": c["cnpj"], "cidade": c["municipio"], "fonte_tipo": "cnpj",
                        "fonte_nome": f"Dados Abertos CNPJ — Receita Federal ({self.fonte.mes})",
                        "contexto": contexto,
                        "fatos": contexto,
                        "canais": None,
                        "tags": ["empresa-nova"] + (["filial"] if c["filial"] else []),
                    },
                ))
                if len(achados) >= cfg.cnpj_limite:
                    break
            return achados
        finally:
            self.fonte.limpar()
