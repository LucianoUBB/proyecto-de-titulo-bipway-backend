# Tests de endpoints tablet sobrevivientes (buses) y utilidades de cierre en terminal.
import json


class TestBuses:

    def test_listar_buses(self, client, chofer_headers):
        headers, _ = chofer_headers
        r = client.get("/api/tablet/buses", headers=headers)
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True


class TestCerrarTerminal:

    def test_cerrar_terminal_con_tarifas(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        bd = base_datos.bd

        client.post("/api/registro", json={
            "rut": "11.111.111-1", "nombre": "Test User",
            "password": "Test123*", "email": "111111111@test.com",
        })
        bd._conexion.execute(
            "INSERT INTO viajes (rut_usuario, id_ruta, token_qr, tramo_subida, estado, fecha_hora_inicio) "
            "VALUES (%s, %s, %s, %s, 'en_curso', NOW())",
            ("11.111.111-1", 1, "B1|1|IDA|T0", 1),
        )
        bd._conexion.commit()

        checkpoints = [
            {"id": 1, "nombre": "Terminal", "latitud": -36.6, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 180, "nombre": "Yungay", "latitud": -37.0, "longitud": -72.1, "tipo": "ciudad"},
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=1)

        viajes = bd.obtener_viajes_activos_por_ruta(1)
        assert len(viajes) == 1, f"Esperaba 1 viaje activo, obtuve {len(viajes)}"
        viaje_id = viajes[0]["id"]

        tarifa = calcular_tarifa_diferenciada(1, 180, 1)

        resultado = bd.cerrar_viajes_llegada_terminal(1, 7.27, {viaje_id: tarifa})
        assert resultado["cerrados"] == 1, f"Esperaba 1 cerrado, obtuve {resultado['cerrados']}"

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 1")
        bd._conexion.commit()
