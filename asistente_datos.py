"""Convierte resultados de lectura existentes en evidencia comprobable para el asistente."""

# Convierte agregados de la API en hechos identificados para Gemini. Recibe funciones de consulta controladas y devuelve Contexto; no accede directamente a la base.

from dataclasses import dataclass, field

from fastapi import HTTPException
from pydantic import BaseModel


# Representa un indicador autorizado, su valor, su ID y la frase que puede mostrarse al usuario.
class Dato(BaseModel):
    id: str
    indicador: str
    valor: int | float | str
    observacion: str


# Agrupa evidencias y limitaciones de un corte DENUE identificado.
@dataclass
class Contexto:
    corte_id: int
    periodo: str
    datos: list[Dato] = field(default_factory=list)
    limitaciones: list[str] = field(default_factory=list)

    def agregar(self, indicador, valor, observacion):
        """Añade una evidencia a la lista y asigna un ID secuencial dentro del contexto."""
        self.datos.append(Dato(id=f"D{len(self.datos) + 1}", indicador=indicador,
                               valor=valor, observacion=observacion))


def perfil_en(contexto, perfil, referencias):
    """Transforma totales, cuotas y brechas estatales del perfil en hechos identificados."""
    nombre = perfil["municipio"]["nombre"][:100]
    total = perfil["total_establecimientos"]
    contexto.agregar(f"Unidades registradas en {nombre}", total,
                     f"{nombre} suma {total} unidades económicas registradas.")
    for fila in perfil["actividades"]:
        actividad = fila["descripcion"][:120]
        cantidad, porcentaje = fila["cantidad"], fila["porcentaje"]
        etiqueta = f"{nombre} · {actividad} (SCIAN {fila['codigo_scian']})"
        contexto.agregar(f"Cantidad · {etiqueta}", cantidad,
                         f"{actividad} registra {cantidad} unidades en {nombre}.")
        contexto.agregar(f"Participación municipal (%) · {etiqueta}", porcentaje,
                         f"{actividad} representa {porcentaje}% de las unidades de {nombre}.")
        referencia = referencias.get(fila["codigo_scian"])
        if referencia is not None:
            brecha = round(porcentaje - referencia, 4)
            contexto.agregar(f"Brecha frente a Puebla (puntos porcentuales) · {etiqueta}", brecha,
                             f"La participación de {actividad} en {nombre} difiere de la estatal en {brecha:+g} puntos porcentuales.")


def filas_giros(contexto, filas):
    """Convierte cantidades y porcentajes municipales en afirmaciones verificables."""
    for fila in filas:
        nombre = fila["municipio"][:100]
        cantidad, porcentaje = fila["cantidad"], fila["porcentaje"]
        contexto.agregar(f"Unidades en los giros seleccionados · {nombre}", cantidad,
                         f"{nombre} registra {cantidad} unidades de los giros consultados.")
        contexto.agregar(f"Participación municipal de los giros (%) · {nombre}", porcentaje,
                         f"Los giros consultados representan {porcentaje}% de las unidades de {nombre}.")


def kmeans_en(contexto, datos, consulta):
    """Prioriza el grupo o subgrupo solicitado y describe sectores representativos; devuelve 404 si la selección no existe."""
    grupos = datos["grupos"]
    if consulta.grupo is not None:
        seleccion = next((g for g in grupos if g["grupo"] == consulta.grupo), None)
        if seleccion is None:
            raise HTTPException(404, "El grupo solicitado no existe en este corte.")
        grupos = [seleccion, *(g for g in grupos if g is not seleccion)]
    contexto.agregar("Municipios clasificados", datos["total_municipios"],
                     f"El modelo asignó {datos['total_municipios']} municipios.")
    modelo = datos.get("modelo", {})
    if modelo.get("silhouette_score") is not None:
        score = modelo["silhouette_score"]
        contexto.agregar("Silhouette del modelo general", score,
                         f"El modelo general tiene un coeficiente Silhouette de {score}, una medida de separación entre grupos.")
    for grupo in grupos[:10]:
        etiqueta = f"Grupo {grupo['grupo']}"
        if consulta.grupo == grupo["grupo"] and consulta.subgrupo is not None:
            sub = next((s for s in grupo["subgrupos"] if s["subgrupo"] == consulta.subgrupo), None)
            if sub is None:
                raise HTTPException(404, "El subgrupo solicitado no existe en este corte.")
            grupo, etiqueta = sub, f"Subgrupo {consulta.grupo}.{consulta.subgrupo}"
        total = grupo["cantidad_municipios"]
        contexto.agregar(f"Municipios · {etiqueta}", total, f"{etiqueta} reúne {total} municipios.")
        for sector in grupo["sectores"][:3]:
            nombre, cuota = sector["nombre"][:120], sector["porcentaje_promedio"]
            contexto.agregar(f"Participación promedio (%) · {etiqueta} · {nombre}", cuota,
                             f"En {etiqueta}, {nombre} tiene una participación promedio de {cuota}%.")
    contexto.limitaciones.append("K-Means agrupa por composición económica. La pertenencia a un grupo no implica cercanía geográfica ni potencial comercial equivalente.")


