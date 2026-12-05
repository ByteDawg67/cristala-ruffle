@echo off
title Puente de Cristala
cd /d "%~dp0"

set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY (
  echo No encuentro Python. Instalalo desde https://www.python.org/downloads/
  echo marcando "Add python.exe to PATH" y vuelve a abrir este archivo.
  pause
  exit /b 1
)

%PY% puente\puente_cristala.py %*
pause
