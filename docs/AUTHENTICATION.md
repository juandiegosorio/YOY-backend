## Authentication

### JWT

- JWT created in `app/api/v1/auth.py` with `HS256` using `JWT_SECRET_KEY`.
- Payload includes `sub` (email), `user_id`, `role`; enforced against DB on each request.
- `get_current_user` validates token and loads full user from Supabase.

### Google login

- `POST /auth/google-login` accepts Google access token, fetches profile from `userinfo` endpoint, links or validates existing user, and returns a JWT.

### Email/password (patients)

- `POST /auth/login/patient` checks bcrypt-hashed password and returns JWT. For patients, response may include `must_change_password`.

### Password reset

- `POST /auth/request-password-reset` creates a time-limited token and emails a reset link to `${FRONTEND_URL}/reset-password?token=...`.
- `GET /auth/verify-reset-token` checks validity/expiry/used state.
- `POST /auth/reset-password` sets a new password and marks token as used.

### Change password

- `POST /auth/change-password` supports special flow for patients flagged `must_change_password`.


