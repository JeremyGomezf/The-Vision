@echo off
rem Para una PC sin tarjeta grafica, o con menos de 6 GB: The Vision con un modelo mas pequeno.
set VISION_GENERAL=gemma4:e2b
set VISION_OIDO=gemma4:e2b
call "%~dp0The Vision.cmd"
