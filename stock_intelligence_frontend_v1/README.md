# front end (Streamlit)

This frontend implements the requested FastAPI endpoints** from the supplied OpenAPI spec and routes source.

## Setup on Windows

From the root of your existing `stockwebapp` repository:

1. Copy the `Frontend/` and `.streamlit/` folders from this package into your repository root (alongside `Backend/`).
2. Set `BACKEND_API_URL=http://127.0.0.1:8000` in your existing root `.env` file.
3. Install packages:

   ```powershell
   py -3.13 -m pip install -r Frontend/requirements.txt
   ```
4. In terminal 1, launch your existing FastAPI backend:

   ```powershell
   py -3.13 -m uvicorn Backend.api.main:app --host 127.0.0.1 --port 8000
   ```
5. In terminal 2, launch Streamlit:

   ```powershell
   py -3.13 -m streamlit run Frontend/app.py
   ```

Streamlit generally opens at `http://localhost:8501`.

## API endpoints included

1. `POST /auth/register`
2. `POST /auth/login`
3. `POST /auth/verify-email`
4. `POST /auth/resend-otp`
5. `POST /auth/forgot-password`
6. `POST /auth/reset-password`
7. `POST /auth/change-password`
8. `POST /sessions`
9. `DELETE /sessions/{session_id}`
10. `POST /chat`
