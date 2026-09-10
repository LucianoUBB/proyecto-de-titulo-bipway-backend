import sqlite3

conn = sqlite3.connect('bipway.db')
c = conn.cursor()
c.execute("UPDATE viajes SET estado = 'cancelado' WHERE rut_usuario = '11.111.111-1' AND estado = 'en_curso'")
print(f'Viajes cancelados: {c.rowcount}')
conn.commit()
conn.close()
