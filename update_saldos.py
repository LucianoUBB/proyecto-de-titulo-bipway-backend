import sqlite3

conn = sqlite3.connect('bipway.db')
c = conn.cursor()

# Pasajeros de prueba
pasajeros = ['11.111.111-1', '44.444.444-4']

for rut in pasajeros:
    c.execute("UPDATE billetera SET saldo = 30000 WHERE rut_usuario = ?", (rut,))
    print(f'{rut}: updated ({c.rowcount} rows)')

conn.commit()

# Mostrar todos los saldos
print('\nSaldos actuales:')
c.execute('SELECT b.rut_usuario, b.saldo FROM billetera b')
for r in c.fetchall():
    print(f'  {r[0]}: ${r[1]}')

conn.close()
