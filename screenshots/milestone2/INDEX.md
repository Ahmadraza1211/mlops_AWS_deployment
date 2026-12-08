# Milestone 2 — Screenshot Evidence (captured 2026-12-05)

All captures are real: terminal windows running the shown command, and Chrome driving the live Swagger UI / Streamlit app.
Champion served: **v5.0.0 (HistGradientBoostingRegressor, R² 0.85)**.

| Report item | File | Shows |
| :--- | :--- | :--- |
| (a) Uvicorn logs | `a1_uvicorn_startup.png` | `uvicorn app.main:app --host 0.0.0.0 --port 8000` → lifespan loads Champion v5.0.0 |
| (a) Swagger `/docs` | `a2_swagger_docs_endpoints.png` | All 6 endpoints + Pydantic schemas |
| (a) Swagger try-it-out | `a3_swagger_predict_try_it_out.png` | `POST /predict` → 200, exact response contract |
| (a) Uvicorn logs (traffic) | `a4_uvicorn_request_logs.png` | 200s, 422s, `Reloaded Champion model: v5.0.0 -> v5.0.0` |
| (b) Frontend running | `b0_streamlit_terminal.png` | `streamlit run frontend/app.py --server.port 8501` ⚠️ crop the *External URL* line (public IP) |
| (b) Test 1 — valid | `b1_frontend_valid_prediction.png` | $433,070 (4.3307), v5.0.0, latency, source local |
| (b) Test 2 — invalid | `b2_frontend_invalid_422.png` | `MedInc = -1` → HTTP 422 "Input should be greater than 0" |
| (b) Test 3 — stats | `b3_frontend_stats_card.png` | Counter 8 → 11 after predictions + Airflow batch summary (2064 records) |
| (b) Test 4 — reload | `b4_frontend_reload_champion.png` | "Reloaded! Previous: v5.0.0 → Active: v5.0.0" |
| (c) Test client | `c_test_client_all_pass.png` | 9 × PASS → `ALL CHECKS PASSED` |
| (c) Async audit log | `c2_async_audit_log.png` | `artifacts/prediction_log.jsonl` lines written by BackgroundTasks |
| (d) Docker build | `d1_docker_build.png` | `docker build -t propval-api:1.0 .` (cached rebuild) + 686 MB image |
| (d) Container start | `d2_docker_container_logs_startup.png` | `docker run -p 8000:8000 ...` → Champion v5.0.0 loaded in container |
| (d) Container `/predict` | `d3_docker_container_predict.png` | `docker ps` (Up, 8000→8000), `whoami` → `appuser` (non-root), valid `/predict` |
| (d) Client vs container | `d4_docker_container_test_client.png` | 9 × PASS against the container |
| (d) Container logs | `d5_docker_container_request_logs.png` | Container-side request log |

## Table 2 — FastAPI Endpoint Verification Matrix (local uvicorn, `c_test_client_all_pass.png`)

| Endpoint | Method | Test Case Description | Expected Status | Actual Status | Latency (ms) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `/health` | GET | Server readiness and active model verification | 200 OK | 200 OK | 33.20 |
| `/predict` | POST | Valid single property input record | 200 OK | 200 OK | 176.36 (first) / 67.69 / 65.39 |
| `/predict` | POST | Invalid feature value (`MedInc = -1.5`) | 422 Unprocessable | 422 Unprocessable | 8.30 |
| `/predict/batch` | POST | Valid multi-record payload (3 items) | 200 OK | 200 OK | 37.06 |
| `/model/info` | GET | Fetch champion metadata and R² | 200 OK | 200 OK | 4.69 |
| `/stats` | GET | Serving statistics + Airflow summary | 200 OK | 200 OK | 10.85 |
| `/model/reload` | POST | Hot reload of champion artifact | 200 OK | 200 OK | 81.36 |

Container run (`d4`): 43.78 / 91.08 / 50.59 / 96.64 / 11.83 / 17.37 / 172.85 ms (same order), all as expected.
