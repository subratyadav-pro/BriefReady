# Deploy BriefReady V1 for a controlled demonstration

Use the approved `main` commit from `subratyadav-pro/BriefReady`. Verify that both hosts build that commit. The connected workspace and offline example are public. The public-access update needs hosted acceptance after promotion.

## Free-tier eligibility and limits

- **Vercel Hobby** is intended for personal, non-commercial projects. The account needs permission to import the repository. Hobby cannot import private repositories owned by a GitHub organization. Choose Node.js `24.x`. [Hobby plan](https://vercel.com/docs/plans/hobby) · [Git restrictions](https://vercel.com/docs/git) · [Node.js versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions)
- **Render Free** provides 750 instance hours per workspace per month, spins down after 15 minutes without inbound traffic, and typically takes about a minute to wake. The filesystem is ephemeral and included bandwidth and build minutes also apply. Use a Free instance without adding a payment method. [Render Free limits](https://render.com/docs/free)
- **Gemini** uses `gemini-3.5-flash-lite` with standard text input and output under the Developer API Free tier. The Google project attached to the key must have billing disabled. Confirm its actual quotas and region eligibility in Google AI Studio. The values below cap BriefReady's usage and cannot reserve or increase Google quota. [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) · [Gemini rate limits](https://aistudio.google.com/docs/rate-limits)

- **Upstash Redis Free** provides 256 MB of storage, 500,000 commands per month and 10 GB of bandwidth. Use a dedicated Free database and keep its write token on Render. [Upstash Redis pricing](https://upstash.com/pricing/redis) ? [Upstash REST API](https://upstash.com/docs/redis/features/restapi)

## Deploy the offline demonstration on Vercel

1. Open [Vercel login](https://vercel.com/login) and sign in with GitHub yourself. Open **Add New → Project**, select `subratyadav-pro/BriefReady`, and grant access only to that repository if prompted. Use the Hobby workspace where eligible.
2. Select `main` as the production branch and verify its commit in the deployment screen. Set **Root Directory** to `frontend`, **Framework Preset** to **Vite**, and **Node.js Version** to `24.x`. Use `npm ci`, `npm run build` and `dist` for install, build and output. If import would deploy a different branch, use an authorized manual deployment from the verified branch.
3. In **Environment Variables**, set `VITE_OFFLINE_DEMO=true` and leave `VITE_API_BASE_URL` unset for the environments you plan to deploy. The build rejects a conflicting backend URL. Render and Gemini credentials are unnecessary for this path. Select **Deploy**, then provide the deployment URL for automated hosted QA.
4. The page should say **Offline demonstration**, offer **Try an example**, and let a visitor inspect evidence, update the example through a supported clarification, and edit, copy and download the brief and checklist. Network inspection should show no requests to the BriefReady API or Gemini.

If you want to restrict who sees the offline example, Vercel now offers **Vercel Authentication → All Deployments** on every plan. Frontend access control leaves any separate Render URL unaffected. [Vercel production protection announcement](https://vercel.com/changelog/protect-production-deployments-for-free-on-every-plan) · [Render web service addresses](https://render.com/docs/web-services)

## 1. Set up the public Render backend

Start by signing in to the [Upstash console](https://console.upstash.com/) and creating a Free regional Redis database near Render. Copy the HTTPS REST URL and write token privately into Render. Production refuses startup if required security settings are missing. Both `/api/analyze` and `/api/refine` accept anonymous HTTPS requests, including direct requests to Render. Redis and the server enforce quota regardless of the caller or browser origin.

1. After deployment approval, create or sign into a Render account, connect GitHub and grant access to the BriefReady repository. In the dashboard select **New → Web Service** → the BriefReady repository.
2. Select the `main` branch, **Python** runtime and **Free** instance. Set **Root Directory** to `backend`. Turn **Auto-Deploy** off. The repository's `render.yaml` records equivalent settings for teams using a Blueprint.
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
| `GEMINI_BACKUP_API_KEY` | Optional secret replacement key from the same Google Cloud project |
| `GEMINI_BACKUP_SAME_PROJECT` | Leave false unless the Render operator verifies both keys belong to the same project |
| `SNAPSHOT_SIGNING_KEY` | A separate cryptographically random secret, at least 32 characters. Keep the same value across every restart and redeploy. |
| `UPSTASH_REDIS_REST_URL` | The HTTPS REST origin issued by Upstash. |
| `UPSTASH_REDIS_REST_TOKEN` | The secret write token from the Free Redis database. |
| `LLM_TIMEOUT_SECONDS` | `30` |
| `LLM_MAX_ATTEMPTS` | `2` maximum per operation |
| `RATE_LIMIT_CLIENT_PER_MINUTE` | `5` per connection |
| `RATE_LIMIT_PROVIDER_PER_MINUTE` | `10` shared attempts in 60 seconds |
| `RATE_LIMIT_PROVIDER_PER_DAY` | `300` shared attempts in 24 hours |
| `RATE_LIMIT_PROVIDER_INPUT_TOKENS_PER_MINUTE` | `200000` estimated input tokens in a shared 60-second window |

For a new signing key, run `Set-Clipboard -Value (python -c "import secrets; print(secrets.token_urlsafe(48))")` in a private PowerShell session, paste directly into Render's secret field, then clear the clipboard. Keep a private backup if your team needs recovery. Changing the key invalidates existing snapshots. Keep both keys out of source files, logs and frontend settings. [Render environment variables](https://render.com/docs/configure-environment-variables) · [Python version configuration](https://render.com/docs/python-version)

4. Remove the obsolete `ACCESS_CODE_SHA256` variable from Render when deploying the public-access commit. Keep the existing Redis database, signing key, Gemini Free-tier credentials and limits. Deploy Render first and confirm health before promoting the matching Vercel production deployment. Pause Vercel automatic promotion during this change if the project supports it.
5. Set the assigned frontend origin and deploy the named release commit. Wait for **Live** and check `/api/health` for HTTP 200 and `{"status":"ok"}`. Record the Render HTTPS origin without `/api`. Verify that a request with an empty JSON payload returns 422 on both endpoints. This uses zero Gemini requests. Redis atomically enforces a rolling per-connection minute allowance and shared provider minute and day limits. The backend uses the address appended by Render and groups IPv6 addresses by /64. Clients on shared networks can share the same allowance. A distributed caller can consume the global free allowance, and the global limits still cap provider dispatches. A Redis outage returns 503 and prevents provider calls. Keep the same database and signing key across deploys. Duplicate-in-flight detection remains process-local.

## 2. Set up the Vercel frontend

1. After deployment approval, create or sign into a Hobby account for eligible non-commercial use and sign in with GitHub. Select **Add New → Project**, import `subratyadav-pro/BriefReady`, and select the `frontend` root with the **Vite** preset.
2. Select `main` as the **Production Branch** in project settings before making the release available. Verify the selected commit in the deployment screen. Disable or avoid other automatic branch deployments for the demo, and leave preview deployments disconnected from the live API. [Vercel build settings](https://vercel.com/docs/builds/configure-a-build) · [Vercel branch deployments](https://vercel.com/docs/git)
3. Select Node.js `24.x`. The install command is `npm ci`, the build command is `npm run build` and the output directory is `dist`. These settings are included in `frontend/vercel.json`. Keep the Vercel system environment variables exposed to the build so the production API URL check runs.
4. In **Settings → Environment Variables**, set `VITE_API_BASE_URL` for **Production** only, such as `https://briefready-api.onrender.com`. Omit `/api`. Remove `VITE_REQUIRE_ACCESS_CODE` and leave `VITE_OFFLINE_DEMO` unset for the connected build. The URL and mode flag are public build values. All secrets belong on Render.
5. Deploy the release commit. Check the resulting HTTPS domain and enter that exact origin in Render's `ALLOWED_ORIGINS`, then redeploy Render if it changed. Rebuild the frontend whenever its API origin changes. If the original Vercel project import would start with the wrong branch, create the project by importing the release branch URL where supported or use a manual deployment from the verified branch. Do not present a preview of another commit as the release.

If Vercel Hobby is ineligible for the repository, a Cloudflare Pages Free frontend uses the same root, build command, `dist` directory and production API URL. Choose the release branch and update Render's allowlist to the actual `pages.dev` origin. Free Pages currently allows up to 500 builds per month. Render remains the Python API host in this alternative. [Pages limits](https://developers.cloudflare.com/pages/platform/limits/) · [React on Pages](https://developers.cloudflare.com/pages/framework-guides/deploy-a-react-site/)

## 3. Run the hosted acceptance checks

1. Open both hosts over HTTPS. Warm the Render health URL before the live demo and wait for HTTP 200 after a cold start. In BriefReady, check connection status and confirm the offline example opens while the API is unavailable.
2. Verify that a preflight allows the exact frontend origin and omits `Access-Control-Allow-Origin` for an unrelated origin. In PowerShell, use `curl.exe` and replace the placeholder domains.

```powershell
curl.exe -i -X OPTIONS 'https://briefready-api.onrender.com/api/analyze' `
  -H 'Origin: https://briefready-demo.vercel.app' `
  -H 'Access-Control-Request-Method: POST' `
  -H 'Access-Control-Request-Headers: Content-Type'
```

3. Confirm the workspace accepts text without showing an access-code field. A deliberately invalid request should get structured validation from each endpoint without calling Gemini. Rehearse daily quota exhaustion, temporary throttling and Redis outage with the local QA mocks. Reserve separately authorized provider quota before testing hosted live analysis or refinement. Use the synthetic request in the [demo guide](demo.md), inspect two exact quotations, answer a linked question and verify the same analysis ID, the next revision, the original source, the changed brief, and the unaffected checklist or decisions. Review suspicious output manually.
4. Keep a browser tab open with a valid snapshot. Restart the backend through the dashboard without changing the signing key, wait for healthy status, then make an edit-only refinement from the same tab. Confirm the old snapshot works. A browser refresh clears the tab's project state. The local release tested this across separate Uvicorn processes.
5. Check recovery after a frontend connection loss and after a simulated quota or duplicate rejection. Use the offline regression harness for repeatable 429 tests and avoid intentionally exhausting the hosted provider quota. Check the mobile layout, keyboard controls, copy and download, and the labeled offline example.
6. Save timestamps, host deployment IDs and observations. Until these checks are complete, describe the deployment as pending hosted verification.

Verify the client address on the deployed Render web service with synthetic traffic. The selected address should stay the same when the same caller changes a supplied `X-Forwarded-For` prefix. Check application behavior with two separate connections before relying on the per-connection limit. The shared Redis provider cap applies independently of client addressing. [Render proxy behavior](https://render.com/articles/how-render-handles-ddos-attacks) · [Render forwarded header verification](https://render.com/articles/how-to-proxy-analytics-through-your-own-domain)

## Diagnose a failed live request

In the browser Network panel, record the status, response error code and `X-Request-ID` from the failed request. Search for that ID in Render logs. The `Provider failure` line records the operation, exception type, processing stage and upstream status. Share these fields when reporting an incident. Keep request content and server credentials private.

| Response or log | What to check |
| --- | --- |
| `ai_quota_exhausted` or `rate_limited` | Daily quota and temporary throttling have separate responses. Check the Free-tier limits in AI Studio. |
| `provider_configuration_error` | Verify the configured Gemini model, API key restrictions and project access in the hosting and Google dashboards. |
| `provider_invalid_output` | Check the log stage. `output_limit`, `schema`, `references` and `evidence` identify different failure points. |
| `provider_unavailable` or `provider_timeout` | Check the provider status and the logged upstream status. Upstream HTTP 503 is returned as HTTP 503 with a sanitized message and a valid retry hint when present. |
| `quota_unavailable` | Verify Upstash REST connectivity. BriefReady stops before dispatching a provider request when quota storage is unavailable. |

Fetch `/api/health` and post an empty JSON object to the two API endpoints to verify startup and anonymous input validation without calling the provider. An HTTP 422 confirms validation ran. These probes alone cannot verify Gemini credentials or successful Redis reservations.

For the quota update, apply the environment values in the table to the existing Render service with the patch commit. Keep `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash-lite`, `LLM_RETRY_TRANSIENT=true`, and `LIMITED_ANALYSIS_ENABLED=true` for the current production model and fallback behavior. Keep the existing key, Redis database, and signing key. Verify the Render key’s owning project in Google AI Studio and check that project’s current model limits before raising the application allowance. Google applies quota per project, and its daily reset is at midnight Pacific time. BriefReady counts its own traffic on a rolling 24-hour window. [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

Redis reserves the minute request, daily request, and estimated input budgets in one operation before each provider attempt, including repairs and retries. It counts attempted dispatches even when Gemini returns an error. The estimate uses UTF-8 bytes for the instructions, sources and history, and schema, plus a framing allowance. This protects a local budget without another provider call. Google’s tokenizer and other traffic on the same project can still make actual usage differ. The short `provider:input-minute` window starts with the new code. Existing request counters keep their keys and expire normally.

The optional backup key is considered only after Gemini identifies the primary key as invalid, expired or revoked. The backend uses the existing attempt slot and Redis reservation for recovery, and honors any cooldown within the request deadline. Quota errors, throttling, outages, and generic permission errors do not switch keys. The operator must verify the shared project in Google AI Studio before opting in. BriefReady does not try to discover project ownership from private credentials at runtime.

To investigate a 429, match the response code and request ID with sanitized Render diagnostics:

| Code | Origin |
| --- | --- |
| `client_rate_limited` | BriefReady’s per-connection admission |
| `app_ai_rate_limited` | BriefReady’s shared minute budget or operation attempt cap |
| `app_ai_input_rate_limited` | BriefReady’s estimated text input budget for the rolling minute |
| `app_ai_quota_exhausted` | BriefReady’s rolling daily attempt budget |
| `provider_rate_limited` | Gemini or the configured provider returned a temporary limit |
| `provider_quota_exhausted` | Gemini reported quota exhaustion |

In the Upstash console, inspect the `briefready:{v1-quota}:provider:minute`, `provider:day`, and `provider:input-minute` keys (all use the same prefix). Use read-only `TIME`, `ZCOUNT <key> <current time in ms minus the window, exclusive> +inf`, and `PTTL <key>` to check current admissions and key lifetime. The weighted input key records each reservation as `<id>:<estimated tokens>`. Count only entries in the relevant window, since older entries are pruned on the next admission. In the application, the retry hint reflects when enough admissions expire. A supported basic plan remains available after either daily quota is exhausted. Redis failure still blocks live calls.

With an existing valid signed assessment, an exact delivery-date answer can verify local refinement without spending provider quota. Confirm that the analysis ID stays the same, the revision increases, the exact answer is recorded as a separate source and the resolved question disappears. The normal Redis client admission check still applies.

## 4. Roll back

Pause both hosts' automatic deploys and record the last known-good matching frontend and backend commit. In Render, choose **Rollback** from a recent good deployment, or redeploy the earlier exact commit if its artifact aged out. In Vercel, use **Instant Rollback** to the previous good production deployment on Hobby or redeploy a previously verified Git commit. Roll back both hosts to compatible commits together. Preserve the same Gemini configuration, signing key, Redis database and frontend origin. Use the offline build during an extended interruption. Recheck health, CORS, an edit-only snapshot operation and the offline example before resuming the demo. Do not move the release branch or force-push to perform a rollback. [Render rollback](https://render.com/docs/rollbacks) · [Vercel rollback](https://vercel.com/docs/instant-rollback)
