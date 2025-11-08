import os
import time
import cgi
import sys
import uuid       
import subprocess 
import json
from flask import Flask, request, jsonify, send_from_directory
try:
    from flask_cors import CORS
except ImportError:
    print("=====================================================")
    print("     ¡Falta un paquete! Intentando instalar 'flask-cors'...")
    print("=====================================================")
    if os.system('pip install flask-cors') == 0:
        print("¡Instalación completa! Reiniciando el script...")
        os.execv(sys.executable, ['python'] + sys.argv)
    else:
        print("¡Error al instalar 'flask-cors'!")
        print("Por favor, ejecuta 'pip install flask-cors' manualmente y reinicia el script.")
        sys.exit(1)

# --- CONFIGURACIÓN DE SEGURIDAD ---
HOST_IP = '0.0.0.0'  # Escucha en todas las interfaces
PORT = 5001
TEMP_DIR = "/data/data/com.termux/files/home/magisk_uploads"
# ----------------------------------

os.makedirs(TEMP_DIR, exist_ok=True)
app = Flask(__name__)
CORS(app) # Habilitar CORS

# --- Función Auxiliar para ejecutar comandos de Root ---
def run_root_command(command_string, capture=True, timeout=10):
    try:
        return subprocess.run(
            ['su', '-c', command_string], 
            capture_output=capture, 
            text=True, 
            encoding='utf-8',
            timeout=timeout
        )
    except Exception as e:
        print(f"Error al ejecutar comando root: {e}")
        return None

# Ruta principal: Sirve el archivo index.html
@app.route('/')
def index():
    try:
        return send_from_directory('.', 'index.html')
    except FileNotFoundError:
        return "Error: No se encuentra 'index.html'. ¿Están 'app.py' y 'index.html' en la misma carpeta?", 404

# ==========================================================
# RUTA PARA OBTENER INFO REAL DE MAGISK
# ==========================================================
@app.route('/get-magisk-info', methods=['GET'])
def get_magisk_info():
    info = {
        "version": "No detectada",
        "zygisk": "No detectado"
    }
    
    # Obtener versión
    result_ver = run_root_command('magisk -v')
    if result_ver and result_ver.stdout:
        info['version'] = result_ver.stdout.strip()

    # Obtener estado de Zygisk
    result_zygisk = run_root_command('magisk --zygisk-status')
    if result_zygisk and result_zygisk.stdout:
        status = result_zygisk.stdout.strip()
        info['zygisk'] = "Activado" if status == "yes" else "Desactivado"

    return jsonify(info)

# ==========================================================
# RUTA PARA OBTENER LISTA REAL DE APPS CON SU
# ==========================================================
@app.route('/get-su-list', methods=['GET'])
def get_su_list():
    # Comando SQL para obtener (UID, política, nombre de paquete)
    # policy 0=denegado, 1=preguntar, 2=concedido
    sql_command = (
        'sqlite3 /data/adb/su.db '
        '"SELECT p.uid, p.policy, a.package_name FROM policies p JOIN app_packages a ON p.uid = a.uid;"'
    )
    
    result = run_root_command(sql_command)
    apps = []
    
    if result and result.stdout:
        for line in result.stdout.strip().split('\n'):
            if line:
                try:
                    uid, policy, package_name = line.split('|')
                    apps.append({
                        "uid": uid,
                        "policy": int(policy),
                        "package_name": package_name
                    })
                except Exception as e:
                    print(f"Error parseando línea de SU: {e} (Línea: {line})")
        return jsonify({"apps": apps})
    elif result and result.stderr:
        return jsonify({"error": result.stderr.strip()}), 500
    else:
        return jsonify({"error": "No se pudo ejecutar el comando sqlite3. ¿Está instalado?"}), 500

# ==========================================================
# RUTA PARA LISTAR MÓDULOS REALES
# ==========================================================
@app.route('/list-modules', methods=['GET'])
def list_modules():
    result = run_root_command('magisk --list')
    if result and result.stdout:
        module_ids = [line.strip() for line in result.stdout.split('\n') if line.strip()]
        return jsonify({"modules": module_ids})
    elif result and result.stderr:
        return jsonify({"error": result.stderr.strip()}), 500
    else:
        return jsonify({"modules": []})

# ==========================================================
# RUTA DE INSTALACIÓN (Sin cambios, sigue siendo peligrosa)
# ==========================================================
@app.route('/install', methods=['POST'])
def install_module():
    if 'module' not in request.files:
        return jsonify({"error": "No se envió ningún archivo"}), 400

    file = request.files['module']
    if file.filename == '' or not file.filename.endswith('.zip'):
        return jsonify({"error": "Solo se permiten archivos .zip válidos"}), 400

    safe_filename = str(uuid.uuid4()) + '.zip'
    safe_path = os.path.join(TEMP_DIR, safe_filename)
    log_lines = []
    client_ip = request.remote_addr
    log_lines.append(f"* Conexión recibida de: {client_ip} (¡SIN AUTENTICAR!)")
    log_lines.append(f"* Recibiendo archivo: {cgi.escape(file.filename)}")
    log_lines.append(f"* Guardando en: {safe_path}")

    try:
        file.save(safe_path)
        log_lines.append(f"<span class='text-green-400'>* Archivo guardado.</span>")
        log_lines.append(f"--- Iniciando ejecución de Magisk (su -c) ---")

        command_string = f'magisk --install-module {safe_path}'
        result = run_root_command(command_string, capture=True, timeout=300) # 5 min timeout para flasheos largos
        
        log_lines.append("--- Salida de STDOUT (Magisk): ---")
        if result.stdout:
            log_lines.append(result.stdout.strip().replace('\n', '<br>'))
        else:
            log_lines.append("(Vacío)")
            
        log_lines.append("--- Salida de STDERR (Errores): ---")
        if result.stderr:
            log_lines.append(f"<span class='text-red-400'>{result.stderr.strip().replace('\n', '<br>')}</span>")
        else:
            log_lines.append("(Vacío)")

        log_lines.append("--------------------------------------")
        log_lines.append(f"<span class='text-yellow-400'>* Proceso finalizado. Revisa el log de arriba.</span>")
        status_message = "Proceso real de Magisk completado."

    except Exception as e:
        log_lines.append(f"<span class='text-red-500'>¡ERROR CRÍTICO DE PYTHON!</span>")
        log_lines.append(f"<span class='text-red-400'>{str(e)}</span>")
        status_message = "Error del servidor durante el flasheo."
        print(f"Error en /install: {e}") 
    
    finally:
        if os.path.exists(safe_path):
            os.remove(safe_path)
            log_lines.append(f"* Archivo temporal '{safe_filename}' eliminado.")

    return jsonify({
        "status": status_message,
        "log": log_lines
    })

# Iniciar el servidor
if __name__ == '__main__':
    print("=====================================================")
    print("      Iniciando Servidor Web de Magisk (¡100% REAL!)")
    print("=====================================================")
    print(f"   ¡¡¡ADVERTENCIA DE SEGURIDAD CRÍTICA!!!")
    print(f"   ¡¡¡EL SERVIDOR NO TIENE AUTENTICACIÓN!!!")
    print(f"   ¡CUALQUIERA EN TU RED WIFI PUEDE EJECUTAR COMANDOS ROOT!")
    print(f"   ¡NO USES ESTO EN REDES PÚBLICAS!")
    print("=====================================================")
    print(f"   Accede desde CUALQUIER DISPOSITIVO en tu WiFi en:")
    print(f"   http://<IP_DE_ESTE_TELEFONO>:{PORT}")
    print("=====================================================")
    app.run(host=HOST_IP, port=PORT, debug=False)
