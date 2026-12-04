"""Prueba de solo lectura para evitar solapamientos en la paginación DENUE.

Consulta una clase SCIAN completa EN UNA SOLA PETICIÓN y compara el resultado
contra Cuantificar, sin escribir en PostgreSQL ni S3.

Uso:
  python probar_clase_sin_paginacion.py --municipio 21154 --clase 461110

Requiere importar_denue.py (versión corregida) y .env en la misma carpeta.
"""

# Diagnóstico de una clase SCIAN. Consulta Cuantificar y un bloque completo del municipio, valida IDs y muestra resultados sin persistir establecimientos.
import argparse
import re
import importar_denue as denue


def comprobar(municipio: str, clase: str):
    """Compara Cuantificar con una petición completa de la clase y verifica los IDs sin importar datos."""
    if not re.fullmatch(r"21\d{3}", municipio):
        raise ValueError("Municipio inválido: se esperan cinco dígitos, iniciando con 21")
    if not re.fullmatch(r"\d{6}", clase):
        raise ValueError("Clase SCIAN inválida: se esperan seis dígitos")
    if not denue.TOKEN:
        raise ValueError("Falta DENUE_TOKEN en .env")

    sesion = denue.sesion_http()
    # La API debe devolver un único total para la combinación exacta.
    filas = denue.api(sesion, "Cuantificar", clase, municipio, "0")
    validas = [
        f for f in filas
        if isinstance(f, dict)
        and str(f.get("AE", "")).strip() == clase
        and str(f.get("AG", "")).strip() == municipio
    ]
    if len(validas) != 1 or not str(validas[0].get("Total", "")).strip().isdigit():
        raise ValueError("Cuantificar no entregó un total único para la clase y el municipio")
    esperado = int(validas[0]["Total"])
    print(f"Municipio: {municipio} | Clase: {clase} | Total oficial: {esperado}", flush=True)
    if esperado == 0:
        print("La clase no tiene establecimientos en este municipio.")
        return
    if esperado > 10000:
        raise ValueError("Demasiados registros para esta prueba; dividir primero por localidad")

    print(f"Solicitando rangos 1-{esperado} EN UNA SOLA petición...", flush=True)
    datos = denue.api(
        sesion, "BuscarAreaAct", "21", municipio[2:],
        "0", "0", "0", "0", "0", "0", clase,
        "0", "1", str(esperado), "0"
    )

    ids = set()
    repetidos = set()
    fuera = 0
    for registro in datos:
        if not isinstance(registro, dict):
            raise ValueError("La API devolvió un registro distinto de un objeto JSON")
        identificador = str(registro.get("Id") or "").strip()
        codigo = str(registro.get("CLASE_ACTIVIDAD_ID") or "").strip()
        area = str(registro.get("AreaGeo") or "").strip()
        if not identificador or not re.fullmatch(r"\d{6}", codigo):
            raise ValueError("Registro sin ID o con código SCIAN inválido")
        if codigo != clase or not area.startswith(municipio):
            fuera += 1
        if identificador in ids:
            repetidos.add(identificador)
        ids.add(identificador)

    print(f"Registros recibidos: {len(datos)}")
    print(f"IDs únicos: {len(ids)}")
    print(f"IDs repetidos: {len(repetidos)}")
    print(f"Registros fuera del filtro: {fuera}")

    if len(datos) == esperado and len(ids) == esperado and not repetidos and fuera == 0:
        print("PRUEBA EXITOSA: una petición recuperó la clase completa sin duplicados.")
        print("No se modificó PostgreSQL ni S3.")
    else:
        print("PRUEBA NO SUPERADA: NO usar esta respuesta como datos completos.")
        print("La siguiente opción es subdividir por localidad/AGEB o por estrato.")
        print("No se modificó PostgreSQL ni S3.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--municipio", default="21154")
    parser.add_argument("--clase", default="461110")
    args = parser.parse_args()
    try:
        comprobar(args.municipio, args.clase)
    except Exception as exc:
        mensaje = str(exc)
        if denue.TOKEN:
            mensaje = mensaje.replace(denue.TOKEN, "[OCULTO]")
        print("ERROR:", type(exc).__name__, mensaje[:350])
        raise SystemExit(1)
