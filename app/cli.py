"""Linha de comando para rodar pesquisas e relatórios sem abrir a interface.

Exemplos:
  python -m app.cli coletar noticias        (ou: eventos, diario_oficial, cnpj, todos)
  python -m app.cli rotina
  python -m app.cli relatorio diario        (ou: semanal)
"""
import argparse
import sys

from app import coletores
from app.agendador import executar_job
from app.db import init_db


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli", description="Inteligência Comercial")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("coletar")
    c.add_argument("nome", choices=[*coletores.REGISTRO, "todos"])
    sub.add_parser("rotina")
    r = sub.add_parser("relatorio")
    r.add_argument("tipo", choices=["diario", "semanal"])
    a = p.parse_args(argv)
    init_db()
    if a.cmd == "coletar":
        nomes = [n for n in coletores.REGISTRO if n != "cnpj"] if a.nome == "todos" else [a.nome]
        for n in nomes:
            print(executar_job(f"coletor:{n}"))
    elif a.cmd == "rotina":
        print(executar_job("rotina:semanal"))
    else:
        print(executar_job(f"relatorio:{a.tipo}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
