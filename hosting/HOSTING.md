# Hosting Verilo on a Linux server

This is an extra way to run Verilo: on a rented Linux server (a VPS) with your own domain, open to the internet.
The Windows setup (`start.ps1`, `deploy.ps1`) is unchanged and still works.

ClearYield can share the same server. Its guide is `hosting/HOSTING.md` in the ClearYield repo. Steps 1 to 3 below
are done once per server, for both apps.

## What runs

Everything runs in Docker. Only the proxy can be reached from the internet.

| Service | What it is | Reachable from |
|---|---|---|
| `proxy` (Caddy) | HTTPS for every app on the server, with free certificates from Let's Encrypt | the internet (ports 80, 443) |
| `web` | the website (`next start`) | the proxy only |
| `workers` | the news pipeline (`pipeline --loop`) | nobody (it calls out) |
| `db` | Postgres, the same Supabase image the CLI uses | Verilo's services only |
| `auth` | sign-in (GoTrue), set as `supabase/config.toml` has it | Verilo's services only |
| `rest` | the database's API (PostgREST) | Verilo's services only |
| `gateway` | gives `auth` and `rest` the paths supabase-js expects (in place of Kong) | Verilo's services only |
| `ollama` | optional: the local AI model for tags | Verilo's services only |

Visitors' browsers never talk to Supabase: only the website's server does. So the database, sign-in and its API
have no way in from outside.

## 1. Rent a server

- **Size:** 4 vCPU and 8 GB of memory is comfortable for Verilo and ClearYield together, with room to build. 4 GB
  is the least: in a test with a small database everything together used about 0.6 GB, but building the website
  and the first big batch of articles need more. Check real use on home-server first (`docker stats`, Task Manager).
- **With Ollama** (the local tagging model) add several GB; then take 16 GB. Or use a cloud model for tags (step 6).
- **Disk:** 40 GB or more.
- **System:** Ubuntu 24.04 LTS. Pick a data centre in Europe.
- Any provider works: Hetzner, Netcup, Contabo, DigitalOcean and others have this size for roughly €5–15 a month.
  Check their current prices.

## 2. Set up the server (once)

Log in as root (`ssh root@SERVER_IP`), then:

```sh
# A user for the apps, allowed to use sudo and Docker
adduser deploy
usermod -aG sudo deploy
mkdir -p /home/deploy/.ssh && cp ~/.ssh/authorized_keys /home/deploy/.ssh/ && chown -R deploy:deploy /home/deploy/.ssh

# Updates install themselves
apt update && apt upgrade -y && apt install -y unattended-upgrades git

# Docker
curl -fsSL https://get.docker.com | sh
usermod -aG docker deploy

# Firewall: only SSH and the web
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp && ufw enable

# 2 GB of swap, so building the website never runs out of memory
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

Then log in as `deploy` from now on. Docker ignores ufw for ports it publishes, so publish nothing but the
proxy's 80 and 443 (the compose files publish nothing else).

## 3. Point the domain at the server

At the company where you bought the domain, add DNS records:

| Type | Name | Value |
|---|---|---|
| A | `verilo` | the server's IPv4 address |
| A | `clearyield` | the server's IPv4 address |
| AAAA | (the same two names) | the server's IPv6 address, if it has one |

That gives `verilo.yourdomain.com` and `clearyield.yourdomain.com`. The proxy gets the HTTPS certificates by itself
once these records point at the server, which can take a few minutes up to a few hours.

## 4. Email

Verilo sends sign-in links and briefings by email, so it needs a real mail service (SMTP). Any works: Resend,
Postmark, Brevo, Amazon SES, or your mail provider's SMTP. Use the same one as home-server if it's a service (its
settings are in home-server's `apps\web\.env.local`).

Send from an address at your domain (for example `briefing@yourdomain.com`) and add the DNS records the mail
service gives you (SPF, DKIM, and a DMARC record), or the emails land in spam.

## 5. Install Verilo

As `deploy`:

```sh
git clone https://github.com/antonis00/Verilo.git ~/verilo
cd ~/verilo
git checkout linux-hosting        # until this branch is merged into main; then stay on main
hosting/setup-env.sh              # makes hosting/.env with every secret
nano hosting/.env                 # fill in VERILO_DOMAIN, SMTP_*, BRIEFING_FROM, NEXT_PUBLIC_*
nano workers/.env                 # the AI settings and Groq keys (copy home-server's workers\.env)
ACME_EMAIL=you@yourdomain.com hosting/deploy.sh
```

`ACME_EMAIL` is needed only the first time: it's where Let's Encrypt writes if a certificate has a problem. It's
kept in `~/proxy/.env`, with the domains.

`deploy.sh` backs up, applies the migrations, builds the images, loads the sources and topics, starts everything,
checks the website answers, and adds Verilo to the proxy. Run it again for every update.

When moving from home-server, do step 8 before people start using the new site.

## 6. The tagger (Ollama or a cloud model)

On Windows, tags come from Ollama on the same computer (`VERILO_AI_TAGGER=ollama:gemma4:e4b`). On the server you
can:

- **Run Ollama here:** add `COMPOSE_PROFILES=ollama` to `hosting/.env` and run `deploy.sh`. It downloads the model
  the first time. It needs several GB of memory, and on a server's CPU without a graphics card it may be slower
  than on home-server. Check the Ollama version home-server runs (`ollama --version`) supports the model;
  `compose.yaml` pins `ollama/ollama:0.24.0`.
- **Or use a cloud model:** set `VERILO_AI_TAGGER` in `workers/.env` to a small model on a provider you have keys
  for, such as `groq:<model>` (Groq's model list changes; check it). It uses the shared Groq keys, which ClearYield
  uses too: watch the daily allowance.

Without either, the pipeline still runs; articles just wait for tags.

## 7. Before going public

Today Verilo is only on your tailnet. On the internet anyone can reach it, so check these first:

- **Sign-ups are closed** (`VERILO_SIGNUPS_CLOSED=true`): accounts copied from home-server can sign in, nobody new
  can. Open them (`false`, then `deploy.sh`) only when you want strangers to join. Each sign-in sends an email,
  limited by `AUTH_EMAILS_PER_HOUR` for the whole site, one per address per `AUTH_EMAIL_GAP`, and 10 per visitor an
  hour in the app.
- **Known issue:** with sign-ups closed, someone new who asks for a link sees "We couldn't send the email just
  now". The sign-in service refuses them on purpose (`signup_disabled`), but the page doesn't say so. Fix it in
  `app/sign-in/actions.ts` before opening the site to many people.
- **Email:** the SPF, DKIM and DMARC records are set (step 4), and the sending limits of your mail plan cover the
  briefings.
- **The site's own pages:** set `NEXT_PUBLIC_OPERATOR`, `NEXT_PUBLIC_GOVERNING_LAW` and
  `NEXT_PUBLIC_CONTACT_EMAIL`, or the terms and privacy pages say these are "coming". A public site in the EU
  needs a working privacy contact.
- **Search engines** will find the site. There's no `robots.txt` yet; add one if you don't want it listed.
- **Headlines and excerpts** from the outlets become public. Verilo shows headlines, short excerpts and links,
  never whole articles; check this still fits each outlet's terms for a public site.
- **The Groq keys** don't get used more by visitors: summaries are written by the pipeline, at most
  `VERILO_SUMMARIES_PER_DAY` a day, whoever visits.
- **Editors:** the Desk is only for editor accounts. Make one with
  `docker compose -f hosting/compose.yaml run --rm workers python -m verilo_workers make-editor you@example.com`.

## 8. Moving from home-server

The order matters: stop the old pipeline, copy the database, restore it here, then switch. Readers keep their
accounts, saved stories, follows and settings. Everyone signs in once more on the new address.

**On home-server** (PowerShell):

```powershell
# 1. Stop the pipeline and the website, so nothing changes during the copy
Stop-ScheduledTask -TaskName server-verilo-pipeline
Stop-ScheduledTask -TaskName server-verilo-web

