# Deploy Life Organizer on Render

This package is ready to deploy as a **Render Web Service** from a Git repository. The Blueprint (`render.yaml`) configures a single Python service, HTTPS through Render, a health check, and a 1 GB persistent disk for reminder subscriptions and the private Web Push key.

## Before you start

- You need a Render account and a GitHub, GitLab or Bitbucket repository that Render can access. This package does not create an account or deploy itself.
- **This Blueprint uses a paid Starter service and a paid persistent disk.** Review the price in Render before confirming. The Free service spins down when idle and cannot attach a persistent disk, so it is not suitable for the closed-app reminders included here.
- Calendar events, bills, recipes and shopping lists stay in the browser's local storage. They do not automatically move to the new Render address.

## 1. Back up your current app, if you already use it

1. Open the **old app** on the device containing your data. At the bottom, tap **Export backup** and save the JSON file somewhere you can find it.
2. If reminders are enabled there, while still online tap **Turn off** in its reminder panel. This prevents duplicate reminders from the old server after you move.
3. Don't uninstall or clear the old app until you've confirmed your data is in the new one. Exporting a backup is especially important before uninstalling.

## 2. Put the files in a repository

1. Extract `life-organizer-render.zip` on your computer. The archive has `render.yaml`, `server.py`, `index.html`, and the other files at its root.
2. Create a new Git repository and upload **all the extracted contents**, including the `icons` folder, to the repository root. The `render.yaml` file must be at the repository root, not inside an extra folder. Commit and push the files.
3. Do not upload your exported backup JSON, any reminder database, or any private key to your repository.

## 3. Deploy the Blueprint

1. Sign in to Render, choose **New → Blueprint**, and connect the repository and branch containing `render.yaml`.
2. Review the proposed **Starter web service and 1 GB disk**, including charges, and deploy. If the name `life-organizer` conflicts with another service, edit `name` in `render.yaml` to choose a unique name and push the change.
3. Wait for the service to show as live. Render supplies an HTTPS URL ending in `onrender.com`. Open that URL in Chrome on your Android phone.
4. Install the app from Chrome's menu (**Install app** or **Add to Home screen**). Open it from your home screen.
5. If you exported data, tap **Import backup** at the bottom, choose your JSON file, and confirm replacement. Check your calendar, bills, shopping list and recipes.
6. On the dashboard tap **Enable reminders**, allow notifications, then tap **Send test**. Enable reminders separately on each device. Test notifications require a supported browser, permission, and internet access.

The URL in step 3 is a new browser origin, so a previously installed copy and its data remain separate. Push reminders use the time zone reported by the phone at the last successful app sync. Reopen the app after changing time zones or reconnecting from offline.

## Manual setup instead of a Blueprint

Create a **Python Web Service** from the repository, choose a paid service plan, and use:

- Build command: `python -m pip install -r requirements.txt`
- Start command: `python server.py`
- Environment variable: `PYTHON_VERSION=3.12.11`
- Environment variable: `LIFE_ORGANIZER_DATA_DIR=/var/data`
- Persistent disk: mount path `/var/data`, size 1 GB
- Health check path: `/healthz`
- Instances: **1** (the scheduler is in the web process)

Render sets `PORT` and HTTPS automatically. The server listens on `0.0.0.0` and uses that port.

## Important operation and privacy notes

- Keep the paid service running and its disk attached. The disk contains the push subscriptions, anonymous event/bill IDs and dates, time zones and VAPID private key. Losing or changing the disk/key means devices must enable reminders again. Never put the disk inside the public web root or publish its contents.
- The list of events and bills is stored on the phone, not synced between devices. The server stores only the reminder scheduling metadata above, not titles or notes. Notifications contain counts rather than names. The push provider receives encrypted message content and delivery metadata.
- Reminders are best effort: outages, the push provider, battery settings or the device being offline may delay or prevent them. If the server resumes after 8 a.m., it attempts unsent reminders later that day. It cannot account for edits made offline until the app syncs again. Repeating bills create their next occurrence when marked paid.
- Render redeployments with a persistent disk can involve downtime. The simple built-in server and scheduler are for a small private deployment, not a hardened high-traffic public service. Only one server instance should use this disk/scheduler.
- The recipe importer requires the Python server and works only with public HTTPS pages that provide structured Recipe data. Sharing from Google Lens still requires opening a recipe page and using Android's Share menu.
- The `/healthz` endpoint checks that the server, reminder scheduler and database are available. It does not prove that the device or external push provider can receive notifications: use **Send test** on the phone.

Render references: https://render.com/docs/infrastructure-as-code • https://render.com/docs/disks • https://render.com/docs/free
