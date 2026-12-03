"""Registro dos coletores disponíveis."""
from app.coletores.base import Coletor, executar  # noqa: F401
from app.coletores.cnpj import ColetorCNPJ
from app.coletores.diario_oficial import ColetorDiarioOficial
from app.coletores.eventos import ColetorEventos
from app.coletores.instagram import ColetorInstagram
from app.coletores.noticias import ColetorNoticias

REGISTRO: dict[str, type[Coletor]] = {
    ColetorNoticias.nome: ColetorNoticias,
    ColetorDiarioOficial.nome: ColetorDiarioOficial,
    ColetorEventos.nome: ColetorEventos,
    ColetorInstagram.nome: ColetorInstagram,
    ColetorCNPJ.nome: ColetorCNPJ,
}


def obter(nome: str) -> Coletor:
    return REGISTRO[nome]()
