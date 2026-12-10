# Issues Faced & How We Solved Them (Simple Guide)

This file records the real errors and issues we ran into while building **PropVal Analytics (Assignment 03)** and how each one was fixed—written in simple words for quick reference and viva prep.

---

## 1. Astro Airflow (`astro dev start`) Failed to Build `pandas==2.2.3` (`gcc` missing)
- **What happened:** While running `astro dev start`, the Docker build failed with:
  `Running gcc --version gave [Errno 2] No such file or directory: 'gcc'`.
- **Why:** The Astro Runtime `3.4-1` image uses **Python 3.14**, and older `pandas==2.2.3` / `numpy==2.1.3` did not have prebuilt Linux wheels for Python 3.14. So `pip` tried to compile them from source, which needs `gcc` (not installed in the image).
- **How we fixed it:** Updated `requirements.txt` to `numpy==2.4.4` and `pandas==3.0.2`, which have prebuilt Python 3.14 wheels (`cp314`).

---

## 2. Docker Desktop `metadata.db: read-only file system`
- **What happened:** During `astro dev start`, Docker failed with `commit failed: write .../metadata.db: read-only file system`.
- **Why:** The `C:` drive was very low on free space (~5 GB left), causing Docker Desktop's WSL2 virtual disk (`docker_data.vhdx`) to switch to read-only mode.
- **How we fixed it:** Restarted Docker Desktop to clear the read-only state and freed disk space using `docker system prune -a` and `docker builder prune`.

---

## 3. Airflow DAG 1 `promote_challenger` Failed (`PermissionError: Operation not permitted`)
- **What happened:** In DAG 1 (`retrain_and_promote_pipeline`), `promote_challenger` stayed in `Up For Retry` and `metrics.json` remained at `1.0.0`. The scheduler log showed:
  `PermissionError: [Errno 1] Operation not permitted: '/usr/local/airflow/artifacts/champion/model.joblib'`.
- **Why:** We used `shutil.copy2()`, which tries to copy file timestamps/permissions (`utime`). On Docker Desktop for Windows bind mounts, overwriting a file created on Windows with `utime` is blocked.
- **How we fixed it:** Replaced `shutil.copy2()` with `shutil.copyfile()` (which copies only the file contents) in both `dags/retrain_and_promote_pipeline.py` and `dags/batch_scoring_pipeline.py`.

---

## 4. Champion `model_version` Jumped to `5.0.0`
- **What happened:** After fixing `shutil.copyfile`, `artifacts/champion/metrics.json` showed `"model_version": "5.0.0"` instead of `"2.0.0"`.
- **Why:** Before the fix, DAG 1 had been triggered 4 times, leaving 4 `promote_challenger` tasks waiting in `Up For Retry`. Once the fix was saved, all 4 retried and promoted `1.0.0 → 2.0.0 → 3.0.0 → 4.0.0 → 5.0.0`.
- **How we fixed it:** No code change needed—subsequent fresh runs compare `0.85` vs `0.85` (`ΔR² = 0`) and cleanly take the `keep_current_champion` branch.

---

## 5. Browser `ERR_ADDRESS_INVALID` on `http://0.0.0.0:8000/`
- **What happened:** FastAPI started with `--host 0.0.0.0 --port 8000`, but opening `http://0.0.0.0:8000/` in Chrome gave `ERR_ADDRESS_INVALID`.
- **Why:** On Windows, `0.0.0.0` only tells the server to listen on all network interfaces; it is not a valid address to visit in a browser.
- **How we fixed it:** Opened **`http://127.0.0.1:8000/docs`** (or `http://localhost:8000/docs`) instead.

---

