"""Interfaz de consola."""
from . import agente, buscador, config, herramientas, motor, programador, router
from .memoria import Memoria
from .ollama import ErrorModelo
from .rag import Indice

AYUDA = """Comandos:
  /agente <tarea>   deja que use archivos de la carpeta 'trabajo' (pide permiso)
  /programar <archivo.py> <pedido>   tres modelos crean el programa
  /indexar          lee la carpeta 'documentos'
  /recordar <dato>  guarda una nota permanente
  /olvidar          borra historial, notas y lo que buscó en internet
  /ayuda            muestra esto
  /salir"""


de_una_vez = False  # si aprobó todos los cambios de la tarea en curso


def aprobar(nombre, argumentos):
    global de_una_vez
    if herramientas.ya_aprobado(nombre, de_una_vez):
        return True
    print(f"\n  El agente quiere usar '{nombre}':")
    for clave, valor in argumentos.items():
        print(f"    {clave}: {valor}")
    para_todo = nombre in herramientas.DE_LA_TAREA
    respuesta = input(f"  ¿Permitir? (s/n{', t: sí a toda la tarea' * para_todo}) ").strip().lower()
    toda = para_todo and respuesta == "t"
    de_una_vez = de_una_vez or toda
    return respuesta == "s" or toda


def mostrar(pedazo):
    print(pedazo, end="", flush=True)


def turno(texto, memoria, indice):
    con_herramientas = texto.startswith("/agente ")
    pregunta = texto.removeprefix("/agente ")
    tipo = router.elegir(pregunta)
    modelo = config.MODELOS[tipo]
    sistema = agente.contexto(memoria.notas(), indice.buscar(pregunta))
    print("pensando...")
    respuesta = agente.responder(modelo, pregunta, memoria.recientes(), sistema, aprobar, con_herramientas, mostrar)
    print()
    memoria.guardar("user", pregunta)
    memoria.guardar("assistant", respuesta)


def main():
    global de_una_vez
    config.DOCUMENTOS.mkdir(exist_ok=True)
    config.TRABAJO.mkdir(exist_ok=True)
    if (hay := motor.instalados()) and not motor.elegir(hay):  # si falta un modelo, usa otro de los que hay
        motor.hacer_propio()
    memoria, indice = Memoria(), Indice()
    print("Vision en tu PC. Escribe /ayuda para ver los comandos.")
    while True:
        try:
            texto = input("\ntu> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not texto:
            continue
        if texto == "/salir":
            break
        de_una_vez = False
        try:
            if texto == "/ayuda":
                print(AYUDA)
            elif texto == "/indexar":
                print(f"Listo: {indice.indexar()} fragmentos")
            elif texto.startswith("/programar "):
                partes = texto.split(maxsplit=2)
                if len(partes) == 3 and partes[1].endswith(".py"):
                    print(programador.crear(partes[1], partes[2], aprobar))
                else:
                    print("Uso: /programar archivo.py lo que quieres que haga")
            elif texto.startswith("/recordar "):
                memoria.anotar(texto.removeprefix("/recordar "))
                print("Anotado.")
            elif texto == "/olvidar":
                memoria.olvidar()
                buscador.olvidar()
                print("Borré el historial, tus notas y lo que busqué en internet.")
            elif texto.startswith("/") and not texto.startswith("/agente "):
                print("No conozco ese comando. Usa /ayuda.")
            else:
                turno(texto, memoria, indice)
        except ErrorModelo as error:
            print(error)
    memoria.cerrar()
