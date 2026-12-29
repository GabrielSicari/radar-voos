import pickle
import sys
from pathlib import Path

import duckdb
import lightgbm as lgb
import pytest
from sklearn.isotonic import IsotonicRegression

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import atributos as A  # noqa: E402
from test_atributos import voos_falsos  # noqa: E402


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    v = voos_falsos()
    # Codigos no formato real, porque a API valida o tamanho.
    v["origem"], v["destino"] = "SB" + v.origem + "X", "SB" + v.destino + "X"
    con = duckdb.connect(str(tmp_path / "v.duckdb"))
    con.register("v", v)
    con.execute("create table voos as select * from v")
    A.preparar(con)
    x = A.calcular(con)
    con.unregister("v")
    con.close()
    cats = {}
    for c in A.CATEGORICAS:
        x[c] = x[c].astype("category")
        cats[c] = list(x[c].cat.categories)
    m = lgb.train({"objective": "binary", "verbose": -1}, lgb.Dataset(x[A.colunas_modelo()], v.atrasou), 5)
    m.save_model(str(tmp_path / "modelo.txt"))
    cal = IsotonicRegression(out_of_bounds="clip").fit(m.predict(x[A.colunas_modelo()]), v.atrasou)
    with open(tmp_path / "apoio.pkl", "wb") as f:
        pickle.dump({"calibrador": cal, "categorias": cats}, f)
    monkeypatch.setenv("VOOS_DB", str(tmp_path / "v.duckdb"))
    monkeypatch.setenv("VOOS_MODELO", str(tmp_path))
    sys.modules.pop("api", None)
    import api
    from fastapi.testclient import TestClient
    with TestClient(api.app) as c:
        yield c


BASE = dict(cia="AAA", voo="1", origem="SBXX", destino="SBYX", equipamento="A320", assentos=180,
            partida_prevista="2025-02-10T12:00:00", chegada_prevista="2025-02-10T13:30:00")


def test_previsao(cliente):
    r = cliente.post("/previsao", json=BASE)
    assert r.status_code == 200 and 0 <= r.json()["probabilidade"] <= 1
    assert r.json()["decidido_em"] == "2025-02-10T09:00:00" and r.json()["nunca_vistos_no_treino"] == []


def test_recusa_data_sem_dados(cliente):
    assert cliente.post("/previsao", json={**BASE, "partida_prevista": "2027-01-01T10:00:00", "chegada_prevista": "2027-01-01T11:00:00"}).status_code == 409


def test_recusa_chegada_antes_da_partida(cliente):
    assert cliente.post("/previsao", json={**BASE, "chegada_prevista": "2025-02-10T11:00:00"}).status_code == 422


def test_avisa_companhia_desconhecida(cliente):
    assert "cia" in cliente.post("/previsao", json={**BASE, "cia": "ZZZ"}).json()["nunca_vistos_no_treino"]
