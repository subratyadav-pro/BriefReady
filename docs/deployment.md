# Deploy BriefReady V1 for a controlled demonstration

Use `release/v1.0` from `subratyadav-pro/BriefReady`. Record the full Git commit before deploying and verify that each host built that commit. The connected build requires a demo code for both AI endpoints. The offline build remains available without a code. Hosted URLs and acceptance results are pending.

## Free-tier eligibility and limits

- **Vercel Hobby** is intended for personal, non-commercial projects. The account needs permission to import the repository. Hobby cannot import private repositories owned by a GitHub organization. Choose Node.js `24.x`. [Hobby plan](https://vercel.com/docs/plans/hobby) · [Git restrictions](https://vercel.com/docs/git) · [Node.js versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions)
- **Render Free** provides 750 instance hours per workspace per month, spins down after 15 minutes without inbound traffic, and typically takes about a minute to wake. The filesystem is ephemeral and included bandwidth and build minutes also apply. Use a Free instance without adding a payment method. [Render Free limits](https://render.com/docs/free)
- **Gemini** uses `gemini-3.5-flash-lite` with standard text input and output under the Developer API Free tier. The Google project attached to the key must have billing disabled. Confirm its actual quotas and region eligibility in Google AI Studio. The values below cap BriefReady's usage and cannot reserve or increase Google quota. [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) · [Gemini rate limits](https://aistudio.google.com/docs/rate-limits)

- **Upstash Redis Free** provides 256 MB of storage, 500,000 commands per month and 10 GB of bandwidth. Use a dedicated Free database and keep its write token on Render. [Upstash Redis pricing](https://upstash.com/pricing/redis) ? [Upstash REST API](https://upstash.com/docs/redis/features/restapi)

## Deploy the offline demonstration on Vercel

1. Open [Vercel login](https://vercel.com/login) and sign in with GitHub yourself. Open **Add New → Project**, select `subratyadav-pro/BriefReady`, and grant access only to that repository if prompted. Use the Hobby workspace where eligible.
2. Select `release/v1.0` as the production branch and verify its commit in the deployment screen. Set **Root Directory** to `frontend`, **Framework Preset** to **Vite**, and **Node.js Version** to `24.x`. Use `npm ci`, `npm run build` and `dist` for install, build and output. If import would deploy a different branch, use an authorized manual deployment from the verified branch.
3. In **Environment Variables**, set `VITE_OFFLINE_DEMO=true` and leave `VITE_API_BASE_URL` unset for the environments you plan to deploy. The build rejects a conflicting backend URL. Render and Gemini credentials are unnecessary for this path. Select **Deploy**, then provide the deployment URL for automated hosted QA.
4. The page should say **Offline demonstration**, offer **Try an example**, and let a visitor inspect evidence, update the example through a supported clarification, and edit, copy and download the brief and checklist. Network inspection should show no requests to the BriefReady API or Gemini.

If you want to restrict who sees the offline example, Vercel now offers **Vercel Authentication → All Deployments** on every plan. Frontend access control leaves any separate Render URL unaffected. [Vercel production protection announcement](https://vercel.com/changelog/protect-production-deployments-for-free-on-every-plan) · [Render web service addresses](https://render.com/docs/web-services)

## 1. Set up a protected Render backend

Start by signing in to the [Upstash console](https://console.upstash.com/) and creating a Free regional Redis database near Render. Copy the HTTPS REST URL and write token privately into Render. Production refuses startup if required security settings are missing. Both `/api/analyze` and `/api/refine` require a valid demo code over HTTPS, including direct requests to Render.

1. After deployment approval, create or sign into a Render account, connect GitHub and grant access to the BriefReady repository. In the dashboard select **New → Web Service** → the BriefReady repository.
2. Select the `release/v1.0` branch, **Python** runtime and **Free** instance. Set **Root Directory** to `backend`. Turn **Auto-Deploy** off. The repository's `render.yaml` records equivalent settings for teams using a Blueprint.
3. Set the following commands and the health check path. Render supplies the shell variable `PORT`. [Render FastAPI guide](https://render.com/docs/deploy-fastapi) · [Port binding](https://render.com/docs/web-services) · [Render automatic deploys](https://render.com/docs/deploys#automatic-deploys)

| Setting | Value |
| --- | --- |
| Build Command | `python -m pip install -r requirements.txt` |
| Start Command | `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --no-proxy-headers --no-access-log` |
| Health Check Path | `/api/health` |

### Backend environment variables

| Variable | Value |
| --- | --- |
| `PYTHON_VERSION` | `3.12.10`, matching the locally verified runtime |
| `BRIEFREADY_ENV` | `production` |
| `ALLOWED_ORIGINS` | The exact Vercel HTTPS origin, for example `https://briefready-demo.vercel.app`. Use commas for multiple explicitly approved origins. Omit the trailing slash and path. |
| `LLM_PROVIDER` | `gemini` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` |
| `GEMINI_API_KEY` | The secret key from the existing Free-tier Google project |
| `SNAPSHOT_SIGNING_KEY` | A separate cryptographically random secret, at least 32 characters. Keep the same value across every restart and redeploy. |
| `ACCESS_CODE_SHA256` | Comma-separated SHA-256 hashes of individual high-entropy demo codes (up to 32). |
| `UPSTASH_REDIS_REST_URL` | The HTTPS REST origin issued by Upstash. |
| `UPSTASH_REDIS_REST_TOKEN` | The secret write token from the Free Redis database. |
| `LLM_TIMEOUT_SECONDS` | `30` |
| `LLM_MAX_ATTEMPTS` | `1` for the controlled demonstration |
| `RATE_LIMIT_CLIENT_PER_MINUTE` | `8` to start |
| `RATE_LIMIT_PROVIDER_PER_MINUTE` | `3` or lower if Google or shared use requires it |
| `RATE_LIMIT_PROVIDER_PER_DAY` | `12` or lower if Google or shared use requires it |

For a new signing key, run `Set-Clipboard -Value (python -c "import secrets; print(secrets.token_urlsafe(48))")` in a private PowerShell session, paste directly into Render's secret field, then clear the clipboard. Keep a private backup if your team needs recovery. Changing the key invalidates existing snapshots. Keep both keys out of source files, logs and frontend settings. [Render environment variables](https://render.com/docs/configure-environment-variables) · [Python version configuration](https://render.com/docs/python-version)

4. Generate a different random code for each intended visitor, using a private password generator or Python's `secrets.token_urlsafe(32)`. Hash each exact code with SHA-256 and put only the hex digests in Render. Share each raw code privately. To revoke a code, remove its digest and redeploy. Keep codes, hashes, and secrets out of logs and frontend settings.
5. Set the assigned frontend origin and deploy the named release commit. Wait for **Live** and check `/api/health` for HTTP 200 and `{"status":"ok"}`. Record the Render HTTPS origin without `/api`. Verify both protected endpoints return 401 without a code. Redis atomically enforces a rolling per-code minute allowance and shared provider minute and day limits. A Redis outage returns 503 and prevents provider calls. Keep the same database and signing key across deploys. Duplicate-in-flight detection remains process-local.

## 2. Set up the Vercel frontend

1. After deployment approval, create or sign into a Hobby account for eligible non-commercial use and sign in with GitHub. Select **Add New → Project**, import `subratyadav-pro/BriefReady`, and select the `frontend` root with the **Vite** preset.
2. Select `release/v1.0` as the **Production Branch** in project settings before making the release available. Verify the selected commit in the deployment screen. Disable or avoid other automatic branch deployments for the demo, and leave preview deployments disconnected from the live API. [Vercel build settings](https://vercel.com/docs/builds/configure-a-build) · [Vercel branch deployments](https://vercel.com/docs/git)
3. Select Node.js `24.x`. The install command is `npm ci`, the build command is `npm run build` and the output directory is `dist`. These settings are included in `frontend/vercel.json`. Keep the Vercel system environment variables exposed to the build so the production API URL check runs.
4. In **Settings → Environment Variables**, set `VITE_API_BASE_URL` for **Production** only, such as `https://briefready-api.onrender.com`. Omit `/api`. Set `VITE_REQUIRE_ACCESS_CODE=true` and leave `VITE_OFFLINE_DEMO` unset for the connected build. The URL and mode flag are public build values. All secrets belong on Render.
5. Deploy the release commit. Check the resulting HTTPS domain and enter that exact origin in Render's `ALLOWED_ORIGINS`, then redeploy Render if it changed. Rebuild the frontend whenever its API origin changes. If the original Vercel project import would start with the wrong branch, create the project by importing the release branch URL where supported or use a manual deployment from the verified branch. Do not present a preview of another commit as the release.

If Vercel Hobby is ineligible for the repository, a Cloudflare Pages Free frontend uses the same root, build command, `dist` directory and production API URL. Choose the release branch and update Render's allowlist to the actual `pages.dev` origin. Free Pages currently allows up to 500 builds per month. Render remains the Python API host in this alternative. [Pages limits](https://developers.cloudflare.com/pages/platform/limits/) · [React on Pages](https://developers.cloudflare.com/pages/framework-guides/deploy-a-react-site/)

## 3. Run the hosted acceptance checks

1. Open both hosts over HTTPS. Warm the Render health URL before the live demo and wait for HTTP 200 after a cold start. In BriefReady, check connection status and confirm the offline example opens while the API is unavailable.
2. Verify that a preflight allows the exact frontend origin and omits `Access-Control-Allow-Origin` for an unrelated origin. In PowerShell, use `curl.exe` and replace the placeholder domains.

```powershell
curl.exe -i -X OPTIONS 'https://briefready-api.onrender.com/api/analyze' `
  -H 'Origin: https://briefready-demo.vercel.app' `
  -H 'Access-Control-Request-Method: POST' `
  -H 'Access-Control-Request-Headers: Content-Type, Authorization'
```

3. Verify that direct requests with no code or a wrong code return 401 on both protected endpoints. An authorized deliberately invalid request can check that the authentication step is passed without calling Gemini. Reserve separately authorized provider quota before testing hosted live analysis or refinement. Use the synthetic request in the [demo guide](demo.md), inspect two exact quotations, answer a linked question and verify the same analysis ID, the next revision, the original source, the changed brief, and the unaffected checklist or decisions. Review suspicious output manually.
4. Keep a browser tab open with a valid snapshot. Restart the backend through the dashboard without changing the signing key, wait for healthy status, then make an edit-only refinement from the same tab. Confirm the old snapshot works. A browser refresh clears the tab's project state. The local release tested this across separate Uvicorn processes.
5. Check recovery after a frontend connection loss and after a simulated quota or duplicate rejection. Use the offline regression harness for repeatable 429 tests and avoid intentionally exhausting the hosted provider quota. Check the mobile layout, keyboard controls, copy and download, and the labeled offline example.
6. Save timestamps, host deployment IDs and observations. Until these checks are complete, describe the deployment as pending hosted verification.

## 4. Roll back

Pause both hosts' automatic deploys and record the last known-good matching frontend and backend commit. In Render, choose **Rollback** from a recent good deployment, or redeploy the earlier exact commit if its artifact aged out. In Vercel, use **Instant Rollback** to the previous good production deployment on Hobby or redeploy a previously verified Git commit. Choose a release that includes the backend access guard and retains the same Gemini configuration, signing key, Redis database and frontend origin. Use the offline build if no protected release is available. Recheck health, CORS, an edit-only snapshot operation and the offline example before resuming the demo. Do not move the release branch or force-push to perform a rollback. [Render rollback](https://render.com/docs/rollbacks) · [Vercel rollback](https://vercel.com/docs/instant-rollback)
