"""Le os CSVs da ANAC e monta a tabela de voos domesticos de passageiros."""
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parents[1]
ATRASO = 30  # minutos na chegada; mesma faixa que a ANAC usa a partir de "Atraso 30-60"


def ler(con: duckdb.DuckDBPyConnection, arquivos: str) -> None:
    data = lambda c: f"""try_strptime("{c}", '%d/%m/%Y %H:%M')"""
    con.execute(f"""
    create or replace table bruto as
    select "Sigla ICAO Empresa Aérea" as cia, "Número Voo" as voo, "Código Tipo Linha" as linha,
           "Modelo Equipamento" as equipamento, try_cast("Número de Assentos" as int) as assentos,
           "Sigla ICAO Aeroporto Origem" as origem, "Sigla ICAO Aeroporto Destino" as destino,
           {data('Partida Prevista')} as partida_prevista, {data('Partida Real')} as partida_real,
           {data('Chegada Prevista')} as chegada_prevista, {data('Chegada Real')} as chegada_real,
           "Situação Voo" as situacao
    from read_csv('{arquivos}', delim=';', header=true, all_varchar=true, union_by_name=true)""")
    # Fora: voos sem horario previsto (extras), cargueiros e registros com horario real impossivel
    # (mais de 60 min adiantado ou mais de um dia atrasado, quase sempre erro de digitacao da data).
    con.execute(f"""
    create or replace table voos as
    select row_number() over (order by partida_prevista, cia, voo, origem) as id, *,
           date_diff('minute', partida_prevista, partida_real) as atraso_partida,
           date_diff('minute', chegada_prevista, chegada_real) as atraso_chegada,
           (date_diff('minute', chegada_prevista, chegada_real) >= {ATRASO})::int as atrasou
    from (select distinct * from bruto
          where linha = 'N' and situacao = 'REALIZADO' and assentos > 0
            and partida_prevista is not null and chegada_prevista is not null
            and partida_real is not null and chegada_real is not null)
    where date_diff('minute', partida_prevista, partida_real) between -60 and 1440
      and date_diff('minute', chegada_prevista, chegada_real) between -180 and 1440
      and chegada_real > partida_real""")
