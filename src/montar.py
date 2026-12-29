"""Monta os atributos mes a mes e grava em Parquet, para caber em uma maquina comum."""
import duckdb
import numpy as np

import atributos as A
from base import RAIZ, ler

if __name__ == "__main__":
    con = duckdb.connect(str(RAIZ / "data/voos.duckdb"), config={"memory_limit": "4GB", "threads": 2})
    ler(con, str(RAIZ / "data/raw/vra_*.csv"))
    print(con.sql("""select (select count(*) from bruto) as registros,
                            (select count(*) from bruto where linha = 'N' and situacao = 'REALIZADO' and assentos > 0
                             and partida_prevista is not null and chegada_prevista is not null) as elegiveis,
                            (select count(*) from voos) as usados""").df().to_string(index=False))
    con.execute("drop table bruto")
    A.preparar(con)
    saida = RAIZ / "data/atributos"; saida.mkdir(exist_ok=True)
    for (mes,) in con.sql("select distinct strftime(partida_prevista, '%Y-%m') m from voos order by 1").fetchall():
        con.execute(f"create or replace temp view pedido as select * from voos where strftime(partida_prevista, '%Y-%m') = '{mes}'")
        x = A.calcular(con, "pedido").merge(con.sql("select id, atrasou, atraso_chegada from pedido").df(), on="id")
        num = [c for c in A.colunas_modelo() if c not in A.CATEGORICAS]
        x[num] = x[num].astype(np.float32)
        x[["id", "voo", "partida_prevista", "hora", "atrasou", "atraso_chegada"] + A.colunas_modelo()].to_parquet(saida / f"{mes}.parquet")
    print("meses gravados:", len(list(saida.glob("*.parquet"))))
