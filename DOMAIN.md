# The trading desk office on meetgrandnash.com

The office (`/office`, or the front page once the domain is set up) is a little simulated office: every agent on
TIIM's desk is a character at its own desk, acting out each real task from the journal. Setups are argued at the
meeting table (Bull, Bear, the Technical Analyst, the Research Analyst, the Risk Officer and TIIM as judge, in
speech bubbles), the Research Analyst writes the brief on the whiteboard, the Scorekeeper posts results on the
scoreboard, the Executor's orders show on the TV, and between tasks people get coffee or take a break. Watch it
live, or replay any day at 60× to 3600× with the time slider. Below it: a timeline of every task, the task log,
the discussion board (debates, verdicts, briefs, Lab runs, a daily stand-up) and the last 14 days of activity. It reads the same
journal as the dashboard. It is read-only and can't place trades.

It reaches your domain through a **Cloudflare Tunnel**: the server connects out to Cloudflare, Cloudflare serves
`https://meetgrandnash.com` and passes visitors through the tunnel. No port is opened on the server, its IP
isn't published, and HTTPS is automatic.

## 1. Pick the hostname
* **`meetgrandnash.com`** (the root domain) works only if nothing else is on it. If your Grand Nash Studio
  website (or any other site) is on the root domain now, putting the desk there **replaces it**.
* A subdomain such as **`desk.meetgrandnash.com`** leaves everything else alone. Recommended if the domain has a
  website on it.

In Cloudflare, open the domain > **DNS** and look at the `A`/`AAAA`/`CNAME` records for the name you picked. If
one exists, Cloudflare refuses to add the tunnel there. Delete it only if you're sure nothing needs it.

## 2. Create the tunnel (Cloudflare dashboard)
1. Cloudflare dashboard > **Zero Trust** > **Networks** > **Tunnels** > **Create a tunnel**.
2. Type **Cloudflared**, name it `tiim`, **Save**.
3. On the install screen, choose **Debian** and copy the command shown under
   "If you already have cloudflared installed" (`cloudflared service install eyJ...`). That long text is the
   **token**. Treat it like a password.
4. Leave this page open and do step 3 on the server.

## 3. Connect the server
```
ssh root@YOUR_SERVER_IP
bash /opt/tiim/deploy/setup_domain.sh
```
Paste the token when asked (the whole copied command also works). The script:
* installs `cloudflared` and starts the tunnel as a service,
* asks for a dashboard password if there isn't one yet (it's going on the internet),
* sets `DASHBOARD_HOME=office` so the office is the front page and the full dashboard is at `/dashboard`,
* makes the dashboard listen only inside the server and closes port 8000.

Back in Cloudflare, the tunnel should show **Healthy**.

## 4. Add the hostname
In the tunnel > **Public Hostname** (called **Published application routes** in newer dashboards) >
**Add**:
* Subdomain: empty for `meetgrandnash.com`, or `desk` for `desk.meetgrandnash.com`
* Domain: `meetgrandnash.com`
* Service: **HTTP**, URL `localhost:8000`

Save. Open `https://meetgrandnash.com` (or your subdomain) and log in with any user name and your dashboard
password.

## 5. Optional: a second lock with Cloudflare Access
The dashboard password protects the site, and HTTPS keeps it private in transit. For an extra layer, in
**Zero Trust > Access > Applications > Add an application > Self-hosted**, enter the same hostname and add a
policy "Emails: your email". Cloudflare then emails you a one-time code before anyone reaches the login
prompt.

## Pages
| URL | What |
|---|---|
| `/` | the office (with `DASHBOARD_HOME=office`), otherwise the dashboard |
| `/office` | the office, always |
| `/dashboard` | the full dashboard, always |
| `/office?day=2026-12-10&agent=judge` | a given day, following one desk |

## Who sits where
| Desk | What shows up as its tasks |
|---|---|
| Research Analyst | market briefs (every 2 h) |
| News Wire | headlines Claude judged, earnings profiles |
| Technical Analyst | every setup found, real or virtual |
| Bull / Bear Advocates | their case, conviction and rebuttal for each debated setup |
| TIIM (head trader) | take / half / skip verdicts, weekly plans, start/resume |
| Risk Officer | trades sized, setups blocked, halts |
| Executor | orders placed or failed, stops moved, trades managed |
| Scorekeeper | trades graded, lessons learned, parameter tuning |
| Strategy Lab | nightly runs, new experiments, promotions and retirements |

Days follow your browser's time zone. Today's page refreshes every minute. A desk's light is green when it
worked in the last 30 minutes.