## 6. AWS SageMaker `ResourceLimitExceeded` (`ml.m5.large` quota = 0)
- **What happened:** Calling `estimator.fit()` on `ml.m5.large` failed with `The account-level service limit 'ml.m5.large for training job usage' is 0 Instances`.
- **Why:** New AWS Free Tier accounts have a `0` instance quota for `ml.m5.large` Training Jobs.
- **How we fixed it:** Trained directly inside the Free Tier `ml.t3.medium` SageMaker Notebook, packaged `model.joblib` into `model.tar.gz`, uploaded it to S3, and deployed the Serverless Inference Endpoint using `SKLearnModel` + `ServerlessInferenceConfig`.

---

## 7. SageMaker Notebook `No module named 'joblib'` & `numpy.dtype size changed`
- **What happened:**
  1. `os.system("python sagemaker_train.py ...")` threw `ModuleNotFoundError: No module named 'joblib'`.
  2. Installing packages with `%pip` pulled `numpy 2.x`, causing `ValueError: numpy.dtype size changed, may indicate binary incompatibility`.
- **Why:** `os.system("python ...")` used the system Python instead of the `conda_python3` kernel, and `conda_python3`'s preinstalled libraries were built for `numpy 1.x`.
- **How we fixed it:** Installed `%pip install -q "numpy<2.0" "pandas<2.2" scikit-learn==1.2.2 joblib`, restarted the Jupyter kernel (**Kernel → Restart Kernel**), and called `train()` directly in Python.

---

## 8. EC2 SSH Empty Host & `UNPROTECTED PRIVATE KEY FILE`
- **What happened:**
  1. Running `$EC2_IP = 54.163.22.59` without quotes made `$EC2_IP` empty in PowerShell (`connect to host  port 22: Connection refused`).
  2. Windows SSH rejected `propval-key.pem` with `Permissions for '...propval-key.pem' are too open`.
- **How we fixed it:**
  1. Put quotes around the IP: `$EC2_IP = "54.163.22.59"`.
  2. Restricted `.pem` permissions using `icacls "C:\Users\admin\Downloads\propval-key.pem" /inheritance:r` and `/grant:r "admin:(R)"`.

---

## 9. PowerShell `$EC2_IP:8000` (`http:`) & EC2 Port `8000` `ConnectTimeout`
- **What happened:**
  1. Running `http://$EC2_IP:8000` in PowerShell printed `Running PropVal API checks against: http:` because PowerShell treated `$EC2_IP:` as a drive prefix.
  2. Running `http://54.163.22.59:8000` then gave `httpcore.ConnectTimeout: timed out`, even though `docker ps` showed `propval-api` running on EC2.
- **How we fixed it:**
  1. Passed the literal URL `http://54.163.22.59:8000`.
  2. Opened **Custom TCP port `8000`** (`0.0.0.0/0`) in the EC2 Security Group's Inbound Rules.

---

## Key Commands Explained (What They Are & Why We Used Them)

### A. Astro & Docker Commands
| Command | What It Does | Why We Used It |
| :--- | :--- | :--- |
| `astro dev init --force` | Creates the Astro Airflow project folders (`dags/`, `include/`, `.astro/`, `Dockerfile`). | Sets up local Airflow inside an already non-empty assignment folder without overwriting our PDF/starter kit. |
| `astro dev start` | Builds the Airflow Docker image and starts Postgres, Scheduler, API Server, DAG Processor, and Triggerer. | Launches the local Airflow stack so DAG 1 and DAG 2 can run and be viewed at `http://localhost:8080`. |
| `astro dev ps` | Lists all running Astro Airflow containers and their ports. | Confirms all Airflow services are healthy and running. |
| `docker build -t propval-api:1.0 .` | Packages `app/`, `include/`, `artifacts/`, and `requirements.txt` into a container image named `propval-api:1.0`. | Creates a portable FastAPI container that runs identically on your laptop and on AWS EC2. |
| `docker run -d --name propval-api -p 8000:8000 ...` | Starts the container in the background (`-d`) and maps port `8000` on the host to port `8000` inside the container. | Exposes FastAPI at `http://localhost:8000` (or `http://<EC2_IP>:8000`). `-e INFERENCE_MODE=sagemaker` switches predictions from local `joblib` to SageMaker without changing code. |
| `docker ps` / `docker logs propval-api` | Lists running containers / prints server logs from inside the container. | Checks whether FastAPI started cleanly or crashed on startup. |
| `docker stop propval-api && docker rm propval-api` | Stops and removes the old container. | Needed before starting a new container with updated environment variables (e.g., switching from `local` to `sagemaker` mode). |
| `docker system prune -a` | Deletes unused Docker images, stopped containers, and build cache. | Frees disk space when Docker Desktop's virtual disk (`docker_data.vhdx`) fills up. |

