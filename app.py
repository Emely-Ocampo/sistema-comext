python
import streamlit as st

# Configuración de la página
st.set_page_config(page_title="Dashboard Logística y ComExt", page_icon="🚢", layout="wide")

# --- BASE DE DATOS TEMPORAL DE USUARIOS (Luego la conectaremos a Supabase) ---
USUARIOS = {
    "emely": {"password": "Admin2026*", "nombre": "Emely Ocampo", "rol": "ADMIN"},
    "operativo1": {"password": "Op2026*", "nombre": "Usuario Operativo", "rol": "OPERATIVO"}
}

# Inicializar sesión
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False
    st.session_state.usuario_actual = None

# --- PANTALLA DE INICIO DE SESIÓN ---
if not st.session_state.autenticado:
    col1, col2, col3 = st.columns([1, 1.5, 1])
    with col2:
        st.title("🚢 Sistema de Comercio Exterior")
        st.subheader("Acceso Restringido")
        with st.form("login_form"):
            user_input = st.text_input("Usuario").strip().lower()
            pass_input = st.text_input("Contraseña", type="password")
            submit = st.form_submit_button("Ingresar al Sistema", use_container_width=True)
            
            if submit:
                if user_input in USUARIOS and USUARIOS[user_input]["password"] == pass_input:
                    st.session_state.autenticado = True
                    st.session_state.usuario_actual = USUARIOS[user_input]
                    st.rerun()
                else:
                    st.error("❌ Usuario o contraseña incorrectos.")
    st.stop()

# --- PANEL PRINCIPAL (UNA VEZ AUTENTICADO) ---
user = st.session_state.usuario_actual

# Barra lateral (Menú y Candados)
with st.sidebar:
    st.title("🛃 Menú ComExt")
    st.write(f"👤 **{user['nombre']}**")
    st.caption(f"Nivel de acceso: **{user['rol']}**")
    st.divider()
    
    opcion = st.radio(
        "Selecciona un módulo:",
        [
            "📊 Tablero General",
            "🏢 Catálogo de Proveedores",
            "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo",
            "📑 Módulo 2: Despacho y Auditoría",
            "💰 Módulo 3: Prorrateo y Costo Real",
            "🔐 Administración de Usuarios"
        ]
    )
    st.divider()
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state.autenticado = False
        st.session_state.usuario_actual = None
        st.rerun()

# --- CONTENIDO DE LOS MÓDULOS ---
if opcion == "📊 Tablero General":
    st.title("📊 Dashboard de Operaciones de Importación")
    st.info("¡Bienvenida! Tu aplicación ya está en línea en la nube. Aquí veremos el resumen de embarques activos.")

elif opcion == "🏢 Catálogo de Proveedores":
    st.title("🏢 Catálogo de Proveedores Extranjeros")
    st.write("Aquí daremos de alta Razón Social, Tax ID/VAT, Dirección y Datos Bancarios.")

elif opcion == "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo":
    st.title("📦 Módulo 1: Sales Confirmation, Etiquetado e Impuestos Previos")
    st.write("Aquí subiremos la Sales Confirmation y el previo de etiqueta para validación con IA.")

elif opcion == "📑 Módulo 2: Despacho y Auditoría":
    st.title("📑 Módulo 2: Expediente Aduanal y Auditoría")
    if user["rol"] != "ADMIN":
        st.warning("🔒 Modo Operativo: Puedes subir documentos, pero solo la Administradora puede cerrar y validar el expediente.")
    st.write("Carga de Pedimento, COVE, BL y comprobantes de gastos.")

elif opcion == "💰 Módulo 3: Prorrateo y Costo Real":
    st.title("💰 Módulo 3: Prorrateo Automático (Landed Cost)")
    if user["rol"] != "ADMIN":
        st.error("🔒 Acceso denegado: Este módulo tiene candado exclusivo para la Administradora.")
    else:
        st.write("Cálculo de costo unitario real por producto una vez auditado el expediente.")

elif opcion == "🔐 Administración de Usuarios":
    st.title("🔐 Control de Usuarios y Permisos")
    if user["rol"] != "ADMIN":
        st.error("🔒 Solo la Administradora puede autorizar o crear nuevos usuarios.")
    else:
        st.success("Aquí podrás crear, editar o bloquear accesos de tu equipo.")
