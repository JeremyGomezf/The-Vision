# Cómo empezar (Jeremy, Adrian, Donovan)

## 1. Una sola vez
    git clone https://github.com/JeremyGomezf/The-Vision.git
    cd The-Vision

## 2. Entra a tu rama
    git fetch
    git switch jeremy/streaming        (Jeremy)
    git switch adrian/indice-sqlite    (Adrian)
    git switch donovan/evaluacion      (Donovan)

## 3. Abre tu agente (Claude Code, Goose u otro) en esta carpeta y pega esto, cambiando TU_NOMBRE

    Soy TU_NOMBRE. Lee AGENTS.md, docs/TAREAS.md y docs/ARQUITECTURA.md.
    Dime cuál es mi tarea y propón un plan corto con los archivos que vas a tocar
    y cómo lo probaremos. No escribas código hasta que yo apruebe el plan.

## 4. Al terminar
    python -m unittest discover -s tests -v
    git add .
    git commit -m "describe lo que hiciste"
    git push

Después abre un pull request en GitHub y pide a otro integrante que lo revise.
