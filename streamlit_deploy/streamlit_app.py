import json
from datetime import datetime, timedelta
import os
import urllib.parse
import urllib.request

import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="AirWatch North India", page_icon="🌫️", layout="wide")

HERE = os.path.dirname(os.path.abspath(__file__))
API = "https://air-quality-api.open-meteo.com/v1/air-quality"
CITIES = {"Delhi": (28.6139, 77.2090), "Ludhiana": (30.9010, 75.8573),
          "Amritsar": (31.6340, 74.8723), "Patiala": (30.3398, 76.3869),
          "Chandigarh": (30.7333, 76.7794), "Jalandhar": (31.3260, 75.5762)}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
NAMES = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]
COLORS = {"Good": "#1faa59", "Satisfactory": "#86c440", "Moderate": "#f2c230",
          "Poor": "#f08a24", "Very Poor": "#e0412f", "Severe": "#9b1c2c"}
CAT_SCALE = alt.Scale(domain=NAMES, range=[COLORS[n] for n in NAMES])
LIMITS = {"PM2.5": [30, 60, 90, 120, 250], "PM10": [50, 100, 250, 350, 430]}
LIGHT_TEXT = {"Good", "Very Poor", "Severe"}
ADVICE = {
    "Good": "Air quality is good and poses little or no risk.",
    "Satisfactory": "Minor breathing discomfort possible for sensitive people.",
    "Moderate": "Breathing discomfort likely for people with lung or heart disease, children and older adults.",
    "Poor": "Breathing discomfort for most people on prolonged exposure. Limit outdoor exertion.",
    "Very Poor": "Respiratory illness likely on prolonged exposure. Sensitive groups should stay indoors.",
    "Severe": "Serious health impact even on healthy people. Avoid outdoor activity.",
}


def category(param, value):
    for limit, name in zip(LIMITS[param], NAMES):
        if value <= limit:
            return name
    return "Severe"


def badge(cat):
    txt = "#ffffff" if cat in LIGHT_TEXT else "#101828"
    return ("<span style='background:%s;color:%s;padding:2px 10px;border-radius:12px;"
            "font-size:12px;font-weight:600'>%s</span>" % (COLORS[cat], txt, cat))


@st.cache_data(ttl=600, show_spinner="Fetching live air quality...")
def fetch_live():
    rows, errors = [], []

    def get(params):
        url = API + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "airwatch-student-project/1.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)

    for city, (lat, lon) in CITIES.items():
        base = {"latitude": lat, "longitude": lon, "current": "pm2_5,pm10,us_aqi", "timezone": "GMT"}
        try:
            try:
                data = get(dict(base, hourly="pm2_5,pm10", past_days=1, forecast_days=1))
            except Exception:
                data = get(base)
            cur = data["current"]
            cur_dt = datetime.strptime(cur["time"], "%Y-%m-%dT%H:%M")
            pts = {}
            h = data.get("hourly") or {}
            for t, a, b in zip(h.get("time", []), h.get("pm2_5", []), h.get("pm10", [])):
                dt = datetime.strptime(t, "%Y-%m-%dT%H:%M")
                if cur_dt - timedelta(hours=3) <= dt <= cur_dt and a is not None and b is not None:
                    pts[dt] = (a, b)
            if cur.get("pm2_5") is not None and cur.get("pm10") is not None:
                pts[cur_dt] = (cur["pm2_5"], cur["pm10"])
            if not pts:
                raise ValueError("no PM values returned")
            v = list(pts.values())
            rows.append({"city": city, "pm25": sum(x[0] for x in v) / len(v),
                         "pm10": sum(x[1] for x in v) / len(v), "n": len(v),
                         "us_aqi": cur.get("us_aqi"), "time": cur["time"]})
        except Exception as e:
            errors.append("%s: %s" % (city, e))
    return rows, errors


@st.cache_data
def load_seasonal():
    path = os.path.join(HERE, "seasonal.tsv")
    if not os.path.exists(path):
        return None
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 3:
                continue
            key, avg, n = parts
            city, month = key.split("|")
            rows.append({"city": city, "month": int(month), "avg": float(avg)})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["month_name"] = df["month"].map(lambda m: MONTHS[m - 1])
    df["category"] = df["avg"].map(lambda v: category("PM2.5", v))
    return df


