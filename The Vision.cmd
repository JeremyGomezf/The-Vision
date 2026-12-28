@echo off
rem Abre The Vision con doble clic.
rem Para usar otros modelos en esta PC, crea mi-pc.cmd con lineas como: set VISION_GENERAL=otro-modelo
cd /d "%~dp0"
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul || (
  echo Instala Python 3.10 o superior desde python.org y vuelve a abrir este archivo.
  pause
  exit /b 1
)
if exist mi-pc.cmd call .\mi-pc.cmd
start "" pythonw -m vision.app
