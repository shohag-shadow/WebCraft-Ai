# WebFlow Ai — Next.js Frontend

Next.js (App Router) + TypeScript + Tailwind CSS frontend for the Brand
Strategy & Website Wireframe Generator API.

## Features

- Landing page at `/`
- Login page at `/login`
- Signup page at `/signup`
- Protected dashboard at `/dashboard`
- Auth proxy route handlers at `/api/auth/*` that talk to the FastAPI backend
- Access and refresh tokens stored in **httpOnly cookies** (not readable by JS)
- Automatic access-token refresh in `src/proxy.ts` before protected pages render
- Route protection: guests are sent to `/login`, signed-in users are sent to
  `/dashboard`

## Setup

```bash
cp .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000`.

Start the FastAPI backend first (`uvicorn main:app --reload` on
`http://localhost:8000`).

### Environment variables

| Variable               | Default                 | Description                            |
| ---------------------- | ----------------------- | -------------------------------------- |
| `API_URL`              | `http://localhost:8000` | Base URL of the FastAPI backend        |
| `ACCESS_TOKEN_MAX_AGE` | `1800`                  | Access token cookie life (seconds)     |
| `REFRESH_TOKEN_MAX_AGE`| `2592000`               | Refresh token cookie life (seconds)    |

## Auth flow

1. `POST /api/auth/signup` — creates the user in FastAPI, logs them in, sets
   cookies.
2. `POST /api/auth/login` — calls FastAPI `/auth/login` (form data), sets
   cookies.
3. `GET /api/auth/me` — returns the current user. Refreshes the token pair if
   the access token is expired.
4. `POST /api/auth/logout` — clears the cookies.
5. `src/proxy.ts` — checks cookies on `/dashboard/*`, `/login`, `/signup`.
   If the access token is expired but the refresh token is valid, it fetches a
   new pair from FastAPI and sets the new cookies.

## Project structure

```
src/
  app/
    api/auth/{login,signup,logout,me}/route.ts
    dashboard/page.tsx
    login/page.tsx
    signup/page.tsx
    page.tsx
  components/
    auth-form.tsx
    auth-layout.tsx
    site-header.tsx
  lib/
    types.ts
    server/
      backend.ts   # FastAPI calls
      config.ts    # API_URL and cookie names
      cookies.ts   # set/clear auth cookies
      session.ts   # getCurrentUser() for Server Components
  proxy.ts         # route protection + token refresh
```

## Moving this folder

This folder is self-contained. To move it out of the repo, copy the `frontend`
folder, then run `npm install` and add a `.env.local` file. Remove the `frontend`
folder from the old repo after the move.
