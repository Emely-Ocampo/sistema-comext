import streamlit as st
import pandas as pd
from supabase import create_client, Client

st.set_page_config(page_title="Dashboard Logística y ComExt", page_icon="🚢", layout="wide")

# --- CONEXIÓN A BASE DE DATOS SUPABASE ---
@st.cache_resource
def init_supabase() -> Client:
    raw_url = str(st.secrets["SUPABASE_URL"]).strip().strip('"').strip("'")
    raw_key = str(st.secrets["SUPABASE_KEY"]).strip().strip('"').strip("'")
    if not raw_url.startswith("https://"):
        raw_url = "https://" + raw_url.lstrip("http://").lstrip("/")
    return create_client(raw_url, raw_key)

supabase = init_supabase()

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
                res = supabase.table("usuarios").select("*").eq("usuario", user_input).eq("password", pass_input).execute()
                if res.data and len(res.data) > 0:
                    user_db = res.data[0]
                    if not user_db["activo"]:
                        st.error("🚫 Tu cuenta está suspendida. Contacta a la Administradora.")
                    else:
                        st.session_state.autenticado = True
                        st.session_state.usuario_actual = user_db
                        st.rerun()
                else:
                    st.error("❌ Usuario o contraseña incorrectos.")
    st.stop()

# --- PANEL PRINCIPAL ---
user = st.session_state.usuario_actual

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

# --- 1. TABLERO GENERAL ---
if opcion == "📊 Tablero General":
    st.title("📊 Dashboard de Operaciones de Importación")
    st.success("✅ Conectado en tiempo real a tu base de datos en la nube.")
    
    provs = supabase.table("proveedores").select("id").execute()
    col1, col2, col3 = st.columns(3)
    col1.metric("Proveedores Registrados", len(provs.data))
    col2.metric("Importaciones Activas", 0)
    col3.metric("Expedientes Auditados", 0)

