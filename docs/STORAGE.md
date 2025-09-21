## Storage and data

### Supabase

- Access via `shared/config/database.py`
- Tables used across routers include: `users`, `paciente`, `sesion`, `tipo_sesion`, `paciente_ejercicio`, `paciente_modulo`, `users_paciente`, `invitations`, `password_reset_tokens`, `whatsapp_message_log`, etc.

### S3

- Bucket configured via env (`S3_BUCKET_NAME`, credentials, region)
- Presigned URLs generated (5–60 minutes) for secure download
- Video URL pattern stored as `/aws-s3/files/{key}` from which `key` is derived

### Temp uploads

- Temporary files stored under `temp_uploads` (see `upload_temp_dir` setting)
- Cleanup handled after processing


