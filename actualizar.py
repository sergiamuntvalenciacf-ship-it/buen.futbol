import os
import json
import time
import requests
from datetime import datetime

API_KEY = os.environ.get("FOOTBALL_API_KEY")
HEADERS = {"x-apisports-key": API_KEY}
BASE_URL = "https://v3.football.api-sports.io"
LIGA_ID = 140  # Primera División España

def pedir_api(endpoint, params=None):
    try:
        r = requests.get(f"{BASE_URL}/{endpoint}", headers=HEADERS, params=params, timeout=20)
        return r.json()
    except Exception as e:
        print(f"Error en {endpoint}: {e}")
        return {}

def main():
    datos_previos = {}
    if os.path.exists("datos.json"):
        try:
            with open("datos.json", "r", encoding="utf-8") as f:
                datos_previos = json.load(f)
        except Exception:
            datos_previos = {}

    resp_liga = pedir_api("leagues", {"id": LIGA_ID})
    temporadas = resp_liga.get("response", [{}])[0].get("seasons", [])
    temporada = None
    for s in temporadas:
        if s.get("current"):
            temporada = s.get("year")
            break
    if not temporada and temporadas:
        temporada = temporadas[-1].get("year")

    resp_clasif = pedir_api("standings", {"league": LIGA_ID, "season": temporada})
    clasificacion = []
    try:
        clasificacion = resp_clasif["response"][0]["league"]["standings"][0]
    except (IndexError, KeyError):
        clasificacion = datos_previos.get("clasificacion", [])

    resp_partidos = pedir_api("fixtures", {"league": LIGA_ID, "season": temporada})
    partidos = resp_partidos.get("response", []) or datos_previos.get("partidos", [])

    clubes_info = datos_previos.get("clubes", {})
    equipos_lista = [fila["team"] for fila in clasificacion] if clasificacion else []

    pendientes = [eq for eq in equipos_lista if str(eq["id"]) not in clubes_info]
    if not pendientes and equipos_lista:
        ordenados = sorted(
            equipos_lista,
            key=lambda eq: clubes_info.get(str(eq["id"]), {}).get("actualizado", "")
        )
        pendientes = ordenados[:5]
    else:
        pendientes = pendientes[:5]

    for eq in pendientes:
        eq_id = str(eq["id"])
        resp_fx_club = pedir_api("fixtures", {"team": eq_id, "season": temporada})
        partidos_club = resp_fx_club.get("response", [])

        jugadores = []
        for pagina in [1, 2]:
            resp_jug = pedir_api("players", {"team": eq_id, "season": temporada, "page": pagina})
            for item in resp_jug.get("response", []):
                p = item.get("player", {})
                stats_list = item.get("statistics", [])
                jugadores.append({
                    "id": p.get("id"),
                    "nombre": p.get("name"),
                    "edad": p.get("age"),
                    "nacionalidad": p.get("nationality"),
                    "foto": p.get("photo"),
                    "estadisticas_competiciones": [
                        {
                            "competicion": st.get("league", {}).get("name"),
                            "pais": st.get("league", {}).get("country"),
                            "posicion": st.get("games", {}).get("position"),
                            "apariciones": st.get("games", {}).get("appearences") or 0,
                            "titularidades": st.get("games", {}).get("lineups") or 0,
                            "minutos": st.get("games", {}).get("minutes") or 0,
                            "valoracion": st.get("games", {}).get("rating"),
                            "goles": st.get("goals", {}).get("total") or 0,
                            "asistencias": st.get("goals", {}).get("assists") or 0,
                            "amarillas": st.get("cards", {}).get("yellow") or 0,
                            "rojas": st.get("cards", {}).get("red") or 0
                        }
                        for st in stats_list
                    ]
                })
            total_paginas = resp_jug.get("paging", {}).get("total", 1)
            if pagina >= total_paginas:
                break
            time.sleep(1)

        clubes_info[eq_id] = {
            "id": eq["id"],
            "nombre": eq["name"],
            "escudo": eq["logo"],
            "actualizado": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
            "partidos_todas_competiciones": partidos_club,
            "plantilla": jugadores
        }
        time.sleep(1)

    resultado = {
        "marca": "buen.futbol",
        "ultima_actualizacion": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "temporada": temporada,
        "clasificacion": clasificacion,
        "partidos": partidos,
        "clubes": clubes_info
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print(f"buen.futbol actualizado. Temporada: {temporada}. Clubes cargados: {len(clubes_info)}/20.")

if __name__ == "__main__":
    main()
