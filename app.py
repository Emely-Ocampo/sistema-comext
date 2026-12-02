import streamlit as st
import pandas as pd
from supabase import create_client, Client
from modulo1 import mostrar_modulo1

st.set_page_config(page_title="Dashboard Logística y ComExt", page_icon="🚢", layout="wide")

def get_supabase() -> Client:
    url = str(st.secrets["SUPABASE_URL"]).strip().strip('"').strip("'")
    key = str(st.secrets["SUPABASE_KEY"]).strip().strip('"').strip("'")
    return create_client(url, key)

supabase = get_supabase()

if "autenticado" not in st.session_state:
    st.session_state.autenticado = False
    st.session_state.usuario_actual = None

# --- LOGIN ---
if not st.session_state.autenticado:
    col1, col2, col3 = st.columns([1, 1.5, 1])
    with col2:
        st.title("🚢 Sistema de Comercio Exterior")
        st.subheader("Acceso Restringido")
        with st.form("login_form"):
            user_input = st.text_input("Usuario").strip().lower()
            pass_input = st.text_input("Contraseña", type="password")
            if st.form_submit_button("Ingresar al Sistema", use_container_width=True):
                res = supabase.table("usuarios").select("*").eq("usuario", user_input).eq("password", pass_input).execute()
                if res.data and len(res.data) > 0:
                    user_db = next(iter(res.data))
                    if not user_db["activo"]:
                        st.error("🚫 Cuenta suspendida. Contacta a la Administradora.")
                    else:
                        st.session_state.autenticado = True
                        st.session_state.usuario_actual = user_db
                        st.rerun()
                else:
                    st.error("❌ Usuario o contraseña incorrectos.")
    st.stop()

user = st.session_state.usuario_actual

with st.sidebar:
    st.title("🛃 Menú ComExt")
    st.write(f"👤 **{user['nombre']}**")
    st.caption(f"Nivel: **{user['rol']}**")
    st.divider()
    opcion = st.radio("Módulos:", [
        "📊 Tablero General",
        "🏢 Catálogo de Proveedores",
        "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo",
        "📑 Módulo 2: Despacho y Auditoría",
        "💰 Módulo 3: Prorrateo y Costo Real",
        "🔐 Administración de Usuarios"
    ])
    st.divider()
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state.autenticado = False
        st.session_state.usuario_actual = None
        st.rerun()

# --- 1. TABLERO ---
if opcion == "📊 Tablero General":
    st.title("📊 Dashboard de Operaciones de Importación")
    provs = supabase.table("proveedores").select("id").execute()
    imps = supabase.table("importaciones").select("*").order("id").execute()
    c1, c2, c3 = st.columns(3)
    c1.metric("Proveedores Registrados", len(provs.data))
    c2.metric("Importaciones Activas", len(imps.data))
    c3.metric("Etiquetas Aprobadas", len([i for i in imps.data if i.get("etiqueta_aprobada")]))
    if imps.data:
        df_imp = pd.DataFrame(imps.data)
        st.dataframe(df_imp[["referencia", "regimen", "incoterm", "moneda", "estatus_modulo1", "etiqueta_aprobada", "impuestos_estimados_mxn"]], use_container_width=True, hide_index=True)
        if user["rol"] == "ADMIN":
            with st.expander("🗑️ Administrar / Eliminar Referencias de Prueba"):
                refs = [i["referencia"] for i in imps.data]
                col_del1, col_del2 = st.columns([2, 1])
                ref_borrar = col_del1.selectbox("Selecciona la referencia a eliminar:", refs)
                if col_del2.button("🗑️ Eliminar Pedido", type="primary", use_container_width=True):
                    supabase.table("importaciones").delete().eq("referencia", ref_borrar).execute()
                    st.success(f"✅ Referencia {ref_borrar} eliminada.")
                    st.rerun()

