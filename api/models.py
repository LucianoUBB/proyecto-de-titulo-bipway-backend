from dataclasses import dataclass, field
from datetime import datetime, date
from enum import Enum
from typing import Optional


class EstadoPago(Enum):
    PENDIENTE = "pendiente"
    PROCESANDO = "procesando"
    APROBADO = "aprobado"
    RECHAZADO = "rechazado"
    EXPIRADO = "expirado"
    CANCELADA = "cancelada"


# --- USUARIO (MER 3.0) ---

@dataclass
class Usuario:
    user_id: Optional[int] = None
    rut: str = ""
    nombre: str = ""
    email: str = ""
    telefono: str = ""
    fecha_de_registro: str = ""
    fecha_nacimiento: str = ""
    sexo: str = ""
    password_hash: str = ""
    tipo_usuario: str = ""
    activo: int = 1
    verificado: int = 0
    email_verificacion_token: Optional[str] = None
    email_verificacion_expira: Optional[str] = None

    def to_dict(self):
        return {
            "user_id": self.user_id,
            "rut": self.rut,
            "nombre": self.nombre,
            "email": self.email,
            "telefono": self.telefono,
            "fecha_de_registro": self.fecha_de_registro,
            "fecha_nacimiento": self.fecha_nacimiento,
            "sexo": self.sexo,
            "tipo_usuario": self.tipo_usuario,
            "activo": self.activo,
            "verificado": self.verificado,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Usuario":
        return cls(
            user_id=data.get("user_id"),
            rut=data.get("rut", ""),
            nombre=data.get("nombre", ""),
            email=data.get("email", ""),
            telefono=data.get("telefono", ""),
            fecha_de_registro=data.get("fecha_de_registro", data.get("fecha_registro", "")),
            fecha_nacimiento=data.get("fecha_nacimiento", ""),
            sexo=data.get("sexo", ""),
            password_hash=data.get("password_hash", ""),
            tipo_usuario=data.get("tipo_usuario", ""),
            activo=data.get("activo", 1),
            verificado=data.get("verificado", 0),
            email_verificacion_token=data.get("email_verificacion_token"),
            email_verificacion_expira=data.get("email_verificacion_expira"),
        )


# --- BILLETERA (MER 3.0) ---

@dataclass
class Billetera:
    id: Optional[int] = None
    rut_usuario: str = ""
    saldo: float = 0.0

    def to_dict(self):
        return {
            "id": self.id,
            "rut_usuario": self.rut_usuario,
            "saldo": self.saldo,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Billetera":
        return cls(
            id=data.get("id"),
            rut_usuario=data.get("rut_usuario", ""),
            saldo=data.get("saldo", 0.0),
        )


# --- RECARGA (MER 3.0) ---

@dataclass
class Recarga:
    id: Optional[int] = None
    id_billetera: int = 0
    monto: float = 0.0
    fintoc_payment_id: str = ""
    link_pago: str = ""
    estado: EstadoPago = EstadoPago.PENDIENTE
    timestamp: str = ""
    fecha_confirmacion: str = ""

    def to_dict(self):
        return {
            "id": self.id,
            "id_billetera": self.id_billetera,
            "monto": self.monto,
            "fintoc_payment_id": self.fintoc_payment_id,
            "link_pago": self.link_pago,
            "estado": self.estado.value if isinstance(self.estado, EstadoPago) else self.estado,
            "timestamp": self.timestamp,
            "fecha_confirmacion": self.fecha_confirmacion,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Recarga":
        estado_str = data.get("estado", "pendiente")
        try:
            estado = EstadoPago(estado_str)
        except ValueError:
            estado = EstadoPago.PENDIENTE
        return cls(
            id=data.get("id"),
            id_billetera=data.get("id_billetera", 0),
            monto=data.get("monto", 0.0),
            fintoc_payment_id=data.get("fintoc_payment_id", ""),
            link_pago=data.get("link_pago", ""),
            estado=estado,
            timestamp=data.get("timestamp", ""),
            fecha_confirmacion=data.get("fecha_confirmacion", ""),
        )


# --- PERSONAL (MER 3.0) ---

@dataclass
class Personal:
    user_id: Optional[int] = None
    rut: str = ""
    nombre: str = ""
    email: str = ""
    telefono: str = ""
    fecha_de_registro: str = ""
    sexo: str = ""
    password_hash: str = ""
    jornada: str = ""
    rol: str = ""
    activo: int = 1

    def to_dict(self):
        return {
            "user_id": self.user_id,
            "rut": self.rut,
            "nombre": self.nombre,
            "email": self.email,
            "telefono": self.telefono,
            "fecha_de_registro": self.fecha_de_registro,
            "sexo": self.sexo,
            "jornada": self.jornada,
            "rol": self.rol,
            "activo": self.activo,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Personal":
        return cls(
            user_id=data.get("user_id"),
            rut=data.get("rut", ""),
            nombre=data.get("nombre", ""),
            email=data.get("email", ""),
            telefono=data.get("telefono", ""),
            fecha_de_registro=data.get("fecha_de_registro", data.get("fecha_registro", "")),
            sexo=data.get("sexo", ""),
            password_hash=data.get("password_hash", ""),
            jornada=data.get("jornada", ""),
            rol=data.get("rol", ""),
            activo=data.get("activo", 1),
        )


# --- BUS (MER 3.0) ---

@dataclass
class Bus:
    id: int = 0
    patente: str = ""
    activo: int = 1
    pasajeros: int = 0

    def to_dict(self):
        return {
            "id": self.id,
            "patente": self.patente,
            "activo": self.activo,
            "pasajeros": self.pasajeros,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Bus":
        return cls(
            id=data.get("id", 0),
            patente=data.get("patente", ""),
            activo=data.get("activo", 1),
            pasajeros=data.get("pasajeros", 0),
        )


# --- RUTA (MER 3.0) ---

@dataclass
class Ruta:
    id: Optional[int] = None
    nombre: str = ""
    origen: str = ""
    destino: str = ""
    tarifa_maxima: float = 0.0
    activa: int = 1

    def to_dict(self):
        return {
            "id": self.id,
            "nombre": self.nombre,
            "origen": self.origen,
            "destino": self.destino,
            "tarifa_maxima": self.tarifa_maxima,
            "activa": self.activa,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Ruta":
        return cls(
            id=data.get("id"),
            nombre=data.get("nombre", ""),
            origen=data.get("origen", ""),
            destino=data.get("destino", ""),
            tarifa_maxima=data.get("tarifa_maxima", 0.0),
            activa=data.get("activa", 1),
        )


# --- RECORRIDO (MER 3.0) ---

@dataclass
class Recorrido:
    id: Optional[int] = None
    id_ruta: int = 0
    id_bus: int = 0
    id_personal: str = ""
    fecha_recorrido: str = ""
    hora_recorrido: str = ""

    def to_dict(self):
        return {
            "id": self.id,
            "id_ruta": self.id_ruta,
            "id_bus": self.id_bus,
            "id_personal": self.id_personal,
            "fecha_recorrido": self.fecha_recorrido,
            "hora_recorrido": self.hora_recorrido,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Recorrido":
        return cls(
            id=data.get("id"),
            id_ruta=data.get("id_ruta", 0),
            id_bus=data.get("id_bus", 0),
            id_personal=data.get("id_personal", ""),
            fecha_recorrido=data.get("fecha_recorrido", ""),
            hora_recorrido=data.get("hora_recorrido", ""),
        )


# --- VIAJE_USUARIO (MER 3.0) ---

@dataclass
class ViajeUsuario:
    id: Optional[int] = None
    rut_usuario: str = ""
    id_ruta: int = 0
    fecha_hora_inicio: str = ""
    fecha_hora_fin: str = ""
    tramo_subida: int = 0
    tramo_bajada: int = 0
    token_qr: str = ""
    edad_usuario: int = 0
    sexo_usuario: str = ""
    estado: str = "en_curso"

    def to_dict(self):
        return {
            "id": self.id,
            "rut_usuario": self.rut_usuario,
            "id_ruta": self.id_ruta,
            "fecha_hora_inicio": self.fecha_hora_inicio,
            "fecha_hora_fin": self.fecha_hora_fin,
            "tramo_subida": self.tramo_subida,
            "tramo_bajada": self.tramo_bajada,
            "token_qr": self.token_qr,
            "edad_usuario": self.edad_usuario,
            "sexo_usuario": self.sexo_usuario,
            "estado": self.estado,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ViajeUsuario":
        return cls(
            id=data.get("id"),
            rut_usuario=data.get("rut_usuario", data.get("usuario_rut", "")),
            id_ruta=data.get("id_ruta", data.get("ruta_id", 0)),
            fecha_hora_inicio=data.get("fecha_hora_inicio", data.get("fecha_hora_subida", "")),
            fecha_hora_fin=data.get("fecha_hora_fin", data.get("fecha_hora_bajada", "")),
            tramo_subida=data.get("tramo_subida", 0),
            tramo_bajada=data.get("tramo_bajada", 0),
            token_qr=data.get("token_qr", ""),
            edad_usuario=data.get("edad_usuario", 0),
            sexo_usuario=data.get("sexo_usuario", ""),
            estado=data.get("estado", "en_curso"),
        )


# --- TARIFA (MER 3.0) ---

@dataclass
class Tarifa:
    id: Optional[int] = None
    id_viaje: int = 0
    tramos_recorridos: int = 0
    costo_tramo: float = 0.0

    def to_dict(self):
        return {
            "id": self.id,
            "id_viaje": self.id_viaje,
            "tramos_recorridos": self.tramos_recorridos,
            "costo_tramo": self.costo_tramo,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Tarifa":
        return cls(
            id=data.get("id"),
            id_viaje=data.get("id_viaje", 0),
            tramos_recorridos=data.get("tramos_recorridos", 0),
            costo_tramo=data.get("costo_tramo", 0.0),
        )


# --- TRANSACCION (MER 3.0) ---

@dataclass
class Transaccion:
    id: Optional[int] = None
    id_tarifa: int = 0
    rut_usuario: str = ""
    monto: float = 0.0
    saldo_pendiente: float = 0.0
    tipo: str = ""
    datos: str = ""
    timestamp_dispositivo: str = ""
    fecha_pago: str = ""
    fecha_deuda: str = ""
    sincronizado: int = 0
    fecha_sincronizacion: str = ""

    def to_dict(self):
        return {
            "id": self.id,
            "id_tarifa": self.id_tarifa,
            "rut_usuario": self.rut_usuario,
            "monto": self.monto,
            "saldo_pendiente": self.saldo_pendiente,
            "tipo": self.tipo,
            "datos": self.datos,
            "timestamp_dispositivo": self.timestamp_dispositivo,
            "fecha_pago": self.fecha_pago,
            "fecha_deuda": self.fecha_deuda,
            "sincronizado": self.sincronizado,
            "fecha_sincronizacion": self.fecha_sincronizacion,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Transaccion":
        return cls(
            id=data.get("id"),
            id_tarifa=data.get("id_tarifa", 0),
            rut_usuario=data.get("rut_usuario", ""),
            monto=data.get("monto", 0.0),
            saldo_pendiente=data.get("saldo_pendiente", 0.0),
            tipo=data.get("tipo", ""),
            datos=data.get("datos", ""),
            timestamp_dispositivo=data.get("timestamp_dispositivo", ""),
            fecha_pago=data.get("fecha_pago", ""),
            fecha_deuda=data.get("fecha_deuda", ""),
            sincronizado=data.get("sincronizado", 0),
            fecha_sincronizacion=data.get("fecha_sincronizacion", ""),
        )