# 2. Dump the database (inside its container, then copied out; PowerShell's > would damage the file)
docker exec supabase_db_verilo pg_dump -U supabase_admin -d postgres -Fc -f /tmp/verilo.dump
docker cp supabase_db_verilo:/tmp/verilo.dump $HOME\verilo.dump

# 3. Copy it to the server, with the pipeline's settings
scp $HOME\verilo.dump deploy@SERVER_IP:~/
scp $HOME\server\Verilo\workers\.env deploy@SERVER_IP:~/verilo/workers/.env
```

From home-server's `apps\web\.env.local`, copy into the server's `hosting/.env`:
- `UNSUBSCRIBE_SECRET`: keep the same value, or the "Stop these emails" links in emails already sent stop working.
- `BRIEFING_FROM`, the `SMTP_*` settings and the `NEXT_PUBLIC_*` values (not `NEXT_PUBLIC_SUPABASE_*` or
  `NEXT_PUBLIC_SITE_URL`: the server makes those itself).

**On the server:**

```sh
cd ~/verilo
hosting/deploy.sh --no-pull             # if not done yet
hosting/restore.sh ~/verilo.dump --yes  # replaces this server's (empty) database with home-server's
```

`restore.sh` checks both have the same migrations (if not, update the older one first), empties the new database, loads the accounts and all the data,
and starts everything again. It ends with the number of accounts and stories: compare them with home-server.

Then open `https://verilo.yourdomain.com`, sign in, and check the front page, your saved stories and the Desk.

**Switching over:**
1. Leave home-server's Verilo stopped. Disable its tasks so they don't start again after a restart:
   `Disable-ScheduledTask -TaskName server-verilo-pipeline` and the same for `server-verilo-web`.
2. Tell readers the new address. The old tailnet address goes away with Tailscale.
3. Keep `verilo.dump` and home-server's database until the new site has run well for a week or two.

## Day to day

```sh
cd ~/verilo
hosting/deploy.sh                                        # update to the newest commit of the branch
docker compose -f hosting/compose.yaml ps                # what runs
docker compose -f hosting/compose.yaml logs -f workers   # the pipeline's log (web, auth, db likewise)
docker stats                                             # memory and CPU
```

**Backups:** add a nightly backup with `crontab -e`:

```
30 3 * * * cd ~/verilo && hosting/backup.sh >> ~/backups/verilo.log 2>&1
```

It keeps the last 14 in `~/backups/verilo/`. `deploy.sh` makes one before each update too. These stay on the same
server, so also copy them elsewhere now and then (`scp` to your PC, or a provider's backup or snapshot option):
a server that dies takes its backups with it.

**Restore** a backup the same way as the move: `hosting/restore.sh ~/backups/verilo/<file>.dump --yes`.

**Heartbeat:** set `VERILO_HEARTBEAT_URL` (healthchecks.io has a free plan) to get an email when the pipeline stops.