@st.cache_data
def load_forecast():
    path = os.path.join(HERE, "forecast.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


AQI_BP = {
    "PM2.5": [(0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200), (90, 120, 200, 300), (120, 250, 300, 400), (250, 380, 400, 500)],
    "PM10": [(0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200), (250, 350, 200, 300), (350, 430, 300, 400), (430, 510, 400, 500)],
}


def sub_index(param, v):
    for lo, hi, ilo, ihi in AQI_BP[param]:
        if v <= hi:
            return ilo + (v - lo) / (hi - lo) * (ihi - ilo)
    return 500.0


def aqi_category(a):
    for limit, name in zip([50, 100, 200, 300, 400], NAMES):
        if a <= limit:
            return name
    return "Severe"


def city_aqi(r):
    subs = [("PM2.5", sub_index("PM2.5", r["pm25"])), ("PM10", sub_index("PM10", r["pm10"]))]
    return max(subs, key=lambda t: t[1])


def pm_card(col, label, value, param):
    cat = category(param, value)
    with col.container(border=True):
        st.markdown("**%s**" % label)
        st.metric(label, "%.1f µg/m³" % value, label_visibility="collapsed")
        st.markdown(badge(cat), unsafe_allow_html=True)
        st.progress(min(value / LIMITS[param][-1], 1.0))


def live_tab():
    st.subheader("Live air quality")
    st.caption("Modelled estimates (Copernicus CAMS via Open-Meteo), refreshed about every 10 minutes and averaged "
               "over a 3-hour window. They are model estimates on a coarse grid, not ground-station readings, so "
               "they can differ from CPCB monitors. AQI (CPCB) is computed here from PM2.5 and PM10 using CPCB "
               "breakpoints; it is approximate, because the official AQI uses 24-hour averages and more pollutants. "
               "US AQI is the US scale as provided by the source.")
    rows, errors = fetch_live()
    rows = {r["city"]: r for r in rows}
    if not rows:
        st.error("Could not reach the live data source. " + "; ".join(errors)[:200])
        return
    city = st.selectbox("Select a city", [c for c in CITIES if c in rows], key="live_city")
    r = rows[city]
    driver, aqi = city_aqi(r)
    cat = aqi_category(aqi)
    c1, c2, c3 = st.columns(3)
    with c1.container(border=True):
        st.markdown("**AQI (CPCB, approx.)**")
        st.metric("AQI", "%.0f" % aqi, label_visibility="collapsed")
        st.markdown(badge(cat), unsafe_allow_html=True)
        st.progress(min(aqi / 500.0, 1.0))
    pm_card(c2, "PM10", r["pm10"], "PM10")
    pm_card(c3, "PM2.5", r["pm25"], "PM2.5")
    extra = "Main pollutant: %s · %d readings in window · data time (UTC) %s" % (driver, r["n"], r["time"])
    if r["us_aqi"] is not None:
        extra += " · US AQI %.0f (current, source scale)" % r["us_aqi"]
    st.caption(extra)
    st.info(ADVICE[cat])
    with st.expander("Compare all cities"):
        table = pd.DataFrame([{"City": c, "AQI (approx.)": round(city_aqi(x)[1]),
                               "PM2.5 (µg/m³)": round(x["pm25"], 1), "PM10 (µg/m³)": round(x["pm10"], 1)}
                              for c, x in rows.items()]).sort_values("AQI (approx.)", ascending=False)
        st.table(table.set_index("City"))


def components_table():
    st.subheader("Components and where they run")
    df = pd.DataFrame([
        ["Open-Meteo feed", "Fetches PM2.5 and PM10 model estimates for six North Indian cities every 10 minutes", "Hosted app and local pipeline"],
        ["Message queue (SQS API)", "Buffers readings so none are lost while they are processed", "Local, moto simulator"],
        ["Handler (Lambda-style function)", "Validates each reading, stores it, recomputes the 3-hour average, regenerates the page", "Local, moto simulator"],
        ["DynamoDB tables", "Two tables: raw measurements, and the latest 3-hour aggregation per city and pollutant", "Local, moto simulator"],
        ["Object storage (S3 API)", "Holds the generated static HTML page", "Local, moto simulator"],
        ["MapReduce job", "Computes monthly averages from the Kaggle dataset", "Local batch; output file in the repository"],
        ["Forecast model", "Seasonal regression fitted on 2017-2019, one model per city", "Local batch; output file in the repository"],
        ["Dashboard", "Streamlit app (this page) and a Flask REST API in the repository", "Streamlit app: Streamlit Community Cloud. Flask API: local"],
    ], columns=["Component", "Role", "Where it runs"])
    st.table(df.set_index("Component"))
    st.info("In this hosted app the live page reads the Open-Meteo feed directly, and the seasonal and forecast pages read "
            "result files from the repository. The queue, handler, DynamoDB and S3 stages use the AWS service APIs on the "
            "moto simulator and run locally, because the team's AWS account was blocked by an organisation policy. "
            "No real AWS Lambda ran.")


def uplift_table(df):
    p = df.pivot(index="city", columns="month", values="avg").reindex(columns=range(1, 13))
    return ((p[10] + p[11]) / 2) / ((p[7] + p[8]) / 2)


def seasonal_tab():
    df = load_seasonal()
    if df is None or df.empty:
        st.warning("seasonal.tsv was not found in the repository.")
        return
    up = uplift_table(df)
    order = list(up.sort_values(ascending=False, na_position="last").index)
    valid = up.dropna()
    st.subheader("Seasonal PM2.5 patterns, 2015-2020")
    st.caption("Monthly average PM2.5 per city, computed with a MapReduce job (mapper, shuffle/sort, reducer) "
               "over the Kaggle dataset 'Air Quality Data in India (2015-2020)'.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Cities analysed", len(order))
    if not valid.empty:
        top = valid.idxmax()
        c2.metric("Largest Oct-Nov rise (%s)" % top, "%.1f×" % valid[top])
    if "Amritsar" in valid.index:
        c3.metric("Amritsar Oct-Nov rise", "%.1f×" % valid["Amritsar"])
    st.markdown("**Heatmap: monthly average PM2.5 (µg/m³).** Cities are ordered by the Oct-Nov average "
                "divided by the Jul-Aug average.")
    x = alt.X("month_name:O", sort=MONTHS, title=None)
    y = alt.Y("city:N", sort=order, title=None)
    heat = alt.Chart(df).mark_rect().encode(
        x=x, y=y,
        color=alt.Color("category:N", scale=CAT_SCALE, legend=alt.Legend(title="PM2.5 category")),
        tooltip=["city", "month_name", alt.Tooltip("avg:Q", format=".0f", title="PM2.5")])
    text = alt.Chart(df).mark_text(fontSize=10).encode(
        x=x, y=y, text=alt.Text("avg:Q", format=".0f"),
        color=alt.condition(alt.FieldOneOfPredicate(field="category", oneOf=list(LIGHT_TEXT)),
                            alt.value("white"), alt.value("black")))
    st.altair_chart((heat + text).properties(width="container", height=max(300, 22 * len(order))))
    sel = st.selectbox("City profile", order, index=order.index("Delhi") if "Delhi" in order else 0)
    cdf = df[df["city"] == sel]
    px = alt.X("month_name:O", sort=MONTHS, title=None)
    py = alt.Y("avg:Q", title="PM2.5 (µg/m³)")
    line = alt.Chart(cdf).mark_line(color="#9db8ff").encode(x=px, y=py)
    pts = alt.Chart(cdf).mark_circle(size=90).encode(
        x=px, y=py, color=alt.Color("category:N", scale=CAT_SCALE, legend=None),
        tooltip=["month_name", alt.Tooltip("avg:Q", format=".0f", title="PM2.5")])
    st.altair_chart((line + pts).properties(width="container", height=300))
    st.info("PM2.5 rises sharply from the monsoon months to Oct-Nov in most cities. This is consistent with "
            "crop-residue burning in the region, but it also appears in cities far from the burning belt "
            "(for example Kolkata and Mumbai), so the data supports a general seasonal pattern and cannot "
            "isolate stubble burning as the cause. Gaps are months with no readings in the dataset.")


def forecast_tab():
    D = load_forecast()
    if D is None:
        st.warning("forecast.json was not found in the repository.")
        return
    st.subheader("PM2.5 forecast by city and month")
    cities = sorted(D["cities"])
    c1, c2 = st.columns(2)
    city = c1.selectbox("City", cities, index=cities.index("Amritsar") if "Amritsar" in cities else 0,
                        key="fc_city")
    fc = D["cities"][city]["forecast"]
    labels = {f["month"]: pd.to_datetime(f["month"] + "-01").strftime("%B %Y") for f in fc}
    month = c2.selectbox("Month", list(labels), format_func=lambda m: labels[m], key="fc_month")
    f = next(x for x in fc if x["month"] == month)
    cat = category("PM2.5", f["value"])
    avg = sum(x["value"] for x in fc) / len(fc)
    peers = []
    for n in cities:
        v = next((x["value"] for x in D["cities"][n]["forecast"] if x["month"] == month), None)
        if v is not None:
            peers.append((n, v))
    peers.sort(key=lambda t: -t[1])
    rank = [n for n, _ in peers].index(city) + 1
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Expected PM2.5, %s" % labels[month], "%.0f µg/m³" % f["value"])
    m2.metric("Likely range (~95%)", "%.0f - %.0f" % (f["low"], f["high"]))
    m3.metric("Versus %s average" % city, "%+.0f%%" % ((f["value"] / avg - 1) * 100))
    m4.metric("Rank among cities", "#%d of %d" % (rank, len(peers)))
    st.markdown(badge(cat) + " &nbsp; " + ADVICE[cat], unsafe_allow_html=True)
    df = pd.DataFrame(fc)
    df["date"] = pd.to_datetime(df["month"] + "-01")
    df["cat"] = df["value"].map(lambda v: category("PM2.5", v))
    base = alt.Chart(df).encode(x=alt.X("date:T", title=None, axis=alt.Axis(format="%b %Y")))
    band = base.mark_area(opacity=0.25, color="#8b5cf6").encode(
        y=alt.Y("low:Q", title="PM2.5 (µg/m³)"), y2="high:Q")
    line = base.mark_line(color="#8b5cf6", strokeDash=[6, 4]).encode(y="value:Q")
    pts = base.mark_circle(size=90).encode(
        y="value:Q", color=alt.Color("cat:N", scale=CAT_SCALE, legend=None),
        tooltip=[alt.Tooltip("date:T", format="%b %Y"), alt.Tooltip("value:Q", format=".0f")])
    layers = band + line + pts
    ref = D["cities"][city].get("actual") or {}
    if ref:
        rdf = pd.DataFrame({"date": pd.to_datetime([k + "-01" for k in ref]), "value": list(ref.values())})
        layers = layers + alt.Chart(rdf).mark_point(filled=False, size=110, strokeWidth=2, color="#888888").encode(
            x="date:T", y="value:Q")
    st.altair_chart(layers.properties(width="container", height=340))
    st.caption("Dashed line: forecast. Shaded band: approximate 95% range from past model errors. "
               "Hollow dots: the same calendar month in 2019, the last full year in the dataset.")
    ev = D.get("evaluation") or {}
    if ev.get("model_mae") is not None:
        st.markdown("#### How accurate is it?")
        table = pd.DataFrame({
            "Method": ["Seasonal regression, no trend (used)", "Seasonal + trend regression",
                       "Same month, previous year", "Average of that month in training years"],
            "MAE (µg/m³)": [ev.get("model_mae"), ev.get("trend_model_mae"),
                            ev.get("seasonal_naive_mae"), ev.get("month_avg_mae")]})
        st.table(table.set_index("Method"))
        st.caption("Backtest on %s, %s cities. MAE is the average gap between predicted and observed "
                   "monthly PM2.5 (lower is better)." % (ev.get("test_period"), ev.get("n_cities")))
    st.info("This is a seasonal projection, not a prediction of actual future readings. The model learned the "
            "yearly pattern from 2017-2019 and the dataset ends in mid-2020, so months from Dec 2026 assume that "
            "pattern still holds. It cannot know about changes since then, such as weather, policy, new "
            "pollution sources or the COVID-19 period. The accuracy table measures one-year-ahead skill, "
            "not accuracy six years ahead.")


def about_tab():
    st.subheader("Architecture")
    dot = """
    digraph G {
      rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#eef3ff", fontname="Helvetica"];
      feed [label="Open-Meteo API\\n(CAMS model data)"];
      sqs [label="Queue\\n(SQS API)"];
      fn [label="Handler\\n(Lambda-style function)"];
      ddb [label="DynamoDB tables\\nmeasurements, aggregations"];
      s3 [label="S3 results page"];
      api [label="Flask REST API\\n+ dashboard"];
      kag [label="Kaggle CSV\\n(2015-2020)"];
      mr [label="MapReduce\\n(mapper, sort, reducer)"];
      fcm [label="Forecast model\\n(seasonal regression)"];
      web [label="Streamlit app\\n(this site)", fillcolor="#e6f7ec"];
      feed -> sqs -> fn -> ddb; fn -> s3; ddb -> api;
      kag -> mr -> fcm; mr -> web; fcm -> web; feed -> web;
    }
    """
    try:
        st.graphviz_chart(dot)
    except Exception:
        st.code(dot)
    st.markdown(
        "- **Pipeline (run locally):** readings go through a queue to a handler, which stores them in "
        "DynamoDB-style tables and publishes a results page to S3-style storage. These use the AWS service "
        "APIs, run on an AWS simulator (moto), because our AWS account's organization policy blocked SQS, "
        "DynamoDB and Lambda.\n"
        "- **Hosted app (this site):** reads the live feed directly, plus the MapReduce results and the "
        "forecast files, and is deployed on Streamlit Community Cloud.\n"
        "- **Batch analysis:** a MapReduce job (Hadoop Streaming style, run locally with `sort` standing in "
        "for the shuffle phase) over five years of Kaggle data.\n"
        "- **Forecast:** regression on yearly seasonality, validated by a backtest on 2019.")


st.title("AirWatch North India")
st.caption("Cloud-based air quality monitoring, seasonal analysis and forecast · UCS531")
t1, t2, t3, t4 = st.tabs(["Live monitor", "Seasonal analysis", "Forecast", "Architecture"])
with t1:
    live_tab()
with t2:
    seasonal_tab()
with t3:
    forecast_tab()
with t4:
    about_tab()
    components_table()
st.caption("Live data: modelled estimates from Copernicus CAMS via Open-Meteo.com (CC BY 4.0). Historical data: "
           "Kaggle 'Air Quality Data in India (2015-2020)'. Pipeline code adapted from the open-source "
           "RushilDaya/airquality repository.")
