"""
PropVal Analytics — Slim Streamlit Frontend Card
================================================
Communicates strictly with the FastAPI server over HTTP (API_BASE_URL).
Never imports joblib or loads model artifacts directly.
"""

from __future__ import annotations

import os

import httpx
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(page_title="PropVal Analytics", page_icon="🏠", layout="centered")
st.title("🏠 PropVal Analytics — Housing Valuation")
st.caption(f"Connected to FastAPI backend: `{API_BASE_URL}`")

# --- Section 1: Single Property Prediction ---
st.subheader("1. Property Valuation Predictor")
col1, col2 = st.columns(2)
with col1:
    med_inc = st.number_input("MedInc (Median Income)", value=8.3252, format="%.4f")
    house_age = st.number_input("HouseAge (Years)", value=41.0, format="%.1f")
    ave_rooms = st.number_input("AveRooms (Avg Rooms)", value=6.9841, format="%.4f")
    ave_bedrms = st.number_input("AveBedrms (Avg Bedrooms)", value=1.0238, format="%.4f")
with col2:
    population = st.number_input("Population", value=322.0, format="%.1f")
    ave_occup = st.number_input("AveOccup (Avg Occupancy)", value=2.5556, format="%.4f")
    latitude = st.number_input("Latitude", value=37.88, format="%.4f")
    longitude = st.number_input("Longitude", value=-122.23, format="%.4f")

if st.button("Predict", type="primary"):
    payload = {
        "MedInc": med_inc,
        "HouseAge": house_age,
        "AveRooms": ave_rooms,
        "AveBedrms": ave_bedrms,
        "Population": population,
        "AveOccup": ave_occup,
        "Latitude": latitude,
        "Longitude": longitude,
    }
    try:
        resp = httpx.post(f"{API_BASE_URL}/predict", json=payload, timeout=10.0)
        if resp.status_code == 200:
            data = resp.json()
            st.success(
                f"**Predicted Median House Value:** `${data['predicted_median_value'] * 100_000:,.2f}` "
                f"(`{data['predicted_median_value']}` x $100k)"
            )
            st.info(
                f"Model Version: `v{data['model_version']}` | "
                f"Latency: `{data['latency_ms']} ms` | "
                f"Source: `{data['inference_source']}`"
            )
        else:
            st.error(f"HTTP {resp.status_code} Validation/Server Error:\n{resp.text}")
    except httpx.RequestError as exc:
        st.error(f"Could not reach FastAPI backend at {API_BASE_URL}: {exc}")

st.divider()

# --- Section 2: Model & Batch Stats Card ---
st.subheader("2. Model & Batch Stats Card")
if st.button("Refresh Stats"):
    st.rerun()

try:
    info_resp = httpx.get(f"{API_BASE_URL}/model/info", timeout=5.0)
    stats_resp = httpx.get(f"{API_BASE_URL}/stats", timeout=5.0)

    if info_resp.status_code == 200 and stats_resp.status_code == 200:
        info = info_resp.json()
        stats = stats_resp.json()

        m1, m2, m3 = st.columns(3)
        m1.metric("Champion Version", f"v{info['model_version']}")
        m2.metric("Held-Out R²", f"{info['r2']:.4f}")
        m3.metric("API Predictions Served", stats["total_predictions_served"])

        st.write(
            f"**Model Family:** `{info['model_family']}` | "
            f"**RMSE:** `{info['rmse']}` | **MAE:** `{info['mae']}` | "
            f"**Mean API Latency:** `{stats['mean_latency_ms']} ms`"
        )
        if stats.get("batch_stats"):
            st.write("**Latest Airflow Batch Scoring Summary:**")
            st.json(stats["batch_stats"])
    else:
        st.warning("Unable to load model info or stats from FastAPI.")
except httpx.RequestError as exc:
    st.error(f"FastAPI unreachable: {exc}")

st.divider()

# --- Section 3: Live Model Reload ---
st.subheader("3. Champion Model Hot-Reload")
if st.button("Reload Champion Model"):
    try:
        reload_resp = httpx.post(f"{API_BASE_URL}/model/reload", timeout=10.0)
        if reload_resp.status_code == 200:
            r = reload_resp.json()
            st.success(
                f"Reloaded! Previous: `v{r['previous_model_version']}` → "
                f"Active: `v{r['new_model_version']}`"
            )
        else:
            st.error(f"Reload failed (HTTP {reload_resp.status_code}): {reload_resp.text}")
    except httpx.RequestError as exc:
        st.error(f"FastAPI unreachable: {exc}")
