.PHONY: tudo dados atributos modelo painel api testes
tudo: dados atributos modelo painel
dados:
	python src/baixar.py 2023-01 2026-10
atributos:
	python src/montar.py
modelo:
	python src/treinar.py
painel:
	python src/exportar.py
api:
	uvicorn api:app --app-dir src
testes:
	pytest -q
