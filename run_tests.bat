@echo off
if not exist .venv (
    py -3.11 -m venv .venv || py -3.12 -m venv .venv
)
call .venv\Scripts\activate
pip install -q -r requirements-dev.txt
pytest -v
