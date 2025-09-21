## Routes overview (prefix `/api/v1`)

Auth (`auth.py`):

- `POST /auth/google-login` → Google access token → JWT
- `GET /auth/me` → current user
- `GET /auth/test-auth` → ping with auth
- `POST /auth/login/patient` → email/password login (patients)
- `POST /auth/request-password-reset` → email reset link
- `GET /auth/verify-reset-token` → validate token
- `POST /auth/reset-password` → reset with token
- `POST /auth/change-password` → change current password

Pacientes (`pacientes.py`):

- `GET /pacientes/perfil` / `PUT /pacientes/perfil` → patient self profile
- `POST /pacientes/` → therapist creates patient (and user)
- `GET /pacientes/` → therapist list patients (unified view)
- `GET /pacientes/unified/{paciente_id}` → therapist view single
- `GET/PUT/DELETE /pacientes/{paciente_id}` → legacy endpoints
- `GET /pacientes/paciente/dashboard` → patient dashboard summary

Sesiones (`sesiones.py`):

- `POST /sesiones/` → create session
- `GET /sesiones/` → list sessions (filters)
- `GET /sesiones/{sesion_id}` → get session
- `PUT /sesiones/{sesion_id}` → update session
- `DELETE /sesiones/{sesion_id}` → delete session (also delete S3)
- `GET /sesiones/paciente/mis-sesiones` → patient list own sessions
- `GET /sesiones/paciente/sesion/{id}` → patient detail
- `GET /sesiones/paciente/sesion/{id}/download-video` → patient S3 presigned URL
- `GET /sesiones/{id}/download-video` → therapist S3 presigned URL
- `GET /sesiones/{id}/download-video-stream` → therapist stream via server
- `POST /sesiones/{id}/generar-analisis` → AI analysis (inline)
- `POST /sesiones/{id}/start-background-analysis` → AI analysis via Celery

Sesiones (upload/transcription helpers):

- `POST /sesiones/upload-and-transcribe` → upload temp + transcribe + Drive placeholder
- `POST /sesiones/transcribe-file` → transcribe upload
- `POST /sesiones/transcribe-with-drive-url` → transcribe + return drive_url
- `POST /sesiones/create-default-session-types/{terapeuta_id}` → create defaults
- `POST /sesiones/transcribe-draft-video` → draft transcription placeholder

Tipos de sesión (`tipo_sesion.py`):

- CRUD with `terapeuta_id` and `valor` checks

Invitations (`invitations.py`):

- `POST /invitations/send` → email/WhatsApp invite
- `GET /invitations/validate/{token}` → validate token
- `POST /invitations/register` → register invited patient
- `GET /invitations/` → therapist list invitations
- `DELETE /invitations/{id}` → cancel pending

Other routers:

- `aws_bucket`, `sesion_asincrona`, `whatsapp`, `ai_agent` (supporting endpoints)


