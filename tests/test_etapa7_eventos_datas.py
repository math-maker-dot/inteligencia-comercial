"""Eventos com data passada não aparecem; os antigos do banco são arquivados."""
import json
from datetime import date, datetime, timedelta

from app import coletores
from app.agendador import AGENDA, executar_job
from app.coletores.eventos import ColetorEventos, _dt
from app.coletores.extracao import data_evento
from app.models import Evento, Tarefa
from app.services import eventos as svc

REF = date(2026, 12, 7)


def test_escolhe_a_data_futura_entre_varias():
    t = "Inscrições até 5 de dezembro. O encontro será em 20 de dezembro, às 19h."
    assert data_evento(t, REF, REF) == datetime(2026, 12, 20, 19, 0)


def test_todas_passadas_devolve_passada():
    assert data_evento("O seminário aconteceu em 2 de dezembro", REF, REF).date() < REF


def test_dia_da_semana_entre_parenteses():
    assert data_evento("O workshop acontece nesta quinta-feira (10), às 18h30", REF, REF) == datetime(2026, 12, 10, 18, 30)
    assert data_evento("no sábado (3)", date(2026, 12, 28), date(2026, 12, 28)) == datetime(2027, 1, 3)


def test_fracoes_e_placares_nao_viram_data():
    assert data_evento("Atende 24/7 e cresceu 1/3 no ano", REF, REF) is None
    assert data_evento("Palestra no dia 15/12 às 19h", REF, REF) == datetime(2026, 12, 15, 19, 0)
    assert data_evento("Feira em 10/01/2027", REF, REF) == datetime(2027, 1, 10)


def test_ano_ausente_usa_data_da_publicacao():
    # notícia publicada em 20/11 sobre "5 de dezembro": é deste ano, já passou em 07/12
    assert data_evento("Evento em 5 de dezembro", date(2026, 11, 20), REF) == datetime(2026, 12, 5)


def test_fuso_do_schema_org_convertido_para_horario_local():
    assert _dt("2026-12-10T22:00:00Z") == datetime(2026, 12, 10, 19, 0)  # UTC -> America/Sao_Paulo
    assert _dt("2026-12-10T19:00:00-03:00") == datetime(2026, 12, 10, 19, 0)
    assert _dt("2026-12-10") == datetime(2026, 12, 10)


def test_proximos_esconde_passados_e_sem_data_antigos(db):
    agora = svc.agora()
    db.add_all([
        Evento(titulo="Ontem", inicio=agora - timedelta(days=1), relevancia=50, status="sugerido"),
        Evento(titulo="Hoje cedo", inicio=agora.replace(hour=0, minute=1), relevancia=50, status="sugerido"),
        Evento(titulo="Semana que vem", inicio=agora + timedelta(days=7), relevancia=50, status="sugerido"),
        Evento(titulo="Feira em andamento", inicio=agora - timedelta(days=2), fim=agora + timedelta(days=1), relevancia=50),
        Evento(titulo="Sem data antigo", relevancia=50, status="sugerido", created_at=agora - timedelta(days=30)),
        Evento(titulo="Sem data recente", relevancia=50, status="sugerido", created_at=agora - timedelta(days=1)),
    ])
    db.commit()
    assert {e.titulo for e in svc.proximos(db)} == {"Hoje cedo", "Semana que vem", "Feira em andamento", "Sem data recente"}


def test_arquivar_passados(db):
    agora = svc.agora()
    sug = Evento(titulo="Palestra passada", inicio=agora - timedelta(days=3), relevancia=50, status="sugerido")
    inte = Evento(titulo="Fórum passado", inicio=agora - timedelta(days=3), relevancia=50, status="interesse")
    db.add_all([sug, inte])
    db.flush()
    db.add(Tarefa(titulo="Fazer inscrição: Fórum passado", tipo="evento", evento_id=inte.id, chave=f"ev{inte.id}:inscricao",
                  vencimento=agora.date() - timedelta(days=4)))
    db.commit()
    assert svc.arquivar_passados(db) == 1
    db.commit()
    assert sug.status == "encerrado" and inte.status == "interesse"  # você ainda registra se participou
    assert db.query(Tarefa).one().status == "cancelada"
    assert "manutencao:eventos" in {j for j, _, _ in AGENDA}
    assert "0 arquivados" in executar_job("manutencao:eventos")


def test_coleta_e_cadastro(db):
    agora = svc.agora()
    passado = (agora - timedelta(days=2)).isoformat()
    futuro = (agora + timedelta(days=5)).isoformat()
    html = ('<script type="application/ld+json">' + json.dumps([
        {"@type": "Event", "name": "Encontro de Empresários passado", "startDate": passado,
         "location": {"name": "ACIJF", "address": {"addressLocality": "Juiz de Fora"}}},
        {"@type": "Event", "name": "Encontro de Empresários futuro", "startDate": futuro,
         "location": {"name": "ACIJF", "address": {"addressLocality": "Juiz de Fora"}}},
    ]) + "</script>")
    coletores.executar(db, ColetorEventos(paginas_html={"https://x/agenda": html}, feeds_xml={}))
    assert [e.titulo for e in db.query(Evento)] == ["Encontro de Empresários futuro"]
    # cadastro manual pode registrar evento passado (ex.: para anotar que participou)
    assert svc.registrar(db, titulo="Networking ACIJF", inicio=agora - timedelta(days=1), permitir_passado=True,
                         relevancia_minima=0) is not None
    assert svc.registrar(db, titulo="Networking ACIJF 2", inicio=agora - timedelta(days=1), relevancia_minima=0) is None