### B. Python, FastAPI & Frontend Commands
| Command | What It Does | Why We Used It |
| :--- | :--- | :--- |
| `python include/ml/load_data.py --output-dir data --seed 42` | Downloads California Housing and saves deterministic 60/20/10/10 CSV splits. | Ensures reproducible data splits (`random_state=42`) before Milestone 1. |
| `uvicorn app.main:app --host 0.0.0.0 --port 8000` | Starts the FastAPI ASGI web server listening on all network interfaces on port `8000`. | Serves the 6 API endpoints locally and generates Swagger UI at `http://127.0.0.1:8000/docs`. |
| `streamlit run frontend/app.py --server.port 8501` | Launches the slim web UI on port `8501`. | Lets you manually test predictions, 422 errors, stats, and hot-reload over HTTP. |
| `python client/test_client.py --base-url ...` | Runs automated HTTP checks against all 6 FastAPI endpoints. | Proves every endpoint (including HTTP 422 validation) passes both locally and on EC2. |

### C. Git & GitHub Commands
| Command | What It Does | Why We Used It |
| :--- | :--- | :--- |
| `git init -b main` | Creates a new Git repository in `Assignment03_MLOps` with `main` as the branch. | Separates this assignment from the parent folder's Git repo so it can be submitted cleanly. |
| `git add ...` & `git commit -m "..."` | Stages selected files and saves a milestone snapshot in Git history. | Meets the requirement for clean incremental commits per milestone (while `.gitignore` blocks `.csv` and `.joblib`). |
| `git remote add origin <url>` & `git push -u origin main` | Links your local repo to GitHub and uploads your commits. | Makes your code public so EC2 can `git clone` it and graders can inspect it. |

### D. EC2, SSH, SCP & Windows Permission Commands
| Command | What It Does | Why We Used It |
| :--- | :--- | :--- |
| `icacls "...propval-key.pem" /inheritance:r` & `/grant:r "admin:(R)"` | Removes inherited permissions on the `.pem` key file and grants read-only access only to your user (`admin`). | Windows OpenSSH refuses to connect if a private key is readable by other accounts. |
| `ssh -i "...propval-key.pem" ubuntu@54.163.22.59` | Opens a remote terminal session inside your Ubuntu EC2 server using your private key. | Lets you install Docker, clone your repo, and run containers on AWS EC2. |
| `scp -i "...propval-key.pem" -r artifacts/champion ubuntu@54.163.22.59:~/mlops_AWS_deployment/artifacts/` | Securely copies files/folders from your Windows laptop to EC2 over SSH. | `artifacts/champion/` is excluded from Git (`.gitignore`), so `scp` transfers the trained Champion model to EC2. |
| `sudo usermod -aG docker ubuntu && newgrp docker` | Adds the `ubuntu` user to the `docker` group and applies it immediately. | Allows running `docker build` and `docker run` on EC2 without typing `sudo` every time. |
| `curl.exe -X POST "<LAMBDA_URL>" -H "Content-Type: application/json" -d "..."` | Sends an HTTP `POST` request with a JSON body from PowerShell (`curl.exe` avoids PowerShell's `Invoke-WebRequest` alias). | Tests the AWS Lambda Function URL with both valid and invalid payloads. |
