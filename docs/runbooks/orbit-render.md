# ORBIT synthetic demo on Render

Use the [separate ORBIT Blueprint](../../render.orbit.yaml) for the verified `feat/orbit-operational-intelligence` branch. It extends the operational Docker target and starts one Uvicorn worker. The root `render.yaml` continues to configure Continuum. This deployment is intended for a controlled synthetic demonstration.

## Prepare your credentials

- Sign in to [Render Dashboard](https://dashboard.render.com/) using your own account. For repository access, connect GitHub and grant the Render GitHub App access to the private `mrhapile/ORBIT` repository.
- Generate a fresh **session secret** locally with `openssl rand -hex 32`. Save the 64-character output in your password manager and enter it as `ORBIT_SESSION_SECRET` when Render asks. Keep this value stable across restarts.
- Generate a different **demo password** with `openssl rand -hex 18`. Save it under username `demo` and enter it only at the hidden password prompt in the Render Shell. Give these demo sign-in details only to the intended presenters or judges through a private channel.
- The synthetic showcase requires no Gemini, Gmail, Slack, Jira, or Continuum secret. Provision the database on Render's fresh disk. Keep local environment files, credentials, workbooks, and databases out of the deployment.

## Create the service

1. In the workspace with billing enabled, select **New → Blueprint** and connect **mrhapile/ORBIT**.
2. Choose branch **feat/orbit-operational-intelligence** and Blueprint path **render.orbit.yaml**. Use a distinct Blueprint name, such as **ORBIT synthetic demo**. Check the preview lists only `orbit-synthetic-demo`, then enter the new `ORBIT_SESSION_SECRET`.
3. Review the paid **Starter** service and **1 GB persistent disk** charges at the confirmation screen. Confirm the Blueprint deployment when those charges are approved. Leave automatic deploys off for the showcase.
4. Open the `orbit-synthetic-demo` service after Render reports it live. Copy its assigned HTTPS URL. Open **that origin with `/operations` appended**. The URL assigned on the service page is authoritative, including any suffix Render assigns to the name.

See [custom Blueprint paths](https://render.com/changelog/blueprints-now-support-custom-filenames-and-paths), [persistent disks](https://render.com/docs/disks), and [Render compute and disk pricing](https://render.com/pricing).

### Manual Web Service settings

If you use **New → Web Service** instead of a Blueprint, connect the same repository and enter these values. Use this method for the same service only if you skipped creating the Blueprint.

| Dashboard field | Value |
| --- | --- |
| Service name | `orbit-synthetic-demo` |
| Repository and branch | `mrhapile/ORBIT` · `feat/orbit-operational-intelligence` |
| Language | Docker |
| Region and plan | Singapore · Starter |
| Root directory | Leave blank |
| Dockerfile path and build context | `./Dockerfile` · `.` |
| Docker Command | Leave blank to use the image command |
| Instances and auto-deploy | 1 · Off |
| Health check path | `/api/v1/operations/ready` |
| Persistent disk | 1 GB mounted at `/var/data/orbit` |
| `SERVICE_TARGET` | `orbit-render` |
| `PORT` | `10000` |
| `ORBIT_OPERATIONS_DB` | `/var/data/orbit/orbit.sqlite` |
| `ORBIT_SECURE_COOKIE` | `1` |
| `ORBIT_SESSION_SECRET` | The freshly generated 64-character hex value |
| `ORBIT_ALLOWED_ORIGINS` | Leave unset for the Render-assigned HTTPS origin, or set it to the exact service origin with no trailing slash or `/operations` path |

Render passes `SERVICE_TARGET` as a Docker build argument. The image reads `PORT` at startup, uses Render's `RENDER_EXTERNAL_URL` when there is no explicit allowed origin, and checks for the disk mount before opening SQLite. See [Docker builds](https://render.com/docs/docker) and [default Render environment variables](https://render.com/docs/environment-variables).

## Provision the new database

In the **live service's Shell** tab, run these two commands. At the first prompt, enter the new demo password. The second command creates three explicitly synthetic organizations and the synthetic Meridian communication fixture.

```sh
python /app/deploy/orbit_render.py init
python /app/deploy/orbit_render.py seed
```

Use the shell of the running service. Pre-deploy commands and ephemeral shell instances run separately from the live persistent disk. The seed can be rerun if needed. Run `init` only for the new account. See [Render shell access](https://render.com/docs/ssh) and [pre-deploy disk behavior](https://render.com/docs/deploys).

## Verify the live demonstration

1. Visit `/api/v1/operations/ready` under the assigned HTTPS origin. Expect HTTP 200 with `"storage":"transactional_sqlite"`. Open `/operations` and sign in as `demo`. In browser developer tools, check that `orbit_session` is Secure and HttpOnly.
2. Select **Synthetic · Meridian Client Services Showcase** and **Client delivery**. Verify 24 recorded cases and 23 completed. In **SOP library**, open the active procedure and expedited route. In **Processes**, verify 435 accumulated minutes before client approval.
3. In **Investigations**, open the quality-control investigation and expand a supporting event. In **Operational analyst**, ask “Which mandatory controls are missing?” and open a cited event. Confirm Northstar and Cedar are available in the workspace switcher.
4. Use **Manual Deploy → Restart service** on the ORBIT service. Wait for readiness, reopen the dashboard, and verify the same workspaces, SOP and investigation still exist. Use the same signing secret and attached disk.
5. Sign out and refresh. The operational workspace should show the login form. Return the exact HTTPS `/operations` URL once these checks pass. Share the password separately.

For a local Docker preflight, run the following from the repository root. The smoke test provisions a fresh account in a disposable volume, checks secure-cookie settings and authorized operational routes, recreates the container against the same volume, and verifies logout. The Docker smoke uses loopback HTTP for the test transport. Render terminates HTTPS for the public service.

```sh
docker build --build-arg SERVICE_TARGET=orbit-render -t orbit:render-ci .
.venv/bin/python -m tools.orbit_render_smoke orbit:render-ci
```
