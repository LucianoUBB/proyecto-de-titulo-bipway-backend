# Servicio de envio de emails - BipWay
# Usa smtplib + email.mime (stdlib, sin dependencias extras).
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from config import VERIFICATION_BASE_URL, VERIFICACION_EXPIRA_HORAS

SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
# Solo para emails de reactivación; los enlaces de verificación usan VERIFICATION_BASE_URL
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5000")


def _enviar_email(destinatario: str, asunto: str, html: str) -> bool:
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        print("[email_service] SMTP no configurado — saltando envio")
        return False

    msg = MIMEMultipart("alternative")
    msg["From"] = f"BipWay <{SMTP_EMAIL}>"
    msg["To"] = destinatario
    msg["Subject"] = asunto

    msg.attach(MIMEText(html, "html", "utf-8"))

    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.sendmail(SMTP_EMAIL, destinatario, msg.as_string())
        print(f"[email_service] Email enviado a {destinatario}")
        return True
    except Exception as e:
        print(f"[email_service] Error enviando email: {e}")
        return False


def enviar_verificacion_email(email: str, nombre: str, token: str) -> bool:
    link = f"{VERIFICATION_BASE_URL}/api/verificar-email/{token}"

    html = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <h1 style="color: #1565C0;">🚌 BipWay</h1>
        </div>
        <div style="background: #f5f5f5; border-radius: 12px; padding: 30px;">
            <h2 style="color: #333;">Verifica tu correo electrónico</h2>
            <p>Hola <strong>{nombre}</strong>,</p>
            <p>Gracias por registrarte en BipWay. Para activar tu cuenta, haz clic en el siguiente enlace:</p>
            <div style="text-align: center; margin: 30px 0;">
                <a href="{link}" style="background: #1565C0; color: white; padding: 14px 32px; border-radius: 8px; text-decoration: none; font-weight: bold; font-size: 16px;">
                    Verificar mi correo
                </a>
            </div>
            <p style="color: #666; font-size: 14px;">O copia y pega este enlace en tu navegador:</p>
            <p style="word-break: break-all; color: #1565C0; font-size: 13px;">{link}</p>
            <p style="color: #999; font-size: 12px; margin-top: 30px;">Este enlace expira en {VERIFICACION_EXPIRA_HORAS} {'hora' if VERIFICACION_EXPIRA_HORAS == 1 else 'horas'}. Si no solicitaste esta cuenta, puedes ignorar este mensaje.</p>
        </div>
    </body>
    </html>
    """

    return _enviar_email(email, "BipWay - Verifica tu correo electrónico", html)


def enviar_reactivacion_email(email: str, nombre: str, token: str) -> bool:
    link = f"{FRONTEND_URL}/api/cuenta/reactivar/{token}"

    html = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <h1 style="color: #1565C0;">🚌 BipWay</h1>
        </div>
        <div style="background: #f5f5f5; border-radius: 12px; padding: 30px;">
            <h2 style="color: #333;">Reactiva tu cuenta</h2>
            <p>Hola <strong>{nombre}</strong>,</p>
            <p>Solicitaste reactivar tu cuenta en BipWay. Haz clic en el siguiente enlace para volver a acceder:</p>
            <div style="text-align: center; margin: 30px 0;">
                <a href="{link}" style="background: #2E7D32; color: white; padding: 14px 32px; border-radius: 8px; text-decoration: none; font-weight: bold; font-size: 16px;">
                    Reactivar mi cuenta
                </a>
            </div>
            <p style="color: #666; font-size: 14px;">O copia y pega este enlace en tu navegador:</p>
            <p style="word-break: break-all; color: #2E7D32; font-size: 13px;">{link}</p>
            <p style="color: #999; font-size: 12px; margin-top: 30px;">Este enlace expira en 24 horas. Si no solicitaste esto, puedes ignorar este mensaje.</p>
        </div>
    </body>
    </html>
    """

    return _enviar_email(email, "BipWay - Reactiva tu cuenta", html)


def enviar_recuperacion_password_email(email: str, nombre: str, token: str) -> bool:
    # Sin web: el codigo se ingresa directamente en la aplicacion.
    html = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <h1 style="color: #1565C0;">🚌 BipWay</h1>
        </div>
        <div style="background: #f5f5f5; border-radius: 12px; padding: 30px;">
            <h2 style="color: #333;">Recupera tu contraseña</h2>
            <p>Hola <strong>{nombre}</strong>,</p>
            <p>Solicitaste restablecer tu contraseña en BipWay. Ingresa el siguiente código en la aplicación:</p>
            <div style="text-align: center; margin: 30px 0;">
                <span style="background: #1565C0; color: white; padding: 14px 32px; border-radius: 8px; font-weight: bold; font-size: 28px; letter-spacing: 4px;">{token}</span>
            </div>
            <p style="color: #666; font-size: 14px;">Luego podrás definir una contraseña nueva. El código vence en60 minutos.</p>
            <p style="color: #999; font-size: 12px; margin-top: 30px;">Si no solicitaste este cambio, puedes ignorar este mensaje; tu contraseña no cambiará.</p>
        </div>
    </body>
    </html>
    """

    return _enviar_email(email, "BipWay - Código para recuperar tu contraseña", html)
