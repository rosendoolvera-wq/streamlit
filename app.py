import streamlit as st
import pandas as pd
import psycopg2
from google.cloud import firestore
from google.oauth2 import service_account

# Configuración inicial de la página
st.set_page_config(page_title="Dashboard de Filmes - Netflix", layout="wide")

# ==============================================================================
# 1. CONEXIONES A BASES DE DATOS (FIRESTORE Y POSTGRESQL)
# ==============================================================================

@st.cache_resource
def init_firestore():
    """Inicializa y retorna el cliente de Firestore usando st.secrets."""
    firebase_creds = dict(st.secrets["firebase"])
    creds = service_account.Credentials.from_service_account_info(firebase_creds)
    return firestore.Client(credentials=creds, project=firebase_creds["project_id"])

def get_postgres_connection():
    """Establece y retorna una conexión a PostgreSQL en Aiven."""
    pg_creds = st.secrets["postgres"]
    return psycopg2.connect(
        host=pg_creds["host"],
        port=pg_creds["port"],
        dbname=pg_creds["dbname"],
        user=pg_creds["user"],
        password=pg_creds["password"],
        sslmode="require"
    )

db = init_firestore()

# ==============================================================================
# 2. FUNCIONES DE CONSULTA Y MANIPULACIÓN DE DATOS
# ==============================================================================

def load_movies_data() -> pd.DataFrame:
    """Lee todos los registros de la colección 'movies' en Firestore y devuelve un DataFrame."""
    docs = db.collection("movies").stream()
    movies_list = []
    for doc in docs:
        movie = doc.to_dict()
        movies_list.append(movie)
    
    df = pd.DataFrame(movies_list)
    # Asegurar orden consistente de columnas si hay datos
    expected_cols = ["name", "genre", "director", "company"]
    if not df.empty:
        for col in expected_cols:
            if col not in df.columns:
                df[col] = ""
        df = df[expected_cols]
    else:
        df = pd.DataFrame(columns=expected_cols)
    return df

def filter_by_title(df: pd.DataFrame, title_query: str) -> pd.DataFrame:
    """Filtra filmes cuyo título contenga la cadena buscada (insensible a mayúsculas/minúsculas)."""
    if df.empty or not title_query:
        return pd.DataFrame(columns=df.columns)
    return df[df["name"].str.contains(title_query, case=False, na=False)]

def filter_by_director(df: pd.DataFrame, director_name: str) -> pd.DataFrame:
    """Filtra los filmes realizados por el director seleccionado."""
    if df.empty or not director_name:
        return pd.DataFrame(columns=df.columns)
    return df[df["director"] == director_name]

def insert_movie_firestore(name: str, genre: str, director: str, company: str):
    """Inserta un nuevo documento en la colección 'movies' de Firestore."""
    db.collection("movies").add({
        "name": name.strip(),
        "genre": genre.strip(),
        "director": director.strip(),
        "company": company.strip()
    })

def insert_guest_comment(email: str, comment: str):
    """Inserta un nuevo comentario en la tabla 'people' de PostgreSQL."""
    conn = get_postgres_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO people (email, comment) VALUES (%s, %s);",
                (email.strip(), comment.strip())
            )
        conn.commit()
    finally:
        conn.close()

def fetch_guest_comments() -> pd.DataFrame:
    """Recupera todos los registros de la tabla 'people' en PostgreSQL."""
    conn = get_postgres_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT email, comment FROM people;")
            rows = cur.fetchall()
        return pd.DataFrame(rows, columns=["Email", "Comentario"])
    finally:
        conn.close()

# ==============================================================================
# 3. CARGA INICIAL DEL DATASET BASE
# ==============================================================================
df_movies = load_movies_data()

# ==============================================================================
# 4. INTERFAZ DE USUARIO (SIDEBAR Y ÁREA PRINCIPAL)
# ==============================================================================

st.title("🎬 Dashboard Interactivo de Filmes")
st.markdown("Explora el catálogo almacenado en **Cloud Firestore** y deja tu firma en nuestro libro de visitas en **PostgreSQL**.")

