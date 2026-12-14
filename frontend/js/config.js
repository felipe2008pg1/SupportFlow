// Runtime configuration. This file holds the local-development default.
// In Docker, nginx serves a generated /js/config.js built from the API_ORIGIN
// environment variable (see frontend/nginx.conf), so no rebuild is needed per environment.
// The value must be an origin (scheme://host[:port]) without a trailing slash.
export const API_BASE_URL = "http://localhost:8000";