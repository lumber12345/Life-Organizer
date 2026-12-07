# 📲 Install Life Organizer on Android

This is a **PWA (Progressive Web App)** — it installs like a real app, works offline, and needs no Play Store.

## Easiest way (from the live link)

1. Open the app link in **Google Chrome** on your Android phone (not in-app browser).
2. Wait 2–3 seconds — an **"Install App"** banner appears at the top. Tap **⬇ Install App**.
   - If no banner: tap the **⋮** menu (top-right) → **Install app** (or **Add to Home screen**) → **Install**.
3. Tap **Install** again to confirm.
4. Find **Life Organizer** on your home screen — tap it to open. It opens full-screen with its own icon, no browser bar.

> Tip: Keep the app open once after installing so it saves offline. After that your saved lists work offline. Recipe searches and imports require internet and the import server.

## If you downloaded the files (ZIP)

Android requires the app to be served over **HTTPS** to install. So:
1. Unzip `life-organizer-app.zip` on a computer.
2. For all features, host the included Python `server.py` on a public HTTPS host that supports a long-running Python web service. A static-only host (such as GitHub Pages or Netlify Drop) can run the basic app, but **cannot import recipe ingredients** without a separately hosted compatible backend.
3. Install Python dependencies with `python3 -m pip install -r requirements.txt`, then start the service with `python3 server.py` (the `PORT` environment variable is supported). Configure HTTPS and route both the app and `/api/` to this server on the same origin.
4. Open that HTTPS link in Chrome on your phone and follow the steps above.

You cannot install directly from a `file://` download — Chrome blocks that for security. The live link above is the way.

## Your data

- Saved on your phone in the app (localStorage) — private, no account needed.
- Use **Export backup** (bottom of app) to save a JSON backup file.
- Clearing Chrome data / uninstalling the app will erase your lists, so export a backup now and then.

## Files in this folder
- `index.html` — the app
- `manifest.json` — Android install info
- `sw.js` — offline support
- `icons/` — app icons (192 / 512 / maskable)

## Import a recipe from a photo

1. Find a food photo using Google Lens and open a recipe page in Chrome.
2. In Chrome, tap **Share**, then choose **Life Organizer**. The app tries to import the page's structured recipe ingredients and saves the recipe. You may need to update or reinstall the PWA before it appears in the share menu; availability depends on Android and Chrome.
3. In Shopping → Recipe List, review the ingredients and quantities using **Edit**, then tap **Add missing to shopping list**. You can also paste a recipe page link into the importer.

Import requires an internet connection and this app's Python server on the same HTTPS origin. Only publicly accessible HTTPS pages with structured Recipe JSON-LD can be imported; not all sites provide it. If importing fails, enter the recipe manually. The shared link is sent to the server and the recipe site. Google Lens does not send recipes automatically: use Share on the recipe page.

- `server.py` — serves the app, imports structured recipes and provides reminder APIs.
- `reminders.py` — persistent scheduler and Web Push sender.
- `requirements.txt` — Python dependencies for push reminders.

## 8 a.m. notifications for bills and events

1. Install and open the app from its HTTPS address in Chrome on Android. Update the app and open it again if you installed an earlier version.
2. On the dashboard, tap **Enable reminders** and allow notifications. Tap **Send test** to check your phone can receive one.
3. Reminders are sent at about 8 a.m. in the phone time zone saved at the last successful sync, for unpaid bills and calendar events due today or tomorrow. Tap a reminder to open the calendar.
4. If you change entries while offline, reconnect and open the app so changes sync; until then the server may use the older list. Time zone changes also sync when the app is opened.
5. Use **Turn off** while online to delete the device's registration from the server. You can also revoke notification permission in Android settings.

Push notifications require a supported Android/Chrome version, notification permission, a network connection and an **always-running** server. They are best effort: phone settings, battery restrictions, outages or the push service can delay or prevent delivery. If the server starts after 8 a.m. it will attempt any unsent reminders later that day. Recurring bills create their next occurrence only when marked paid.

### Hosting the reminder service

Use one continuously running Python server process behind HTTPS; static-only hosting does not support reminders. The live preview is temporary and is not a reliable permanent reminder host. Set `LIFE_ORGANIZER_DATA_DIR` to a **private persistent directory outside the public web root**. The default is a `life-organizer-data` sibling folder. Preserve and back up both the SQLite database and `vapid-private.pem`; deleting the key breaks existing device subscriptions. Do not publish or serve that directory. The server stores push subscription details and anonymous entry IDs, types, dates and the time zone, but not bill or event names or notes. Use access-controlled hosting and encryption at rest for its persistent storage. A Web Push provider receives encrypted notification content and delivery metadata. Set `VAPID_SUBJECT` to a contact URL or mailto address for your deployment if desired.

Run a **single instance** of the server for the built-in scheduler; multiple instances could send duplicate reminders. This simple service is intended for a private/small deployment, not an unprotected public multi-user production service.
