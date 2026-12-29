"""Arquivo leve do painel: desempenho em 2026 e a reprise de dois dias em cada aeroporto."""
import json

import pandas as pd

from base import RAIZ

AEROPORTOS = {"SBGR": "Guarulhos", "SBSP": "Congonhas", "SBKP": "Campinas", "SBGL": "Rio, Galeão", "SBRJ": "Rio, Santos Dumont", "SBBR": "Brasília",
              "SBCF": "Belo Horizonte", "SBRF": "Recife", "SBSV": "Salvador", "SBPA": "Porto Alegre", "SBCT": "Curitiba", "SBFZ": "Fortaleza"}

if __name__ == "__main__":
    a = json.loads((RAIZ / "modelo/avaliacao.json").read_text())
    t = pd.read_parquet(RAIZ / "data/teste.parquet")
    t["dia"] = t.partida_prevista.dt.strftime("%Y-%m-%d")
    reprise = []
    for cod, nome in AEROPORTOS.items():
        x = t[t.origem == cod]
        g = x.groupby("dia").agg(n=("id", "size"), tarde=("atrasou", "mean"))
        g = g[g.n >= 0.7 * g.n.median()].sort_values(["tarde", "n"])
        dias = {}
        # Dia comum = o do meio da lista; dia ruim = o de maior taxa. Escolhidos pelo resultado real, nao pelo modelo.
        for rotulo, dia in (("comum", g.index[len(g) // 2]), ("ruim", g.index[-1])):
            y = x[x.dia == dia].sort_values("partida_prevista")
            m = (y.partida_prevista.dt.hour * 60 + y.partida_prevista.dt.minute).tolist()
            dias[rotulo] = {"d": dia, "v": [[int(k), str(c), str(d), round(100 * float(p)), int(r)]
                                            for k, c, d, p, r in zip(m, y.cia, y.destino, y.p, y.atraso_chegada)]}
        reprise.append({"c": cod, "n": nome, "taxa": round(float(x.atrasou.mean()), 4), "voos": len(x), "dias": dias})
    saida = {"reprise": reprise, **{k: a[k] for k in ("modelo", "so_agenda", "historico_rota", "atraso_no_aeroporto", "curva", "calibracao", "vida", "treino", "ajuste")}}
    arq = RAIZ / "docs/painel.json"
    arq.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")))
    print(arq.stat().st_size // 1024, "KB")
