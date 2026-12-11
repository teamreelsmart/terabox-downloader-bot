# Deployment Guide: MongoDB Atlas + Render / Koyeb

Ye guide step-by-step batati hai ki aap is bot ko **Render** ya **Koyeb** par kaise deploy kar sakte hain (with `ffmpeg`, `2 GB` Telethon MTProto uploads, **MongoDB Atlas**, aur **Telegram Mini App** stream player).

---

## Step 1: Prerequisites & Credentials Collect Karein

1. **Telegram Bot Token (`BOT_TOKEN`)**:
   - Telegram par `@BotFather` open karein → `/newbot` → Token copy karein.
2. **Telegram `API_ID` & `API_HASH`** (2 GB file uploads ke liye zaroori):
   - https://my.telegram.org par login karein → **API development tools** → App create karein → `api_id` aur `api_hash` copy karein.
3. **Admin User ID (`ADMIN_IDS`)**:
   - `@userinfobot` se apni numeric Telegram ID lein (multiple admins ke liye comma-separated: `12345,67890`).
4. **MongoDB Atlas Free Database (`MONGODB_URI`)**:
   - https://www.mongodb.com/atlas par free account banayein.
   - Ek **Free (M0)** Cluster create karein.
   - **Database Access**: Ek DB user & password banayein (e.g., `botuser`).
   - **Network Access**: **Allow Access from Anywhere (`0.0.0.0/0`)** add karein (kyunki Render/Koyeb ke IPs dynamic hote hain).
   - **Connect → Drivers → Python** se connection string copy karein:
     ```
     mongodb+srv://botuser:<password>@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority
     ```
5. **Code GitHub par Push Karein**:
   - Apne local repo ko ek GitHub repository (public ya private) me push kar dein.
   - *(Note: `.env` file ko kabhi GitHub par push mat karna — `.gitignore` me already ignored hai.)*

---

## Step 2A: Render.com Par Deploy Kaise Karein

1. https://dashboard.render.com par login karein.
2. **New + → Web Service** (ya `render.yaml` Blueprint use karein) → apni GitHub repo connect karein.
3. Settings fill karein:
   - **Runtime / Environment**: `Docker` (kyunki `Dockerfile` me `ffmpeg` included hai!).
   - **Instance Type**: `Free` (ya Paid agar 24x7 bina sleep ke chahiye).
   - **Health Check Path**: `/health`
4. **Environment Variables** add karein:
   | Key | Value |
   | --- | --- |
   | `BOT_TOKEN` | `@BotFather` token |
   | `API_ID` | `my.telegram.org` API ID |
   | `API_HASH` | `my.telegram.org` API Hash |
   | `ADMIN_IDS` | Aapki numeric Telegram User ID |
   | `MONGODB_URI` | MongoDB Atlas `mongodb+srv://...` URI |
   | `MONGODB_DB_NAME` | `terabox_bot` |
   | `XAPIVERSE_API_URL` | `https://xapiverse.com/api/terabox` |
   | `DEFAULT_XAPIVERSE_KEY` | *(Optional)* Apni pehli xAPIverse key |
   | `PORT` | `8000` |
5. **Create Web Service** par click karein aur build complete hone dein.
6. Deploy hone ke baad Render aapko ek HTTPS URL dega (e.g. `https://terabox-bot-xyz.onrender.com`).
7. **Important (Mini App ke liye)**: Render ke **Environment** tab me ek naya variable add karein:
   - `PUBLIC_BASE_URL` = `https://terabox-bot-xyz.onrender.com` *(trailing `/` ke bina)*
   - Save karke redeploy hone dein.
8. **Render Free Tier Keep-Alive Tip**: Render free web service 15 min inactivity par sleep hoti hai. Isse active rakhne ke liye https://uptimerobot.com par free HTTP monitor banayein jo har **5–10 minutes** par `https://terabox-bot-xyz.onrender.com/health` ko ping kare.

---

## Step 2B: Koyeb.com Par Deploy Kaise Karein

1. https://app.koyeb.com par login karein.
2. **Create Web Service** → **GitHub** → apni repository select karein.
3. **Builder**: **Dockerfile** select karein (automatic `Dockerfile` detect ho jayega).
4. **Instance**: `Free` (Nano/Eco) ya Paid select karein.
5. **Ports & Health Check**:
   - Port: `8000`, Protocol: `HTTP`, Path: `/`
   - Health check path: `/health` (HTTP, port `8000`)
6. **Environment Variables** add karein:
   - `BOT_TOKEN`
   - `API_ID`
   - `API_HASH`
   - `ADMIN_IDS`
   - `MONGODB_URI`
   - `MONGODB_DB_NAME` = `terabox_bot`
   - `PORT` = `8000`
   - `XAPIVERSE_API_URL` = `https://xapiverse.com/api/terabox`
   - `DEFAULT_XAPIVERSE_KEY` *(optional)*
7. **Deploy** par click karein.
8. Deploy hone ke baad Koyeb ki public HTTPS URL copy karein (e.g., `https://terabox-bot-yourorg.koyeb.app`) aur Service **Environment Variables** me add karein:
   - `PUBLIC_BASE_URL` = `https://terabox-bot-yourorg.koyeb.app`
   - Save & Redeploy karein.

---

## Step 3: Bot Launch Hone Ke Baad Admin Setup

1. Telegram me apna bot open karein aur `/admin` bhejein.
2. **🔑 API Keys** me jakar apni `xAPIverse-Key` add karein aur **🟢 ON** karein.
3. **⚙️ Customize Bot** me jakar set karein:
   - **💳 Set UPI ID & Name** (₹50 QR code ke liye, e.g. `yourname@okicici | TeraBox Bot`)
   - **📝 Edit File Caption** (har uploaded file ka global caption)
   - **⏳ Auto-Delete Timer** (agar chat se files auto-delete karni hon)
   - **📢 Force Join Channels** (agar required channel lagana ho — bot ko us channel me Admin zaroor banayein)
4. Test karein `/start` aur ek TeraBox link bhejkar!

---

## Step 4: Mini App & Monetag Ads Setup

1. **`@BotFather` Web App URL Update Karein**:
   - `@BotFather` → `/myapps` → apna Mini App select karein → **Edit Web App URL**:
     ```
     https://<your-PUBLIC_BASE_URL>/miniapp
     ```
   - Browser me `https://<your-PUBLIC_BASE_URL>/miniapp` open karke verify karein ki page `200 OK` ke saath khul raha hai (`404` nahi aana chahiye).
2. **Monetag Dashboard Par Formats Activate Karein**:
   - Bot ke `/miniapp` aur `/miniapp/player` pages me Monetag SDK tag already `<head>` ke niche included hai:
     ```html
     <script src="https://libtl.com/sdk.js" data-zone="12472272" data-sdk="show_12472272"></script>
     ```
   - Monetag publisher dashboard me apna Zone (`12472272`) open karke **Rewarded Interstitial**, **Rewarded Popup**, aur/ya **In-App Interstitial** formats **Activate** karein (agar format inactive raha to SDK ad show nahi karega).
3. **Admin Panel Se Live Control Karein (`/admin`)**:
   - Telegram me `/admin` → **⚙️ Customize Bot** → **📺 Monetag Ads** open karein.
   - Wahan se aap **Zone ID** (`MONETAG_ZONE_ID`), **Ad Format** (`Rewarded Interstitial`, `Rewarded Popup`, ya `Hybrid`), aur **Ads ON/OFF** bina redeploy kiye live switch kar sakte hain.
