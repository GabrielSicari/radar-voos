"""Atributos do voo no instante da decisao: 3 horas antes da partida prevista.

Regra unica do projeto: nenhum atributo pode usar algo que aconteceu depois desse instante.
Treino, teste e API passam por esta mesma funcao, para nao existirem duas versoes da conta.

Estado do momento vem de somas acumuladas de eventos. Cada evento entra na hora em que ficou
conhecido: a partida atrasada so conta depois que o aviao decolou, nao na hora prevista.
"""
import duckdb

ANTECEDENCIA = 3  # horas

HIST = {  # taxa de atraso dos ultimos 28 dias, por agrupamento
    "h_rota_cia": ["cia", "origem", "destino"],
    "h_voo": ["cia", "voo", "origem"],
    "h_origem_hora": ["origem", "hora"],
    "h_destino": ["destino"],
    "h_cia": ["cia"],
}
# nome: (chave, coluna do aeroporto no pedido, tabela de eventos, janela em horas)
ESTADO = {
    "part_origem_3h": (["aeroporto"], "origem", "ev_partidas", 3),
    "cheg_origem_3h": (["aeroporto"], "origem", "ev_chegadas", 3),
    "cheg_destino_3h": (["aeroporto"], "destino", "ev_chegadas", 3),
    "part_cia_6h": (["cia"], "cia", "ev_partidas_cia", 6),
}
CATEGORICAS = ["cia", "origem", "destino", "equipamento"]


def preparar(con: duckdb.DuckDBPyConnection) -> None:
    """Tabelas acumuladas de eventos e historico diario, a partir de `voos`."""
    eventos = {
        "ev_partidas": ("origem as aeroporto", "partida_real", "atraso_partida"),
        "ev_chegadas": ("destino as aeroporto", "chegada_real", "atraso_chegada"),
        "ev_partidas_cia": ("cia", "partida_real", "atraso_partida"),
    }
    for nome, (chave, quando, atraso) in eventos.items():
        k = chave.split()[-1]
        con.execute(f"""create or replace table {nome} as
        select {k}, ts, sum(n) over w as n, sum(tarde) over w as tarde, sum(minutos) over w as minutos
        from (select {chave}, {quando} as ts, count(*) as n, sum(({atraso} >= 30)::int) as tarde,
                     sum(greatest({atraso}, 0)) as minutos from voos group by all)
        window w as (partition by {k} order by ts rows unbounded preceding)""")
    # Voos que ja deveriam ter saido ha 30 min e ainda estao no chao: entram na hora prevista + 30, saem ao decolar.
    con.execute("""create or replace table ev_parados as
        select aeroporto, ts, sum(delta) over (partition by aeroporto order by ts rows unbounded preceding) as parados
        from (select origem as aeroporto, ts, sum(delta) as delta from (
                select origem, partida_prevista + interval 30 minute as ts, 1 as delta from voos where atraso_partida > 30
                union all select origem, partida_real, -1 from voos where atraso_partida > 30) group by all)""")
    for nome, chave in HIST.items():
        k = ", ".join(chave)
        con.execute(f"""create or replace table {nome} as
        select {k}, dia, sum(n) over w as n, sum(tarde) over w as tarde
        from (select {k}, dia, count(*) as n, sum(atrasou) as tarde
              from (select *, partida_prevista::date as dia, hour(partida_prevista) as hora from voos) group by all)
        window w as (partition by {k} order by dia range between interval 27 day preceding and current row)""")


def calcular(con: duckdb.DuckDBPyConnection, pedidos: str = "voos") -> "pd.DataFrame":
    """Atributos de cada linha de `pedidos` (id, cia, voo, origem, destino, equipamento, assentos, horarios previstos)."""
    con.execute(f"""create or replace temp table p as
        select id, cia, voo, origem, destino, equipamento, assentos, partida_prevista,
               partida_prevista - interval {ANTECEDENCIA} hour as corte,
               hour(partida_prevista) as hora, hour(partida_prevista) + minute(partida_prevista) / 60.0 as hora_dec,
               isodow(partida_prevista) as dia_semana, month(partida_prevista) as mes_ano,
               date_diff('minute', partida_prevista, chegada_prevista) as duracao,
               -- Dois dias antes do corte: garante que todos aqueles voos ja pousaram.
               (partida_prevista - interval {ANTECEDENCIA} hour)::date - 2 as dia_hist
        from {pedidos}""")
    cols, joins = [], []
    for nome, chave in HIST.items():
        on = " and ".join(f"p.{k} = {nome}.{k}" for k in chave)
        # O historico precisa estar fresco: sem voo ha mais de 28 dias, fica vazio.
        cols.append(f"case when {nome}.dia >= p.dia_hist - 27 then ({nome}.tarde + 2.0) / ({nome}.n + 20.0) end as {nome}")
        joins.append(f"asof left join {nome} on {on} and p.dia_hist >= {nome}.dia")
    for nome, (chave, col, tab, h) in ESTADO.items():
        a, b, k = f"{nome}_a", f"{nome}_b", chave[0]
        joins.append(f"asof left join {tab} {a} on p.{col} = {a}.{k} and p.corte >= {a}.ts")
        joins.append(f"asof left join {tab} {b} on p.{col} = {b}.{k} and p.corte - interval {h} hour >= {b}.ts")
        n = f"(coalesce({a}.n, 0) - coalesce({b}.n, 0))"
        cols += [f"{n} as {nome}_n",
                 f"(coalesce({a}.tarde, 0) - coalesce({b}.tarde, 0)) / nullif({n}, 0)::double as {nome}_tarde",
                 f"(coalesce({a}.minutos, 0) - coalesce({b}.minutos, 0)) / nullif({n}, 0)::double as {nome}_min"]
    cols.append("coalesce(parados.parados, 0) as parados_origem")
    joins.append("asof left join ev_parados parados on p.origem = parados.aeroporto and p.corte >= parados.ts")
    return con.sql(f"select p.*, {', '.join(cols)} from p {' '.join(joins)} order by p.id").df()


def colunas_modelo() -> list[str]:
    estado = [f"{n}_{s}" for n in ESTADO for s in ("n", "tarde", "min")] + ["parados_origem"]
    return CATEGORICAS + ["assentos", "hora_dec", "dia_semana", "mes_ano", "duracao"] + list(HIST) + estado


def so_agenda() -> list[str]:
    """Sem o estado do momento: serve para medir quanto ele acrescenta."""
    return CATEGORICAS + ["assentos", "hora_dec", "dia_semana", "mes_ano", "duracao"] + list(HIST)