# --- 2. PROVEEDORES ---
elif opcion == "🏢 Catálogo de Proveedores":
    st.title("🏢 Catálogo de Proveedores Extranjeros")
    t1, t2 = st.tabs(["📋 Lista de Proveedores", "➕ Registrar Nuevo Proveedor"])
    with t1:
        res = supabase.table("proveedores").select("*").order("id", desc=True).execute()
        if res.data:
            cols = ["razon_social", "tax_id_vat", "pais", "direccion_completa", "banco_nombre", "cuenta_iban", "codigo_swift", "moneda_pago"]
            st.dataframe(pd.DataFrame(res.data)[cols], use_container_width=True, hide_index=True)
    with t2:
        with st.form("form_proveedor", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            razon = c1.text_input("Razón Social *")
            tax_id = c2.text_input("RFC / Tax ID / VAT *")
            pais = c3.text_input("País *")
            direccion = st.text_input("Dirección Completa *")
            b1, b2, b3, b4 = st.columns(4)
            banco = b1.text_input("Banco *")
            cuenta = b2.text_input("Cuenta / IBAN *")
            swift = b3.text_input("SWIFT / BIC *")
            moneda = b4.selectbox("Moneda", ["USD", "EUR", "CNY", "MXN", "CAD"])
            if st.form_submit_button("💾 Guardar Proveedor", use_container_width=True):
                if razon and tax_id and pais and direccion and banco and cuenta and swift:
                    supabase.table("proveedores").insert({
                        "razon_social": razon, "tax_id_vat": tax_id, "pais": pais,
                        "direccion_completa": direccion, "banco_nombre": banco,
                        "cuenta_iban": cuenta, "codigo_swift": swift, "moneda_pago": moneda,
                        "creado_por": user["usuario"]
                    }).execute()
                    st.success("✅ Proveedor guardado.")
                    st.rerun()
                else:
                    st.error("⚠️ Llena todos los campos con *.")

# --- 3. MÓDULO 1 ---
elif opcion == "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo":
    mostrar_modulo1(supabase, user)

# --- 4. MÓDULO 2 ---
elif opcion == "📑 Módulo 2: Despacho y Auditoría":
    st.title("📑 Módulo 2: Expediente Aduanal y Auditoría")
    st.info("🚧 Siguiente fase: Carga de Pedimento, COVE, BL y auditoría de faltantes.")

# --- 5. MÓDULO 3 ---
elif opcion == "💰 Módulo 3: Prorrateo y Costo Real":
    st.title("💰 Módulo 3: Prorrateo Automático (Landed Cost)")
    if user["rol"] != "ADMIN":
        st.error("🔒 Candado exclusivo para Administradora.")
    else:
        st.info("🚧 Fase final: Cálculo automático de costo real por SKU.")

# --- 6. USUARIOS ---
elif opcion == "🔐 Administración de Usuarios":
    st.title("🔐 Control de Usuarios y Permisos")
    if user["rol"] != "ADMIN":
        st.error("🔒 Solo la Administradora puede gestionar usuarios.")
    else:
        col_izq, col_der = st.columns([1, 1.5])
        with col_izq:
            with st.form("nuevo_usuario", clear_on_submit=True):
                n_nombre = st.text_input("Nombre completo")
                n_user = st.text_input("Usuario").strip().lower()
                n_pass = st.text_input("Contraseña", type="password")
                n_rol = st.selectbox("Rol", ["OPERATIVO", "ADMIN"])
                if st.form_submit_button("Crear Usuario", use_container_width=True) and n_nombre and n_user and n_pass:
                    try:
                        supabase.table("usuarios").insert({"usuario": n_user, "password": n_pass, "nombre": n_nombre, "rol": n_rol, "activo": True}).execute()
                        st.success(f"✅ Usuario '{n_user}' creado.")
                        st.rerun()
                    except Exception:
                        st.error("⚠️ Usuario ya existe.")
        with col_der:
            u_db = supabase.table("usuarios").select("id, usuario, nombre, rol, activo").order("id").execute()
            if u_db.data:
                st.dataframe(pd.DataFrame(u_db.data), use_container_width=True, hide_index=True)
                u_sel = st.selectbox("Usuario:", [u["usuario"] for u in u_db.data if u["usuario"] != "emely"])
                if u_sel:
                    b1, b2 = st.columns(2)
                    if b1.button("🚫 Suspender"):
                        supabase.table("usuarios").update({"activo": False}).eq("usuario", u_sel).execute()
                        st.rerun()
                    if b2.button("✅ Reactivar"):
                        supabase.table("usuarios").update({"activo": True}).eq("usuario", u_sel).execute()
                        st.rerun()
