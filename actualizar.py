import os
import json
import time
import requests
from datetime import datetime, timezone

FD_KEY = os.environ.get("FOOTBALL_DATA_KEY")
HEADERS = {"X-Auth-Token": FD_KEY}
BASE_URL = "https://api.football-data.org/v4"

def pedir_fd(endpoint):
    try:
        r = requests.get(f"{BASE_URL}/{endpoint}", headers=HEADERS, timeout=20)
        if r.status_code == 200:
            return r.json()
        print(f"Aviso en {endpoint}: HTTP {r.status_code} - {r.text[:120]}")
        return {}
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

    # 1. Clasificación actual Primera División (PD)
    resp_clasif = pedir_fd("competitions/PD/standings")
    comp_info = resp_clasif.get("competition", {})
    season_info = resp_clasif.get("season", {})
    temporada = int(season_info.get("startDate", "2026")[:4]) if season_info.get("startDate") else 2026

    tabla_raw = []
    for st in resp_clasif.get("standings", []):
        if st.get("type") == "TOTAL":
            tabla_raw = st.get("table", [])
            break

    clasificacion = []
    for row in tabla_raw:
        t = row.get("team", {})
        clasificacion.append({
            "rank": row.get("position"),
            "points": row.get("points"),
            "goalsDiff": row.get("goalDifference"),
            "form": row.get("form") or "",
            "team": {
                "id": t.get("id"),
                "name": t.get("shortName") or t.get("name"),
                "fullName": t.get("name"),
                "logo": t.get("crest")
            },
            "all": {
                "played": row.get("playedGames"),
                "win": row.get("won"),
                "draw": row.get("draw"),
                "lose": row.get("lost"),
                "goals": {
                    "for": row.get("goalsFor"),
                    "against": row.get("goalsAgainst")
                }
            }
        })

    if not clasificacion:
        clasificacion = datos_previos.get("clasificacion", [])

    # 2. Todos los partidos de la temporada 2026/27 de Primera División
    resp_partidos = pedir_fd("competitions/PD/matches")
    matches_raw = resp_partidos.get("matches", [])

    mapa_estado = {
        "FINISHED": "FT",
        "IN_PLAY": "LIVE",
        "PAUSED": "HT",
        "TIMED": "NS",
        "SCHEDULED": "NS",
        "POSTPONED": "PST",
        "CANCELED": "CANC"
    }

    partidos = []
    for m in matches_raw:
        st_fd = m.get("status", "SCHEDULED")
        st_short = mapa_estado.get(st_fd, "NS")
        score_ft = m.get("score", {}).get("fullTime", {})
        home = m.get("homeTeam", {})
        away = m.get("awayTeam", {})
        jornada = m.get("matchday")

        partidos.append({
            "fixture": {
                "id": m.get("id"),
                "date": m.get("utcDate"),
                "status": {
                    "short": st_short,
                    "elapsed": 90 if st_short == "FT" else (45 if st_short == "HT" else (60 if st_short == "LIVE" else 0))
                }
            },
            "league": {
                "id": 140,
                "name": comp_info.get("name") or "Primera División",
                "logo": comp_info.get("emblem") or "https://crests.football-data.org/PD.png",
                "round": f"Regular Season - {jornada}" if jornada else "Liga"
            },
            "teams": {
                "home": {
                    "id": home.get("id"),
                    "name": home.get("shortName") or home.get("name"),
                    "logo": home.get("crest")
                },
                "away": {
                    "id": away.get("id"),
                    "name": away.get("shortName") or away.get("name"),
                    "logo": away.get("crest")
                }
            },
            "goals": {
                "home": score_ft.get("home"),
                "away": score_ft.get("away")
            }
        })

    if not partidos:
        partidos = datos_previos.get("partidos", [])

    # 3. Máximos goleadores / asistentes de la liga
    resp_scorers = pedir_fd("competitions/PD/scorers?limit=25")
    goleadores_liga = []
    for sc in resp_scorers.get("scorers", []):
        pl = sc.get("player", {})
        tm = sc.get("team", {})
        goleadores_liga.append({
            "id": pl.get("id"),
            "nombre": pl.get("name"),
            "club": tm.get("shortName") or tm.get("name"),
            "clubId": tm.get("id"),
            "escudo": tm.get("crest"),
            "partidos": sc.get("playedMatches") or 0,
            "goles": sc.get("goals") or 0,
            "asistencias": sc.get("assists") or 0,
            "penaltis": sc.get("penalties") or 0
        })

    # 4. Plantillas y calendario de clubes (rotación de 4 clubes por ciclo para respetar límite de 10 req/min)
    clubes_info = datos_previos.get("clubes", {})
    equipos_lista = [f["team"] for f in clasificacion]

    pendientes = [eq for eq in equipos_lista if str(eq["id"]) not in clubes_info]
    if not pendientes and equipos_lista:
        ordenados = sorted(
            equipos_lista,
            key=lambda eq: clubes_info.get(str(eq["id"]), {}).get("actualizado", "")
        )
        pendientes = ordenados[:4]
    else:
        pendientes = pendientes[:4]

    for eq in pendientes:
        eq_id = str(eq["id"])
        time.sleep(6.5)  # Respetar límite gratuito de 10 peticiones por minuto
        detalle_eq = pedir_fd(f"teams/{eq_id}")
        squad_raw = detalle_eq.get("squad", [])

        # Filtrar todos los partidos de este club en todas las competiciones disponibles
        time.sleep(6.5)
        fx_eq_resp = pedir_fd(f"teams/{eq_id}/matches?season={temporada}")
        partidos_club = []
        for m in fx_eq_resp.get("matches", []):
            st_short = mapa_estado.get(m.get("status", "SCHEDULED"), "NS")
            score_ft = m.get("score", {}).get("fullTime", {})
            h = m.get("homeTeam", {})
            a = m.get("awayTeam", {})
            comp = m.get("competition", {})
            partidos_club.append({
                "fixture": {
                    "id": m.get("id"),
                    "date": m.get("utcDate"),
                    "status": {"short": st_short, "elapsed": 90 if st_short == "FT" else 0}
                },
                "league": {
                    "name": comp.get("name") or "Competición",
                    "round": f"Jornada {m.get('matchday')}" if m.get("matchday") else (m.get("stage") or "")
                },
                "teams": {
                    "home": {"id": h.get("id"), "name": h.get("shortName") or h.get("name"), "logo": h.get("crest")},
                    "away": {"id": a.get("id"), "name": a.get("shortName") or a.get("name"), "logo": a.get("crest")}
                },
                "goals": {"home": score_ft.get("home"), "away": score_ft.get("away")}
            })

        jugadores = []
        for j in squad_raw:
            nac = j.get("dateOfBirth")
            edad = None
            if nac:
                try:
                    edad = temporada - int(nac[:4])
                except Exception:
                    edad = None
            jugadores.append({
                "id": j.get("id"),
                "nombre": j.get("name"),
                "edad": edad,
                "nacionalidad": j.get("nationality") or "",
                "foto": "",
                "estadisticas_competiciones": [
                    {
                        "competicion": "Primera División",
                        "posicion": j.get("position") or "-",
                        "apariciones": 0,
                        "titularidades": 0,
                        "minutos": 0,
                        "goles": next((s["goles"] for s in goleadores_liga if s["id"] == j.get("id")), 0),
                        "asistencias": next((s["asistencias"] for s in goleadores_liga if s["id"] == j.get("id")), 0)
                    }
                ]
            })

        clubes_info[eq_id] = {
            "id": eq["id"],
            "nombre": eq["name"],
            "escudo": eq["logo"],
            "estadio": detalle_eq.get("venue") or "",
            "entrenador": detalle_eq.get("coach", {}).get("name") or "",
            "actualizado": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "partidos_todas_competiciones": partidos_club,
            "plantilla": jugadores
        }

    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    resultado = {
        "marca": "buen.futbol",
        "ultima_actualizacion": ahora,
        "temporada": temporada,
        "liga": {
            "nombre": comp_info.get("name") or "Primera División",
            "logo": comp_info.get("emblem") or "https://crests.football-data.org/PD.png"
        },
        "clasificacion": clasificacion,
        "partidos": partidos,
        "goleadores": goleadores_liga,
        "clubes": clubes_info
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print(f"buen.futbol actualizado ({ahora}). Temporada {temporada}. Clasificación: {len(clasificacion)} equipos. Partidos: {len(partidos)}.")

if __name__ == "__main__":
    main()
