"""Treina, calibra e avalia. Depois simula a vida em producao: modelo parado ou retreinado?

Treino ate jun/2025, ajuste e calibracao em jul a dez/2025, prova em 2026. O teste so e lido no fim.
"""
import json
import pickle

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

import atributos as A
from base import RAIZ

INICIO, VAL, TESTE, FIM = "2023-03-01", "2025-07-01", "2026-01-01", "2026-11-01"  # fev/2023 fica de fora: o historico ainda enche
PARAMS = dict(objective="binary", learning_rate=0.05, num_leaves=63, min_data_in_leaf=400, feature_fraction=0.7,
              bagging_fraction=0.8, bagging_freq=1, lambda_l2=5, max_cat_to_onehot=8, cat_smooth=50,
              verbose=-1, seed=7, num_threads=2)


def treinar(tr, va, cols, rodadas=1500):
    d = lgb.Dataset(tr[cols], tr.atrasou, categorical_feature=[c for c in A.CATEGORICAS if c in cols])
    return lgb.train(PARAMS, d, rodadas, valid_sets=[lgb.Dataset(va[cols], va.atrasou, reference=d)],
                     callbacks=[lgb.early_stopping(60, verbose=False)])


def medir(y, p) -> dict:
    ordem = np.argsort(-np.asarray(p), kind="stable")
    y = np.asarray(y)[ordem]
    k = int(np.ceil(0.10 * len(y)))
    return {"auc": float(roc_auc_score(y, np.asarray(p)[ordem])), "precisao_media": float(average_precision_score(y, np.asarray(p)[ordem])),
            "captura_10": float(y[:k].sum() / y.sum()), "acerto_10": float(y[:k].mean()), "base": float(y.mean()), "n": int(len(y))}


def psi(a: pd.Series, b: pd.Series, faixas=10) -> float:
    """Quanto a distribuicao mudou. Acima de 0,2 costuma pedir atencao."""
    q = np.unique(np.nanquantile(a, np.linspace(0, 1, faixas + 1)))
    if len(q) < 3:
        return 0.0
    q[0], q[-1] = -np.inf, np.inf
    pa, pb = (np.histogram(s.dropna(), q)[0] / max(1, s.notna().sum()) + 1e-4 for s in (a, b))
    return float(((pb - pa) * np.log(pb / pa)).sum())


def carregar() -> pd.DataFrame:
    d = pd.read_parquet(RAIZ / "data/atributos")
    d = d[(d.partida_prevista >= INICIO) & (d.partida_prevista < FIM)].sort_values("partida_prevista", kind="stable").reset_index(drop=True)
    for c in A.CATEGORICAS:
        d[c] = d[c].astype("category")
    return d


if __name__ == "__main__":
    d = carregar()
    tr = d[d.partida_prevista < VAL]
    va = d[(d.partida_prevista >= VAL) & (d.partida_prevista < TESTE)]
    te = d[d.partida_prevista >= TESTE]
    print("treino", len(tr), "ajuste", len(va), "teste", len(te), "base", tr.atrasou.mean(), va.atrasou.mean(), te.atrasou.mean())

    completo, agenda = A.colunas_modelo(), A.so_agenda()
    m, ma = treinar(tr, va, completo), treinar(tr, va, agenda)
    cal = IsotonicRegression(out_of_bounds="clip", y_min=0.001, y_max=0.999).fit(m.predict(va[completo]), va.atrasou)
    p = cal.predict(m.predict(te[completo]))
    bruto = m.predict(te[completo])
    r = {"modelo": medir(te.atrasou, bruto), "so_agenda": medir(te.atrasou, ma.predict(te[agenda])),
         "historico_rota": medir(te.atrasou, te.h_rota_cia.fillna(te.h_cia).fillna(tr.atrasou.mean())),
         "atraso_no_aeroporto": medir(te.atrasou, te.part_origem_3h_tarde.fillna(0)),
         "brier": float(brier_score_loss(te.atrasou, p)), "brier_base": float(brier_score_loss(te.atrasou, np.full(len(te), tr.atrasou.mean()))),
         "arvores": m.best_iteration}
    print(json.dumps(r, indent=1))

    # Curva: avisando x% dos voos, quantos atrasos o aviso alcanca?
    curva = {}
    for nome, s in {"modelo": bruto, "agenda": ma.predict(te[agenda]), "historico": te.h_rota_cia.fillna(te.h_cia).fillna(tr.atrasou.mean()).values}.items():
        y = te.atrasou.values[np.argsort(-s, kind="stable")].cumsum() / te.atrasou.sum()
        curva[nome] = [0.0] + [round(float(y[int(np.ceil(x / 100 * len(y))) - 1]), 4) for x in range(2, 101, 2)]
    faixa = pd.cut(p, [0, .03, .06, .1, .15, .2, .3, .4, .5, .6, 1])
    calib = [[round(float(g.p.mean()), 4), round(float(g.y.mean()), 4), len(g)]
             for _, g in pd.DataFrame({"p": p, "y": te.atrasou.values}).groupby(faixa, observed=True) if len(g) > 200]

    # Producao simulada: parado desde jun/2025 ou retreinado a cada trimestre com o que ja se sabia.
    meses, vida = pd.period_range(TESTE, te.partida_prevista.max(), freq="M"), []
    for mes in meses:
        x = d[d.partida_prevista.dt.to_period("M") == mes]
        ini = mes.to_timestamp()
        if mes.month % 3 == 1:
            # Folga de dois dias: voos da virada do mes ainda nao tinham pousado.
            tm = d[d.partida_prevista < ini - pd.Timedelta(days=2)]
            novo = lgb.train(PARAMS, lgb.Dataset(tm[completo], tm.atrasou, categorical_feature=A.CATEGORICAS), m.best_iteration)
            del tm
        mud = {c: psi(tr[c], x[c]) for c in completo if c not in A.CATEGORICAS + ["mes_ano"]}
        pior = max(mud, key=mud.get)
        vida.append({"mes": str(mes), "base": float(x.atrasou.mean()), "parado": medir(x.atrasou, m.predict(x[completo])),
                     "retreinado": medir(x.atrasou, novo.predict(x[completo])), "psi": mud[pior], "psi_var": pior,
                     "previsto": float(cal.predict(m.predict(x[completo])).mean())})
        v = vida[-1]
        print(mes, round(v["base"], 3), "previsto", round(v["previsto"], 3), "parado", round(v["parado"]["auc"], 3), "retreinado", round(v["retreinado"]["auc"], 3), pior, round(mud[pior], 3), flush=True)

    imp = pd.Series(m.feature_importance("gain"), completo).sort_values(ascending=False)
    print((100 * imp / imp.sum()).round(1).head(12).to_string())
    saida = RAIZ / "modelo"; saida.mkdir(exist_ok=True)
    m.save_model(str(saida / "modelo.txt"), num_iteration=m.best_iteration)
    with open(saida / "apoio.pkl", "wb") as f:
        pickle.dump({"calibrador": cal, "categorias": {c: list(d[c].cat.categories) for c in A.CATEGORICAS}}, f)
    te.assign(p=p)[["id", "cia", "origem", "destino", "partida_prevista", "hora", "atrasou", "atraso_chegada", "p"]].to_parquet(RAIZ / "data/teste.parquet")
    (saida / "avaliacao.json").write_text(json.dumps({**r, "curva": curva, "calibracao": calib, "vida": vida,
        "importancia": (imp / imp.sum()).round(4).to_dict(), "treino": len(tr), "ajuste": len(va)}, indent=1))
