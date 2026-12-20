import os
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from actualizar import actualizar_copas, elegir_equipos, emparejar_jugador, normalizar_partido, fecha_intento_antigua


class TestDatos(unittest.TestCase):
    def encuentro(self, **campos):
        return {"id": 10, "stage": "LAST_16", "status": "IN_PLAY",
                "homeTeam": {"id": 95, "name": "Valencia CF"}, "awayTeam": None, **campos}

    def test_octavos_y_minuto_desconocido(self):
        p = normalizar_partido(self.encuentro(), "CDR", "Copa del Rey")
        self.assertEqual(p["league"]["round"], "Octavos")
        self.assertEqual(p["fixture"]["status"], {"short":"LIVE","elapsed":None,"minuto_confirmado":False})
        self.assertEqual(p["teams"]["away"]["name"], "Por determinar")

    def test_resultado_cero_y_minuto_real(self):
        p = normalizar_partido(self.encuentro(minute=29, score={"fullTime":{"home":0,"away":0}}), "CDR", "Copa del Rey")
        self.assertEqual(p["goals"], {"home":0,"away":0})
        self.assertTrue(p["fixture"]["status"]["minuto_confirmado"])

    @patch("actualizar.pedir_fd")
    def test_copas_cache_y_temporada(self, pedir):
        pedir.side_effect = lambda endpoint: {"matches":[self.encuentro()]} if "/CL/" in endpoint else {}
        prev = {"CDR":{"temporada":2026,"partidos":[{"id":7}],"actualizado":"ayer"},
                "EL":{"temporada":2025,"partidos":[{"id":9}]}}
        resultado = actualizar_copas(prev, 2026, "hoy")
        self.assertEqual(resultado["CDR"]["estado"], "copia")
        self.assertEqual(resultado["CDR"]["actualizado"], "ayer")
        self.assertEqual(resultado["CL"]["estado"], "actualizado")
        self.assertEqual(resultado["EL"]["partidos"], [])
        self.assertIn("competitions/UCL/matches?season=2026", [c.args[0] for c in pedir.call_args_list])

    def test_priorizar_plantillas_y_no_bloquearse_en_un_equipo(self):
        equipos = [{"id":x} for x in range(1,6)]
        actuales = {"1":{"plantilla":[{}],"temporada":2026},"2":{"ultimo_intento":"hoy"}}
        self.assertEqual([x["id"] for x in elegir_equipos(equipos, actuales, 2026)], [3,4,5])

    def test_coincidencias_ambiguas_no_se_mezclan(self):
        lista = [{"nombre":"J. García"},{"nombre":"L. García","nombre_completo":"Luis García"}]
        self.assertIsNone(emparejar_jugador("Juan García", lista))
        self.assertEqual(emparejar_jugador("Luis Garcia", lista), lista[1])
        self.assertIsNone(emparejar_jugador("J. García", lista + [lista[0]]))

    def test_cuota_detalle(self):
        ahora = datetime(2026,12,20,20,30,tzinfo=timezone.utc)
        self.assertFalse(fecha_intento_antigua("2026-12-20 19:25 UTC", ahora))
        self.assertTrue(fecha_intento_antigua("2026-12-19 20:25 UTC", ahora))

if __name__ == "__main__":
    unittest.main()
