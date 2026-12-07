"""Extração de empresa, pessoa, cargo e datas a partir do texto completo de um item.

Antes, o nome vinha só da manchete. Agora o texto analisado é manchete + resumo + corpo/descrição,
e os candidatos são pontuados:
- padrões fortes de empresa (Clínica X, Construtora Y, "X Ltda", "a empresa X");
- padrões de pessoa com papel profissional ("o empresário Fulano", "Fulano, sócio da X");
- aparecer na manchete e no corpo vale mais que aparecer uma vez só;
- órgãos públicos e nomes de lugares são descartados.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime

MAI = r"[A-ZÁÂÃÀÉÊÍÓÔÕÚÇ]"
PAL = rf"{MAI}[\wÀ-ÿ'’&-]*"
CON = r"(?:de|da|do|das|dos|e|&|d')"
NOME = rf"{PAL}(?:\s+(?:{CON}\s+)?{PAL}){{0,4}}"
NOME_PESSOA = rf"{PAL}(?:\s+(?:{CON}\s+)?{PAL}){{1,4}}"

TIPOS_ORG = (
    "Clínica|Clinica|Construtora|Incorporadora|Imobiliária|Grupo|Hospital|Laboratório|Escola|Colégio|Faculdade|"
    "Restaurante|Supermercado|Supermercados|Farmácia|Drogaria|Academia|Loja|Lojas|Rede|Escritório|Indústria|Indústrias|"
    "Fábrica|Padaria|Hotel|Instituto|Cooperativa|Startup|Agência|Consultoria|Transportadora|Distribuidora|"
    "Concessionária|Pizzaria|Hamburgueria|Cafeteria|Studio|Estúdio|Odontologia|Advocacia|Advogados|Contabilidade|"
    "Engenharia|Arquitetura|Pet Shop|Auto Center|Atacadista|Atacarejo|Shopping|Centro Médico|Policlínica|Metalúrgica|"
    "Laticínios|Têxtil|Confecções|Tecnologia|Software|Holding|Empreendimentos|Participações|Seguros|Veículos|Motors|Móveis"
)
SUFIXOS_ORG = r"(?:Ltda\.?|LTDA|S/?A|S\.A\.|Eireli|EIRELI|ME|EPP)"
PAPEIS = (
    r"empresári[oa]|empreendedor[a]?|médic[oa]|dentista|advogad[oa]|engenheir[oa]|arquitet[oa]|contador[a]?|"
    r"fundador[a]?|cofundador[a]?|sóci[oa](?:-\w+)?|diretor[a]?(?:-\w+)?|presidente|CEO|gerente|proprietári[oa]|dono|dona|"
    r"superintendente|coordenador[a]?|executiv[oa]|investidor[a]?|franqueado|franqueada"
)
PUBLICOS = re.compile(
    r"^(?:prefeitura|câmara|camara|governo|secretaria|polícia|policia|bombeiros|defesa civil|tribunal|ministério|"
    r"ministerio|justiça|justica|receita|detran|cemig|copasa|sus|inss|estado|município|municipio|assembleia|"
    r"juiz de fora|zona da mata|minas gerais|brasil|mg|jf|rio de janeiro|são paulo|belo horizonte)\b", re.I)
LUGARES = ("juiz de fora", "zona da mata", "minas gerais", "regiao", "cidade", "mg", "jf")
GENERICAS = {"de", "da", "do", "das", "dos", "e", "empresa", "empresas", "nova", "novo", "grupo", "loja", "clinica",
             "rede", "escola", "hospital", "restaurante", "startup", "industria", "fabrica", "unidade", "centro"}
IGNORAR_INICIO = {"o", "a", "os", "as", "em", "no", "na", "nos", "nas", "com", "para", "segundo", "após", "apos", "nesta",
                  "neste", "nova", "novo", "novas", "novos", "mais", "veja", "confira", "saiba", "leia", "foto", "vídeo",
                  "segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo", "hoje", "ontem", "amanhã"}


def _ascii(t: str) -> str:
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


def _limpa(nome: str) -> str | None:
    nome = re.sub(r"\s+", " ", (nome or "").strip(" .,;:-–—\"'“”‘’()"))
    partes = nome.split(" ")
    while partes and partes[0].lower() in IGNORAR_INICIO:
        partes.pop(0)
    while partes and (partes[-1].lower() in {"de", "da", "do", "das", "dos", "e", "&"}):
        partes.pop()
    nome = " ".join(partes)
    if len(nome) < 3 or PUBLICOS.match(nome):
        return None
    resto = _ascii(nome)
    for lugar in LUGARES:
        resto = resto.replace(lugar, " ")
    if not [w for w in re.findall(r"[a-z0-9]+", resto) if w not in GENERICAS]:
        return None  # só tipo genérico + lugar ("Empresa de Juiz de Fora")
    return nome


@dataclass
class Extracao:
    organizacao: str | None = None
    pessoa: str | None = None
    cargo: str | None = None
    confianca: str = "baixa"  # alta: padrão forte confirmado no texto; media: padrão forte; baixa: heurística
    candidatos: list[tuple[str, int]] = field(default_factory=list)
    cnpjs: list[str] = field(default_factory=list)

    @property
    def nome(self) -> str | None:
        return self.pessoa or self.organizacao


def cnpjs_no_texto(texto: str) -> list[str]:
    out = []
    for m in re.finditer(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b", texto or ""):
        d = re.sub(r"\D", "", m.group())
        if len(d) == 14 and d not in out:
            out.append(d)
    return out


def extrair(titulo: str, texto: str = "") -> Extracao:
    titulo = re.sub(r"\s+-\s+[^-]{2,60}$", "", titulo or "")  # remove " - Portal" (Google/Bing News)
    corpo = f"{titulo}. {texto or ''}"
    x = Extracao(cnpjs=cnpjs_no_texto(corpo))
    pontos: Counter[str] = Counter()
    forte: set[str] = set()

    def add(nome, peso, eh_forte=False):
        n = _limpa(nome)
        if n:
            pontos[n] += peso
            if eh_forte:
                forte.add(n)
            return n
        return None

    # Empresas: tipo + nome ("Clínica Sorriso Pleno"), nome + sufixo ("Alfa Engenharia Ltda"), "a empresa X"
    for m in re.finditer(rf"\b(?:{TIPOS_ORG})\s+(?:{CON}\s+)?{NOME}", corpo):
        add(m.group(), 6, True)
    for m in re.finditer(rf"{NOME}\s+{SUFIXOS_ORG}", corpo):
        add(m.group(), 7, True)
    for m in re.finditer(rf"\b(?:a|da|na|pela) (?:empresa|marca|rede|franquia|startup|companhia)\s+({NOME})", corpo):
        add(m.group(1), 6, True)
    for m in re.finditer(r"[“\"]([^”\"]{3,60})[”\"]", corpo):
        if re.match(MAI, m.group(1)):
            add(m.group(1), 2)

    # Pessoas com papel: "o empresário Fulano de Tal" / "Fulano de Tal, sócio da X"
    pessoas: Counter[str] = Counter()
    cargos: dict[str, str] = {}
    orgs_de_pessoa: dict[str, str] = {}
    for m in re.finditer(rf"\b(?i:o|a|pel[oa]|d[oa])\s+((?i:{PAPEIS}))\s+({NOME_PESSOA})", corpo):
        n = _limpa(m.group(2))
        if n and re.match(MAI, n):
            pessoas[n] += 5
            cargos.setdefault(n, m.group(1).lower())
    for m in re.finditer(rf"({NOME_PESSOA}),\s+(?:que é\s+)?({PAPEIS})(?:\s+(?:da|do|de)\s+({NOME}))?", corpo):
        n = _limpa(m.group(1))
        if n:
            pessoas[n] += 5
            cargos.setdefault(n, m.group(2).lower())
            if m.group(3):
                org = add(m.group(3), 5, True)
                if org:
                    orgs_de_pessoa[n] = org
    for m in re.finditer(rf"({NOME_PESSOA})\s+(?:assume|assumiu|é o novo|é a nova|foi nomead[oa]|toma posse)", corpo):
        n = _limpa(m.group(1))
        if n:
            pessoas[n] += 4
            cargos.setdefault(n, "novo cargo")

    # Heurística de reserva: sequências capitalizadas da manchete (o que existia antes)
    for m in re.finditer(NOME, titulo):
        n = _limpa(m.group())
        if n and n not in pontos and len(n.split()) >= 2:
            pontos[n] += 1

    # Reforço: aparece no título e se repete no corpo
    tn = _ascii(titulo)
    cn = _ascii(texto)
    for n in list(pontos):
        a = _ascii(n)
        pontos[n] += (3 if a in tn else 0) + min(cn.count(a), 3)
    for n in list(pessoas):
        a = _ascii(n)
        pessoas[n] += (2 if a in tn else 0) + min(cn.count(a), 3)
        pontos.pop(n, None)  # pessoa não é empresa

    # Remove candidatos contidos em outros maiores ("Sorriso" dentro de "Clínica Sorriso")
    for n in list(pontos):
        if any(n != o and _ascii(n) in _ascii(o) and pontos[o] >= pontos[n] for o in pontos):
            pontos.pop(n)

    x.candidatos = pontos.most_common(5)
    if pontos:
        x.organizacao = pontos.most_common(1)[0][0]
    if pessoas:
        x.pessoa = pessoas.most_common(1)[0][0]
        x.cargo = cargos.get(x.pessoa)
        x.organizacao = orgs_de_pessoa.get(x.pessoa) or x.organizacao
    if (x.organizacao and x.organizacao in forte) or x.pessoa:
        x.confianca = "alta" if (x.organizacao and _ascii(x.organizacao) in tn) or (x.pessoa and _ascii(x.pessoa) in tn) else "media"
    return x


# ---------------- datas de eventos ----------------
MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
         "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
PASSADO = re.compile(r"\b(aconteceu|foi realizad[oa]|reuniu|realizou-se|encerrou|encerrad[oa]|teve inicio|marcou presenca|"
                     r"ocorreu|participaram|lotou)\b")


def data_evento(texto: str, referencia: date | None = None) -> datetime | None:
    """Acha a data de um evento no texto ("12 de dezembro", "12/12", "dia 12/12 às 19h")."""
    ref = referencia or date.today()
    t = _ascii(texto)
    dia = mes = ano = None
    m = re.search(r"\b(\d{1,2})(?:º|o)?\s+de\s+(" + "|".join(MESES) + r")(?:\s+de\s+(\d{4}))?", t)
    if m:
        dia, mes, ano = int(m.group(1)), MESES[m.group(2)], int(m.group(3)) if m.group(3) else None
    else:
        m = re.search(r"\b(?:dia|em|no dia|data:?)\s*(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t) or \
            re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t)
        if m:
            dia, mes = int(m.group(1)), int(m.group(2))
            ano = int(m.group(3)) if m.group(3) else None
            if ano and ano < 100:
                ano += 2000
    if not dia or not mes or not (1 <= mes <= 12 and 1 <= dia <= 31):
        return None
    if not ano:
        ano = ref.year
        try:
            if (date(ano, mes, dia) - ref).days < -60:
                ano += 1  # "15 de janeiro" lido em dezembro = ano que vem
        except ValueError:
            return None
    hora = minuto = 0
    h = re.search(r"\b(?:as|a partir das|das)\s+(\d{1,2})h(\d{2})?", t) or re.search(r"\b(\d{1,2})h(\d{2})?\b", t)
    if h and int(h.group(1)) < 24:
        hora, minuto = int(h.group(1)), int(h.group(2) or 0)
    try:
        return datetime(ano, mes, dia, hora, minuto)
    except ValueError:
        return None


def ja_aconteceu(texto: str) -> bool:
    return bool(PASSADO.search(_ascii(texto)))
