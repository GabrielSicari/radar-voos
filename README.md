# Radar de voos

[English version](README.en.md) | [Painel no ar](https://gabrielsicari.github.io/#pt/voos)

![Painel do projeto](docs/painel_pt.png)

Quais voos domésticos vão chegar com 30 minutos ou mais de atraso? O modelo responde **3 horas antes da partida**, a tempo de avisar passageiros e remanejar conexões. Os dados são os registros de voos da ANAC, de janeiro de 2023 a outubro de 2026.

**Comece pelo notebook:** [`radar_voos.ipynb`](radar_voos.ipynb) conta o projeto etapa por etapa, com gráficos e hipóteses.

## Resultado em 2026, ano que o modelo não viu

Avisar sobre os 10% de voos com maior risco alcança **29% de todos os atrasos**.

| Entre os 10% de maior risco | Atrasaram de fato |
|---|---|
| Modelo completo | 24% |
| Sem o que acontece no momento | 19% |
| Só o histórico da rota | 15% |
| Sorteio | 8% |

São 650 mil voos de teste. A AUC é 0,706, contra 0,604 do histórico da rota.

## O cuidado principal: não ver o futuro

O erro mais comum neste tipo de projeto é usar, sem perceber, algo que só se soube depois. Aqui:

- **Cada evento entra na hora em que ficou conhecido.** Uma partida atrasada só conta depois que o avião decolou.
- **O histórico para dois dias antes**, porque voos da virada da noite ainda podem estar no ar.
- **Um teste altera todo o futuro de um voo** e confere que os atributos dele não mudam. Outro refaz a conta na força bruta.
- **Treino e API usam a mesma função**, então não há duas versões da mesma conta.

## Como funciona

```mermaid
flowchart LR
  A[ANAC<br>46 arquivos mensais] --> B[DuckDB<br>limpeza]
  B --> C[Eventos acumulados<br>no tempo]
  C --> D[Atributos 3h antes<br>2,9 milhões de voos]
  D --> E[LightGBM<br>e calibração]
  E --> F[Teste em 2026]
  E --> G[API]
  C --> G
  F --> H[Monitoramento<br>e painel]
```

| Etapa | Arquivo |
|---|---|
| Download, com nova coleta de meses corrigidos | `src/baixar.py` |
| Limpeza e definição de atraso | `src/base.py` |
| Atributos no instante da decisão | `src/atributos.py`, `src/montar.py` |
| Treino, calibração, teste e simulação de produção | `src/treinar.py` |
| API | `src/api.py` |

## Em produção

O modelo parado em 2025 foi comparado com um retreinado a cada trimestre, mês a mês em 2026. A diferença média foi pequena: AUC de 0,701 contra 0,707. Retreinar ajuda pouco, então a cada trimestre já basta.

## Limites

- **Serve para priorizar, não para cravar.** Mesmo entre os voos avisados, 76% chegam no horário.
- Nos riscos mais altos o modelo exagera: onde previu 72%, o atraso real foi de 64%.
- Os dados não trazem previsão do tempo nem a sequência de voos de cada avião.
- Voos cancelados ficam de fora. O modelo não prevê cancelamento.
- A API depende da base de eventos atualizada. Quando não tem dados para a data pedida, ela recusa.

## O que deu errado

Montar os atributos de todos os voos de uma vez estourou a memória de uma máquina de 8 GB. A montagem passou a ser mês a mês.

## Rodar

```bash
pip install -r requirements.txt
make tudo      # baixa cerca de 1,2 GB; leva uns 30 minutos
make api
make testes
```

Exemplo de pedido:

```bash
curl -X POST localhost:8000/previsao -H 'content-type: application/json' -d '{
  "cia": "GLO", "voo": "1234", "origem": "SBSP", "destino": "SBRJ", "equipamento": "B738", "assentos": 186,
  "partida_prevista": "2026-10-15T18:30:00", "chegada_prevista": "2026-10-15T19:35:00"}'
# {"probabilidade":0.274,"decidido_em":"2026-10-15T15:30:00","voos_parados_na_origem":3,"nunca_vistos_no_treino":[]}
```

## Fonte e autoria

Dados: [Voo Regular Ativo (VRA)](https://siros.anac.gov.br/siros/registros/diversos/vra/), ANAC. Projeto de Gabriel Sicari, desenvolvido com apoio de IA (Claude) na escrita do código.
