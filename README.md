# 💜 Olivia Rodrigo — LA Ticket Tracker & Mobile Dashboard

Runs **24/7 for free on GitHub Actions + GitHub Pages** (even when your Mac is completely powered off!):
- **Live Mobile Dashboard** for your **Pixel 10** (bookmark or tap **Chrome → Add to home screen**):
  - Live cheapest unobstructed single-ticket prices across all 10 **Intuit Dome** dates (Jan 12–29, 2027) from **Gametime** + **TicketSmarter** (and optional **SeatGeek**).
  - One-tap quick-check buttons for **Ticketmaster** (Face Value Exchange), **CashorTrade** (exact links for all 10 LA nights!), **TickPick**, **StubHub**, **SeatGeek**, **Vivid Seats**, **MegaSeats**, and **A View From My Seat (Intuit Dome)**.
- **Automatic Email-to-SMS Text Alerts** whenever **1 non-obstructed ticket ≤ \$300 (with fees)** appears.
- **Smart Schedule + Quiet Hours:** Checks every 15 minutes during the day, once an hour overnight, and holds texts during quiet hours (11 PM–7 AM by default) while still updating the dashboard.
- **Zero Gemini / AI quota used.**

---

## 5-Minute GitHub Setup (Runs 24/7 With Your Mac Off)

### Step 1: Create a **Public** GitHub repository
*(A **Public** repo makes both **GitHub Pages** and **unlimited GitHub Actions** 100% free. Your email/phone credentials are NEVER stored in the repo — they go in encrypted GitHub Secrets in Step 4.)*

1. Go to [github.com/new](https://github.com/new).
2. Name it `olivia-la-tickets` (or anything you like).
3. Select **Public** and leave "Add a README" **unchecked**, then click **Create repository**.

### Step 2: Push this folder to GitHub
Run these commands in Terminal on your Mac (replace `YOUR_USERNAME` with your GitHub username):
```bash
cd /Users/scott/.gemini/antigravity/scratch/olivia-ticket-tracker
git remote add origin https://github.com/YOUR_USERNAME/olivia-la-tickets.git
git push -u origin main
```
*(If Git prompts for a password, sign in via GitHub's prompt or use a Personal Access Token.)*

### Step 3: Turn on GitHub Pages (your live phone dashboard)
1. In your GitHub repo, go to **Settings → Pages**.
2. Under **Build and deployment → Source**, choose **Deploy from a branch**.
3. Select branch **`main`** and folder **`/docs`**, then click **Save**.
4. In ~1 minute, your live dashboard will be online at:
   `https://YOUR_USERNAME.github.io/olivia-la-tickets/`
5. Open that link in **Chrome on your Pixel 10**, tap the **⋮ menu → Add to home screen** — now it works like a dedicated app with zero bloat!

### Step 4: Add your Email-to-SMS Secrets (encrypted & private)
In your GitHub repo, go to **Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret Name | Value |
| :--- | :--- |
| `SMTP_USER` | Your Gmail address (e.g., `you@gmail.com`) |
| `SMTP_PASSWORD` | A 16-character [Google App Password](https://myaccount.google.com/apppasswords) *(not your normal Gmail password; requires 2-Step Verification)* |
| `SMS_GATEWAY_EMAIL` | Your 10-digit phone number + carrier gateway (see table below) |

**Common Carrier Email-to-SMS Gateways:**
- **T-Mobile / Mint:** `1234567890@tmomail.net`
- **Google Fi:** `1234567890@msg.fi.google.com`
- **AT&T:** `1234567890@mms.att.net` *(or `@txt.att.net`)*
- **Verizon / Visible:** `1234567890@vzwpix.com` *(or `@vtext.com`)*

**Optional Secrets:**
- `DISPLAY_TIMEZONE`: e.g. `America/Denver` or `America/Los_Angeles` (defaults to `America/Los_Angeles`)
- `QUIET_HOURS_ENABLED`: `true` (default) or `false` if you want 3 AM texts too
- `MAX_PRICE`: `300` (default)
- `SEATGEEK_CLIENT_ID`: optional free key from [seatgeek.com/account/develop](https://seatgeek.com/account/develop)

### Step 5: Test it right from GitHub!
1. Go to the **Actions** tab in your repo → click **Olivia Rodrigo LA Ticket Tracker**.
2. Click **Run workflow** → set `test_sms` to `true` → click **Run workflow**.
3. You should get a test text on your Pixel 10 within ~30 seconds!
4. Run it once more with `test_sms` = `false` to refresh your live dashboard immediately. After that, it runs automatically 24/7!

---

## Local Usage (Optional)
```bash
python3 olivia_la_tracker.py --dry-run --dashboard-dir docs
python3 olivia_la_tracker.py --test-sms
python3 -m unittest -v test_tracker.py
```
