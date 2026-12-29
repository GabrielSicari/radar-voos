# Flight radar

[Versão em português](README.md) | [Live dashboard](https://gabrielsicari.github.io/#en/voos)

![Project dashboard](docs/painel_en.png)

Which domestic flights in Brazil will arrive 30 minutes late or more? The model answers **3 hours before departure**, in time to warn passengers and rearrange connections. The data comes from flight records published by ANAC, the Brazilian civil aviation agency, from January 2023 to October 2026.

**Start with the notebook:** [`radar_voos.ipynb`](radar_voos.ipynb) tells the project step by step, with charts and hypotheses (in Portuguese).

## Results in 2026, a year the model never saw

Flagging the 10% of flights with the highest risk catches **29% of all delays**.

| Among the 10% with the highest risk | Actually late |
|---|---|
| Full model | 24% |
| Without live state | 19% |
| Route history alone | 15% |
| Random pick | 8% |

The test covers 650 thousand flights. AUC is 0.706, against 0.604 for route history.

## The main concern: not seeing the future

The most common mistake in this kind of project is using, without noticing, something that only became known later. Here:

- **Each event enters when it became known.** A late departure only counts after the aircraft took off.
- **History stops two days before**, because overnight flights may still be in the air.
- **One test alters a flight's entire future** and checks that its features do not change. Another redoes the calculation by brute force.
- **Training and the API use the same function**, so there are never two versions of the same calculation.

## How it works

```mermaid
flowchart LR
  A[ANAC<br>46 monthly files] --> B[DuckDB<br>cleaning]
  B --> C[Events accumulated<br>over time]
  C --> D[Features 3h before<br>2.9 million flights]
  D --> E[LightGBM<br>and calibration]
  E --> F[Test on 2026]
  E --> G[API]
  C --> G
  F --> H[Monitoring<br>and dashboard]
```

| Step | File |
|---|---|
| Download, refetching corrected months | `src/baixar.py` |
| Cleaning and definition of delay | `src/base.py` |
| Features at decision time | `src/atributos.py`, `src/montar.py` |
| Training, calibration, test and production simulation | `src/treinar.py` |
| API | `src/api.py` |

## In production

The model frozen in 2025 was compared with one retrained every quarter, month by month in 2026. The average difference was small: AUC of 0.701 against 0.707. Retraining helps little, so once a quarter is enough.

## Limits

- **It is for prioritizing, not for certainty.** Even among flagged flights, 76% arrive on time.
- At the highest risks the model overstates: where it predicted 72%, the real figure was 64%.
- The data has neither the weather forecast nor each aircraft's sequence of flights.
- Cancelled flights are left out. The model does not predict cancellations.
- The API depends on an up-to-date event base. When it has no data for the requested date, it refuses.

## What went wrong

Building features for every flight at once ran out of memory on an 8 GB machine. They are now built month by month.

## Run it

```bash
pip install -r requirements.txt
make tudo      # downloads about 1.2 GB; takes around 30 minutes
make api
make testes
```

## Source and authorship

Data: [Active Regular Flights (VRA)](https://siros.anac.gov.br/siros/registros/diversos/vra/), ANAC. Project by Gabriel Sicari, built with AI assistance (Claude) for writing code.
