"""API: probabilidade de um voo chegar com 30 minutos ou mais de atraso, 3 horas antes da partida.

Usa a mesma funcao de atributos do treino, sobre a mesma base de eventos. Rodar:
    uvicorn api:app --app-dir src
"""
import os
import pickle
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

import duckdb
import lightgbm as lgb
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

import atributos as A
from base import RAIZ

BANCO = os.environ.get("VOOS_DB", str(RAIZ / "data/voos.duckdb"))
MODELO = os.environ.get("VOOS_MODELO", str(RAIZ / "modelo"))
s = {}


@asynccontextmanager
async def vida(app: FastAPI):
    s["modelo"] = lgb.Booster(model_file=f"{MODELO}/modelo.txt")
    with open(f"{MODELO}/apoio.pkl", "rb") as f:  # arquivo gerado por treinar.py; nunca carregar de terceiros
        s.update(pickle.load(f))
    s["con"] = duckdb.connect(BANCO, read_only=True)
    s["fim"] = s["con"].sql("select max(partida_real) from voos").fetchall()[0][0]
    yield
    s["con"].close()


app = FastAPI(title="Radar de voos", lifespan=vida)


class Voo(BaseModel):
    cia: str = Field(examples=["GLO"], min_length=3, max_length=3)
    voo: str = Field(examples=["1234"])
    origem: str = Field(examples=["SBSP"], min_length=4, max_length=4)
    destino: str = Field(examples=["SBRJ"], min_length=4, max_length=4)
    equipamento: str = Field(examples=["B738"])
    assentos: int = Field(gt=0, le=600)
    partida_prevista: datetime
    chegada_prevista: datetime


@app.get("/saude")
def saude():
    return {"ok": True, "dados_ate": s["fim"], "arvores": s["modelo"].num_trees()}


@app.post("/previsao")
def previsao(v: Voo):
    if v.chegada_prevista <= v.partida_prevista:
        raise HTTPException(422, "a chegada prevista precisa ser depois da partida")
    corte = v.partida_prevista - timedelta(hours=A.ANTECEDENCIA)
    # Sem eventos recentes, os atributos do momento sairiam zerados e a resposta pareceria normal.
    if corte > s["fim"] + timedelta(hours=1):
        raise HTTPException(409, f"os dados vão até {s['fim']:%d/%m/%Y %H:%M}; não dá para prever depois disso")
    con = s["con"].cursor()
    con.register("pedido", pd.DataFrame([{"id": 0, **v.model_dump()}]))
    x = A.calcular(con, "pedido")
    novos = [c for c in A.CATEGORICAS if x[c].iloc[0] not in s["categorias"][c]]
    for c in A.CATEGORICAS:
        x[c] = pd.Categorical(x[c].where(~x[c].isin([x[c].iloc[0]] if c in novos else [])), categories=s["categorias"][c])
    p = float(s["calibrador"].predict(s["modelo"].predict(x[A.colunas_modelo()]))[0])
    return {"probabilidade": round(p, 3), "decidido_em": corte, "voos_parados_na_origem": int(x.parados_origem.iloc[0]),
            "nunca_vistos_no_treino": novos}
