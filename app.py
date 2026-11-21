"""PY-F1Q: панель над kino.db (films, views, festival_shows)."""
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

DB = Path(__file__).parent / "kino.db"
KOD = "PY-F1Q"
VSI = "Усі кінотеатри"
ROK_SLICE = 1990

st.set_page_config(page_title=f"{KOD} · Кіно", layout="wide")


@st.cache_resource
def zyednannya() -> sqlite3.Connection:
    conn = sqlite3.connect(DB, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@st.cache_data
def dovidnyky():
    conn = zyednannya()
    kina = [r[0] for r in conn.execute("SELECT DISTINCT cinema FROM views ORDER BY cinema")]
    festyvali = [r[0] for r in conn.execute(
        "SELECT DISTINCT festival FROM festival_shows ORDER BY festival")]
    rik_min, rik_max, t_min, t_max = conn.execute(
        "SELECT MIN(year), MAX(year), MIN(duration_min), MAX(duration_min) FROM films"
    ).fetchone()
    filmy = {r[0]: f"{r[1]} ({r[2]})" for r in conn.execute(
        "SELECT id, title, year FROM films ORDER BY title")}
    return kina, festyvali, rik_min, rik_max, t_min, t_max, filmy


@st.cache_data
def zavantazhyty(rik_vid, rik_do, kino, t_vid, t_do, festyvali):
    params = []

    v_where = ""
    if kino != VSI:
        v_where = "WHERE cinema = ?"
        params.append(kino)

    s_where = ""
    mist = ""
    if festyvali:
        mist = ", ".join("?" * len(festyvali))
        s_where = f"WHERE festival IN ({mist})"
        params.extend(festyvali)

    umovy = ["f.year BETWEEN ? AND ?", "f.duration_min BETWEEN ? AND ?"]
    params.extend([rik_vid, rik_do, t_vid, t_do])
    if festyvali:
        umovy.append(f"f.id IN (SELECT film_id FROM festival_shows WHERE festival IN ({mist}))")
        params.extend(festyvali)

    zapyt = f"""
    SELECT f.title, f.year, f.director, f.duration_min,
           COALESCE(v.glyadachiv, 0) AS glyadachiv,
           COALESCE(s.pokaziv, 0)    AS pokaziv
    FROM films AS f
    LEFT JOIN (SELECT film_id, SUM(viewers) AS glyadachiv
               FROM views {v_where} GROUP BY film_id) AS v ON v.film_id = f.id
    LEFT JOIN (SELECT film_id, COUNT(*) AS pokaziv
               FROM festival_shows {s_where} GROUP BY film_id) AS s ON s.film_id = f.id
    WHERE {" AND ".join(umovy)}
    ORDER BY f.title
    """
    return pd.read_sql(zapyt, zyednannya(), params=params)


st.title(f"{KOD} · Кіно: панель над базою даних")

kina, festyvali_vsi, rik_min, rik_max, t_min, t_max, filmy_dict = dovidnyky()

if "dodano" not in st.session_state:
    st.session_state["dodano"] = 0
    st.session_state["ostanniy"] = None

with st.sidebar:
    st.header("Фільтри")
    kino = st.selectbox("Кінотеатр", [VSI] + kina)
    tryv = st.slider("Тривалість фільму, хв", t_min, t_max, (t_min, t_max))
    obrani = st.multiselect(
        "Фестиваль (festival_shows)", festyvali_vsi,
        help="Порожній вибір — без фільтра",
    )
    rik = st.slider("Роки випуску", rik_min, rik_max, (rik_min, min(ROK_SLICE, rik_max)))
    st.caption(f"Записів додано за цю вкладку: {st.session_state['dodano']}")

df = zavantazhyty(rik[0], rik[1], kino, tryv[0], tryv[1], tuple(obrani))

c1, c2 = st.columns(2)
c1.metric("Рядків у festival_shows (поточний вибір)", int(df["pokaziv"].sum()))
c2.metric("Фільмів у вибірці", len(df))

tab_dani, tab_grafiky, tab_forma = st.tabs(["Дані", "Графіки", "Додати показ"])

with tab_dani:
    if df.empty:
        st.info("За цими фільтрами фільмів немає. Змініть фільтри в бічній панелі.")
    else:
        st.dataframe(df, width="stretch")

with tab_grafiky:
    if df.empty:
        st.info("Немає даних для графіків: фільтри дали порожню вибірку.")
    else:
        st.subheader("Топ-10 фільмів за кількістю фестивальних показів")
        top = df[df["pokaziv"] > 0].nlargest(10, "pokaziv").set_index("title")["pokaziv"]
        if top.empty:
            st.info("У цій вибірці немає жодного фестивального показу.")
        else:
            st.bar_chart(top)

        st.subheader("Рік випуску проти сумарних глядачів")
        fig = px.scatter(
            df, x="year", y="glyadachiv", hover_name="title",
            labels={"year": "Рік випуску", "glyadachiv": "Сумарні глядачі"},
        )
        st.plotly_chart(fig, width="stretch")

with tab_forma:
    if st.session_state["ostanniy"]:
        st.success(f"Останній доданий запис: {st.session_state['ostanniy']}")

    with st.form("dodaty"):
        film_id = st.selectbox("Фільм", list(filmy_dict), format_func=lambda i: filmy_dict[i])
        festival = st.text_input("Фестиваль")
        city = st.text_input("Місто")
        seats = st.number_input("Кількість місць", min_value=1, value=100, step=10)
        nadislano = st.form_submit_button("Додати")

    if nadislano:
        if not festival.strip() or not city.strip():
            st.error("Фестиваль і місто не можуть бути порожніми.")
        else:
            try:
                with zyednannya() as conn:
                    conn.execute(
                        "INSERT INTO festival_shows (film_id, festival, city, seats) "
                        "VALUES (?, ?, ?, ?)",
                        (film_id, festival.strip(), city.strip(), int(seats)),
                    )
            except sqlite3.IntegrityError as exc:
                st.error(f"База не прийняла запис: {exc}")
            else:
                st.session_state["dodano"] += 1
                st.session_state["ostanniy"] = (
                    f"{filmy_dict[film_id]} — {festival.strip()}, {city.strip()}"
                )
                st.cache_data.clear()
                st.rerun()