# --- SIDEBAR: 1. Mostrar todos los filmes ---
st.sidebar.header("Catálogo de Filmes")
show_all = st.sidebar.checkbox("Mostrar todos los filmes")

# --- SIDEBAR: 2. Búsqueda por título ---
st.sidebar.subheader("Buscar filme por título")
search_title = st.sidebar.text_input("Título del filme:")
btn_search_title = st.sidebar.button("Buscar filmes")

# --- SIDEBAR: 3. Filtrar por director ---
st.sidebar.subheader("Filtrar por director")
directors_list = sorted(df_movies["director"].dropna().unique().tolist()) if not df_movies.empty else []
selected_director = st.sidebar.selectbox("Seleccionar director:", directors_list)
btn_filter_director = st.sidebar.button("Filtrar director")

# --- SIDEBAR: 4. Formulario para insertar nuevo filme en Firestore ---
st.sidebar.markdown("---")
st.sidebar.header("Nuevo filme")
with st.sidebar.form("form_new_movie", clear_on_submit=True):
    new_name = st.text_input("Name:")
    new_genre = st.text_input("Genre:")
    new_director = st.text_input("Director:")
    new_company = st.text_input("Company:")
    submitted_movie = st.form_submit_button("Crear nuevo filme")

    if submitted_movie:
        if new_name and new_genre and new_director and new_company:
            try:
                insert_movie_firestore(new_name, new_genre, new_director, new_company)
                st.sidebar.success(f"Filme '{new_name}' registrado correctamente.")
                st.rerun()
            except Exception as e:
                st.sidebar.error(f"Error al insertar en Firestore: {e}")
        else:
            st.sidebar.warning("Por favor completa todos los campos del filme.")

# --- SIDEBAR: 5. Libro de visitas (PostgreSQL) ---
st.sidebar.markdown("---")
st.sidebar.header("Libro de visitas")
with st.sidebar.form("form_guestbook", clear_on_submit=True):
    guest_email = st.text_input("Correo electrónico (Email):")
    guest_comment = st.text_area("Comentario:")
    submitted_comment = st.form_submit_button("Registrar comentario")

    if submitted_comment:
        if guest_email and guest_comment:
            try:
                insert_guest_comment(guest_email, guest_comment)
                st.sidebar.success("¡Comentario guardado en PostgreSQL!")
            except Exception as e:
                st.sidebar.error(f"Error al guardar comentario: {e}")
        else:
            st.sidebar.warning("Ingresa tu correo y comentario.")

btn_view_comments = st.sidebar.button("Visualizar comentarios")

# ==============================================================================
# 5. RENDERIZADO DE RESULTADOS EN EL PANEL PRINCIPAL
# ==============================================================================

# 1. Checkbox: Todos los filmes
if show_all:
    st.header("Todos los filmes")
    st.write(f"Total de filmes registrados: **{len(df_movies)}**")
    st.dataframe(df_movies, use_container_width=True)

# 2. Búsqueda por título
if btn_search_title:
    st.header(f"Resultados de búsqueda para: '{search_title}'")
    df_searched = filter_by_title(df_movies, search_title)
    st.write(f"Total de filmes encontrados: **{len(df_searched)}**")
    st.dataframe(df_searched, use_container_width=True)

# 3. Filtro por director
if btn_filter_director:
    st.header(f"Filmes dirigidos por: {selected_director}")
    df_director = filter_by_director(df_movies, selected_director)
    st.write(f"Total de filmes encontrados: **{len(df_director)}**")
    st.dataframe(df_director, use_container_width=True)

# 4. Visualización de comentarios de PostgreSQL
if btn_view_comments:
    st.header("📖 Comentarios de Visitantes (Libro de Visitas)")
    try:
        df_comments = fetch_guest_comments()
        if not df_comments.empty:
            st.dataframe(df_comments, use_container_width=True)
        else:
            st.info("Aún no hay comentarios registrados en el libro de visitas.")
    except Exception as e:
        st.error(f"Error al consultar PostgreSQL: {e}")
