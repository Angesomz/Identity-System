# Operator application

Run `npm ci` and `npm run dev` in this directory. Set VITE_API_URL to the gateway. The gateway's CORS_ORIGINS must include the frontend origin. Use the same hostname for both local services so the browser can send the HttpOnly session cookie. Use HTTPS and a same-site deployment in production.

The operator workspace supports enrollment, photo identification, claimed-ID verification with optional OCR, and filtered identity records. Administrators can deactivate records and bind a reviewed template to an existing active identity. Session details, matching policy, recovery and verification commands are in the project README.
