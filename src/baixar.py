"""Baixa o VRA (Voo Regular Ativo), da ANAC: um CSV por mes, com horario previsto e real de cada voo.

Compara tamanho e data de alteracao com o servidor, porque a ANAC corrige meses antigos.
Uso: python src/baixar.py 2023-01 2026-10
"""
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

RAW = Path(__file__).resolve().parents[1] / "data/raw"
URL = "https://siros.anac.gov.br/siros/registros/diversos/vra/{a}/VRA_{a}_{m:02d}.csv"


def meses(ini: str, fim: str):
    a, m = map(int, ini.split("-"))
    while (a, m) <= tuple(map(int, fim.split("-"))):
        yield a, m
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


def baixar(a: int, m: int, manifesto: dict) -> str:
    url, destino, chave = URL.format(a=a, m=m), RAW / f"vra_{a}{m:02d}.csv", f"{a}-{m:02d}"
    for tentativa in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as r:
                remoto = {"tamanho": int(r.headers["Content-Length"]), "modificado": r.headers.get("Last-Modified")}
            if manifesto.get(chave) == remoto and destino.exists():
                return "sem mudança"
            parcial = destino.with_suffix(".parcial")
            with urllib.request.urlopen(url, timeout=120) as r, open(parcial, "wb") as f:
                while bloco := r.read(1 << 20):
                    f.write(bloco)
            if parcial.stat().st_size != remoto["tamanho"]:
                raise OSError("arquivo incompleto")
            parcial.replace(destino)
            manifesto[chave] = remoto
            return "baixado"
        except OSError as erro:
            print(chave, "falhou:", erro, flush=True)
            time.sleep(2 ** tentativa)
    raise RuntimeError(f"não consegui baixar {chave}")


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    arq = RAW / "manifesto.json"
    man = json.loads(arq.read_text()) if arq.exists() else {}
    trava = Lock()

    def um(am):
        r = baixar(*am, man)
        with trava:
            print(*am, r, flush=True)
            arq.write_text(json.dumps(man, indent=1, sort_keys=True))

    # Tres por vez: acelera sem sobrecarregar o servidor publico.
    with ThreadPoolExecutor(3) as fila:
        list(fila.map(um, meses(*sys.argv[1:3])))
