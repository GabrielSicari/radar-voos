"""O teste que importa: refaz a conta na forca bruta e confere que o futuro nao vaza."""
import sys
from datetime import timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import atributos  # noqa: E402


def voos_falsos(n=4000, semente=3):
    g = np.random.default_rng(semente)
    pp = pd.Timestamp("2025-01-01") + pd.to_timedelta(np.sort(g.integers(0, 60 * 24 * 60, n)), unit="min")
    atraso = np.where(g.random(n) < .2, g.integers(30, 300, n), g.integers(-10, 25, n))
    dur = g.integers(60, 200, n)
    d = pd.DataFrame({"id": np.arange(n), "cia": g.choice(["AAA", "BBB"], n), "voo": g.choice(["1", "2", "3"], n),
                      "equipamento": "A320", "assentos": 180, "origem": g.choice(["X", "Y", "Z"], n),
                      "destino": g.choice(["X", "Y", "Z"], n), "partida_prevista": pp})
    d["partida_real"] = pp + pd.to_timedelta(atraso, unit="min")
    d["chegada_prevista"] = pp + pd.to_timedelta(dur, unit="min")
    d["chegada_real"] = d.chegada_prevista + pd.to_timedelta(atraso + g.integers(-10, 10, n), unit="min")
    d["atraso_partida"] = atraso
    d["atraso_chegada"] = ((d.chegada_real - d.chegada_prevista).dt.total_seconds() // 60).astype(int)
    d["atrasou"] = (d.atraso_chegada >= 30).astype(int)
    return d


def rodar(voos, pedidos=None):
    con = duckdb.connect()
    con.register("v", voos)
    con.execute("create table voos as select * from v")
    atributos.preparar(con)
    if pedidos is None:
        return atributos.calcular(con)
    con.register("ped", pedidos)
    return atributos.calcular(con, "ped")


def test_estado_igual_a_forca_bruta():
    v = voos_falsos()
    a = rodar(v)
    for i in range(500, 4000, 173):
        r, c = v.iloc[i], v.partida_prevista.iloc[i] - timedelta(hours=3)
        saiu = v[(v.origem == r.origem) & (v.partida_real > c - timedelta(hours=3)) & (v.partida_real <= c)]
        assert a.part_origem_3h_n.iloc[i] == len(saiu)
        if len(saiu):
            assert a.part_origem_3h_tarde.iloc[i] == pytest.approx((saiu.atraso_partida >= 30).mean())
        parados = v[(v.origem == r.origem) & (v.atraso_partida > 30)
                    & (v.partida_prevista + timedelta(minutes=30) <= c) & (v.partida_real > c)]
        assert a.parados_origem.iloc[i] == len(parados)


def test_historico_igual_a_forca_bruta():
    v = voos_falsos()
    a = rodar(v)
    dia = v.partida_prevista.dt.normalize()
    for i in range(1500, 4000, 311):
        r = v.iloc[i]
        fim = (r.partida_prevista - timedelta(hours=3)).normalize() - timedelta(days=2)
        h = v[(v.cia == r.cia)]
        ult = dia[h.index][dia[h.index] <= fim].max()
        h = h[(dia[h.index] <= ult) & (dia[h.index] >= ult - timedelta(days=27))]
        assert a.h_cia.iloc[i] == pytest.approx((h.atrasou.sum() + 2) / (len(h) + 20))


def test_o_futuro_nao_vaza():
    """Estraga tudo o que so se soube depois do corte de um voo. Os atributos dele nao podem mudar."""
    v = voos_falsos()
    a = rodar(v)
    for i in (900, 1700, 2600, 3300):
        corte = v.partida_prevista.iloc[i] - timedelta(hours=3)
        w = v.copy()
        fut = w.partida_real > corte
        # Partida que ja estava atrasada no corte continua atrasada; so muda o quanto.
        w.loc[fut & (w.atraso_partida > 30), "partida_real"] += timedelta(hours=9)
        w.loc[fut & (w.atraso_partida > 30), "atraso_partida"] += 540
        cheg = w.chegada_real > corte
        w.loc[cheg, "chegada_real"] += timedelta(hours=9)
        w.loc[cheg, "atraso_chegada"] += 540
        w.loc[cheg, "atrasou"] = 1
        b = rodar(w)
        cols = [c for c in atributos.colunas_modelo()]
        pd.testing.assert_frame_equal(a.iloc[[i]][cols], b.iloc[[i]][cols])


def test_pedido_avulso_igual_ao_lote():
    """A API calcula um voo por vez; o resultado tem de ser o mesmo do treino."""
    v = voos_falsos()
    lote, um = rodar(v), rodar(v, voos_falsos().iloc[[2222]])
    pd.testing.assert_frame_equal(lote.iloc[[2222]].reset_index(drop=True), um.reset_index(drop=True))