# --- 2. CATÁLOGO DE PROVEEDORES ---
elif opcion == "🏢 Catálogo de Proveedores":
    st.title("🏢 Catálogo de Proveedores Extranjeros")
    
    tab1, tab2 = st.tabs(["📋 Lista de Proveedores", "➕ Registrar Nuevo Proveedor"])
    
    with tab1:
        res = supabase.table("proveedores").select("*").order("id", desc=True).execute()
        if res.data:
            df = pd.DataFrame(res.data)
            columnas_ver = ["razon_social", "tax_id_vat", "pais", "direccion_completa", "banco_nombre", "cuenta_iban", "codigo_swift", "moneda_pago"]
            st.dataframe(df[columnas_ver], use_container_width=True, hide_index=True)
        else:
            st.info("Aún no tienes proveedores registrados. Ve a la pestaña 'Registrar Nuevo Proveedor' para dar de alta el primero.")

    with tab2:
        st.subheader("Alta de Proveedor Internacional")
        with st.form("form_proveedor", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            razon = c1.text_input("Nombre o Razón Social *")
            tax_id = c2.text_input("RFC / Tax ID / VAT *")
            pais = c3.text_input("País de Origen *")
            
            direccion = st.text_input("Dirección Completa (Calle, Ciudad, Estado, CP) *")
            
            st.markdown("##### 🏦 Datos Bancarios para Pagos Internacionales")
            b1, b2, b3, b4 = st.columns(4)
            banco = b1.text_input("Nombre del Banco *")
            cuenta = b2.text_input("Cuenta / IBAN *")
            swift = b3.text_input("Código SWIFT / BIC *")
            moneda = b4.selectbox("Moneda de Pago", ["USD", "EUR", "CNY", "MXN", "CAD"])
            
            guardar = st.form_submit_button("💾 Guardar Proveedor en Base de Datos", use_container_width=True)
            if guardar:
                if razon and tax_id and pais and direccion and banco and cuenta and swift:
                    nuevo_prov = {
                        "razon_social": razon,
                        "tax_id_vat": tax_id,
                        "pais": pais,
                        "direccion_completa": direccion,
                        "banco_nombre": banco,
                        "cuenta_iban": cuenta,
                        "codigo_swift": swift,
                        "moneda_pago": moneda,
                        "creado_por": user["usuario"]
                    }
                    supabase.table("proveedores").insert(nuevo_prov).execute()
                    st.success(f"✅ Proveedor '{razon}' guardado correctamente.")
                    st.rerun()
                else:
                    st.error("⚠️ Por favor llena todos los campos marcados con *.")

# --- 3. MÓDULO 1 ---
elif opcion == "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo":
    st.title("📦 Módulo 1: Sales Confirmation, Etiquetado e Impuestos Previos")
    st.info("🚧 Siguiente fase de desarrollo: Aquí conectaremos la IA para leer Sales Confirmations y revisar etiquetas.")

# --- 4. MÓDULO 2 ---
elif opcion == "📑 Módulo 2: Despacho y Auditoría":
    st.title("📑 Módulo 2: Expediente Aduanal y Auditoría")
    st.info("🚧 Fase 3 de desarrollo: Carga de Pedimento, COVE, BL y auditoría de faltantes.")

# --- 5. MÓDULO 3 ---
elif opcion == "💰 Módulo 3: Prorrateo y Costo Real":
    st.title("💰 Módulo 3: Prorrateo Automático (Landed Cost)")
    if user["rol"] != "ADMIN":
        st.error("🔒 Acceso denegado: Este módulo tiene candado exclusivo para la Administradora.")
    else:
        st.info("🚧 Fase 4 de desarrollo: Cálculo automático de costo real por producto.")

# --- 6. ADMINISTRACIÓN DE USUARIOS ---
elif opcion == "🔐 Administración de Usuarios":
    st.title("🔐 Control de Usuarios y Permisos")
    if user["rol"] != "ADMIN":
        st.error("🔒 Solo la Administradora puede autorizar o crear nuevos usuarios.")
    else:
        col_izq, col_der = st.columns([1, 1.5])
        with col_izq:
            st.subheader("➕ Autorizar Nuevo Usuario")
            with st.form("nuevo_usuario", clear_on_submit=True):
                n_nombre = st.text_input("Nombre completo")
                n_user = st.text_input("Usuario para iniciar sesión (sin espacios)").strip().lower()
                n_pass = st.text_input("Contraseña asignada", type="password")
                n_rol = st.selectbox("Nivel de acceso (Candado)", ["OPERATIVO", "ADMIN"])
                if st.form_submit_button("Crear Usuario", use_container_width=True):
                    if n_nombre and n_user and n_pass:
                        try:
                            supabase.table("usuarios").insert({
                                "usuario": n_user,
                                "password": n_pass,
                                "nombre": n_nombre,
                                "rol": n_rol,
                                "activo": True
                            }).execute()
                            st.success(f"✅ Usuario '{n_user}' creado con éxito.")
                            st.rerun()
                        except Exception:
                            st.error("⚠️ Ese nombre de usuario ya existe.")
                    else:
                        st.warning("Llena todos los campos.")
        with col_der:
            st.subheader("👥 Usuarios Registrados")
            usuarios_db = supabase.table("usuarios").select("id, usuario, nombre, rol, activo").order("id").execute()
            if usuarios_db.data:
                df_u = pd.DataFrame(usuarios_db.data)
                st.dataframe(df_u, use_container_width=True, hide_index=True)
                
                st.markdown("##### Bloquear / Activar acceso de un usuario")
                user_sel = st.selectbox("Selecciona usuario:", [u["usuario"] for u in usuarios_db.data if u["usuario"] != "emely"])
                if user_sel:
                    c_btn1, c_btn2 = st.columns(2)
                    if c_btn1.button("🚫 Suspender Acceso"):
                        supabase.table("usuarios").update({"activo": False}).eq("usuario", user_sel).execute()
                        st.rerun()
                    if c_btn2.button("✅ Reactivar Acceso"):
                        supabase.table("usuarios").update({"activo": True}).eq("usuario", user_sel).execute()
                        st.rerun()
