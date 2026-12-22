export const API_URL = (
  process.env.API_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

export const ACCESS_COOKIE = "access_token";
export const REFRESH_COOKIE = "refresh_token";

// Cookie lifetimes in seconds. Keep them in sync with the FastAPI auth settings.
export const ACCESS_MAX_AGE = Number(
  process.env.ACCESS_TOKEN_MAX_AGE ?? 60 * 30,
);
export const REFRESH_MAX_AGE = Number(
  process.env.REFRESH_TOKEN_MAX_AGE ?? 60 * 60 * 24 * 30,
);
