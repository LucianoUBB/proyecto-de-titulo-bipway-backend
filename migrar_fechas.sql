-- ============================================================
-- Migración Fase A: columnas de fecha pura TEXT -> DATE/TIME
-- Aplicar en el SERVIDOR (PostgreSQL de compose) DESPUÉS del
-- swap al backend nuevo (junto con la puesta en marcha).
-- Uso:
--   PGPASSWORD=... psql -h 127.0.0.1 -U <usuario> -d <bd> -f migrar_fechas.sql
-- Verificación posterior:
--   SELECT column_name, data_type FROM information_schema.columns
--   WHERE table_name IN ('usuarios','personal','recarga','recorrido',
--   'transaccion','estadisticas_usuario')
--     AND column_name LIKE 'fecha%' OR column_name IN
--   ('hora_recorrido','ultimo_viaje_fecha') ORDER BY table_name;
-- ============================================================

BEGIN;

ALTER TABLE usuarios
    ALTER COLUMN fecha_de_registro TYPE DATE USING NULLIF(fecha_de_registro,'')::timestamp::date,
    ALTER COLUMN fecha_nacimiento   TYPE DATE USING NULLIF(fecha_nacimiento,'')::timestamp::date;

ALTER TABLE personal
    ALTER COLUMN fecha_de_registro TYPE DATE USING NULLIF(fecha_de_registro,'')::timestamp::date;

ALTER TABLE recarga
    ALTER COLUMN fecha_confirmacion TYPE DATE USING NULLIF(fecha_confirmacion,'')::timestamp::date;

ALTER TABLE recorrido
    ALTER COLUMN fecha_recorrido TYPE DATE  USING NULLIF(fecha_recorrido,'')::timestamp::date,
    ALTER COLUMN hora_recorrido  TYPE TIME  USING NULLIF(hora_recorrido,'')::time;

ALTER TABLE transaccion
    ALTER COLUMN fecha_pago           TYPE DATE USING NULLIF(fecha_pago,'')::timestamp::date,
    ALTER COLUMN fecha_deuda          TYPE DATE USING NULLIF(fecha_deuda,'')::timestamp::date,
    ALTER COLUMN fecha_sincronizacion TYPE DATE USING NULLIF(fecha_sincronizacion,'')::timestamp::date;

ALTER TABLE estadisticas_usuario
    ALTER COLUMN ultimo_viaje_fecha TYPE DATE USING NULLIF(ultimo_viaje_fecha,'')::timestamp::date;

COMMIT;

-- NOTAS
-- * jornadas.fecha_inicio/fecha_fin quedan en TEXT a propósito:
--   guardan fecha Y hora (se comparan como texto ISO con viajes.fecha_hora_inicio).
-- * viajes.fecha_hora_*, recarga.timestamp, transaccion.timestamp_dispositivo
--   y audit_log.timestamp quedan en TEXT = Fase B (pendiente, no incluida).
-- * Si alguna celda contiene basura distinta de fecha ISO, el ALTER falla
--   completo (transacción) y no cambia nada: revisar esa celda y re-ejecutar.