def recuperar(consulta, *, perfil, comparar_giros, similares, segmentacion, participaciones_estatales):
    """Selecciona un lector autorizado, fija el corte para las comparaciones y devuelve un contexto acotado sin registros individuales."""
    tipo = consulta.tipo
    if tipo in {"perfil", "comparacion"}:
        origen = perfil(consulta.municipio, consulta.corte_id, min(consulta.limite, 6))
    elif tipo in {"nichos", "competencia"}:
        origen = comparar_giros(",".join(sorted(set(consulta.giros))), consulta.corte_id, consulta.orden)
    elif tipo == "similares":
        origen = similares(consulta.municipio, consulta.giros[0], consulta.corte_id, consulta.nivel)
    else:
        origen = segmentacion(consulta.corte_id)

    contexto = Contexto(origen["corte"]["id"], origen["corte"]["periodo"])
    if tipo in {"perfil", "comparacion"}:
        referencias = participaciones_estatales(contexto.corte_id, [f["codigo_scian"] for f in origen["actividades"]]) if tipo == "perfil" else {}
        perfil_en(contexto, origen, referencias)
        if tipo == "comparacion":
            destino = perfil(consulta.municipio_comparar, contexto.corte_id, min(consulta.limite, 6))
            perfil_en(contexto, destino, {})
            comunes = {a["codigo_scian"]: a for a in destino["actividades"]}
            for fila in origen["actividades"]:
                if fila["codigo_scian"] in comunes:
                    brecha = round(fila["porcentaje"] - comunes[fila["codigo_scian"]]["porcentaje"], 4)
                    actividad = fila["descripcion"][:120]
                    par = f"{origen['municipio']['nombre']} menos {destino['municipio']['nombre']}"
                    contexto.agregar(f"Brecha (puntos porcentuales) · {actividad} · {par}", brecha,
                                     f"La diferencia en participación de {actividad} es {brecha:+g} puntos porcentuales ({par}).")
        contexto.limitaciones.append("El contexto incluye hasta seis actividades predominantes por municipio. Una diferencia de participación describe la mezcla económica y por sí sola no demuestra una ventaja comercial.")
    elif tipo in {"nichos", "competencia", "similares"}:
        filas = origen["municipios"]
        presentes = sum(f["cantidad"] > 0 for f in filas)
        contexto.agregar("Municipios con unidades registradas", presentes,
                         f"{presentes} de {len(filas)} municipios del universo consultado registran unidades de los giros.")
        contexto.agregar("Unidades registradas en el universo consultado", sum(f["cantidad"] for f in filas),
                         f"Los giros consultados suman {sum(f['cantidad'] for f in filas)} unidades en ese universo.")
        if tipo == "similares":
            referencia = origen["referencia"]
            nombre = referencia["nombre"]
            cantidad, porcentaje = referencia["cantidad"], referencia["porcentaje"]
            contexto.agregar("Municipio de referencia", nombre, f"El municipio de referencia es {nombre}.")
            contexto.agregar("Giro SCIAN consultado", consulta.giros[0], f"La consulta usa el giro SCIAN {consulta.giros[0]}.")
            contexto.agregar(f"Establecimientos del giro en {nombre}", cantidad,
                             f"{nombre} registra {cantidad} establecimientos del giro.")
            contexto.agregar(f"Participación municipal del giro (%) · {nombre}", porcentaje,
                             f"El giro representa {porcentaje}% de las unidades registradas en {nombre}.")
            contexto.agregar("Municipios comparables", len(filas),
                             f"El nivel aplicado contiene {len(filas)} municipios comparables, excluyendo a {nombre}.")
            sin_actividad = len(filas) - presentes
            contexto.agregar("Comparables sin actividad registrada", sin_actividad,
                             f"{sin_actividad} municipios comparables tienen cero establecimientos registrados del giro.")
            filtro = consulta.filtro_actividad
            etiquetas = {"con_actividad": "Con actividad", "todos": "Todos", "sin_actividad": "Sin actividad"}
            contexto.agregar("Filtro aplicado", etiquetas[filtro], f"Se aplicó el filtro {etiquetas[filtro]}.")
            if filtro != "todos":
                filas = [fila for fila in filas if (fila["cantidad"] > 0) == (filtro == "con_actividad")]
            contexto.agregar("Municipios que cumplen el filtro", len(filas),
                             f"{len(filas)} municipios cumplen el filtro aplicado.")
            contexto.agregar("Nivel de similitud aplicado", origen["nivel_aplicado"],
                             f"La consulta usa el nivel {origen['nivel_aplicado']} del modelo.")
            contexto.agregar("Grupo K-Means de referencia", origen["grupo"],
                             f"El municipio de referencia pertenece al grupo {origen['grupo']}.")
            if origen["subgrupo"] is not None:
                contexto.agregar("Subgrupo K-Means de referencia", origen["subgrupo"],
                                 f"Se aplicó el subgrupo {origen['grupo']}.{origen['subgrupo']}.")
            if origen["nota_nivel"]:
                contexto.limitaciones.append(origen["nota_nivel"])
        por_cantidad = sorted(filas, key=lambda f: (-f["cantidad"], f["clave"]))
        por_porcentaje = sorted(filas, key=lambda f: (-f["porcentaje"], -f["cantidad"], f["clave"]))
        seleccion = {f["clave"]: f for f in [*por_cantidad[:6], *por_porcentaje[:6]]}
        if tipo == "similares" and consulta.filtro_actividad == "todos":
            seleccion.update({f["clave"]: f for f in [f for f in filas if f["cantidad"] == 0][:6]})
        filas_giros(contexto, seleccion.values())
        contexto.limitaciones.append("El detalle muestra una selección de los municipios que cumplen el filtro, si corresponde. El DENUE no mide intensidad competitiva ni revela la causa de una ausencia de registros.")
    else:
        kmeans_en(contexto, origen, consulta)
    return contexto
