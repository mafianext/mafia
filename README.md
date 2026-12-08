**English** | [Русский](README.ru.md)

# MafiaNext — Telegram bot + web game

The party game Mafia in two forms that share one database:

- **@MafiaNextBot** — the Telegram bot (`mafia_bot.py`).
- **MafiaNext Web** — the same game on a website, for people who play from a computer (or phone) and may not have Telegram. Everyone plays from their own device: secret roles, night moves, voting and tie duels happen on each player's screen. The host runs the game from theirs (`web_server.py` + `web/index.html`).

## Where to play

| Address | When to use it |
|---|---|
| **https://mafianext.duckdns.org** | The main address. Free domain from [DuckDNS](https://www.duckdns.org), HTTPS from Let's Encrypt via Caddy |
| **https://mafia.shamilganiev7.workers.dev** | The same site through Cloudflare Workers, for networks that block `duckdns.org` (for example, a school filter). See step 10 |
| **[t.me/MafiaNextBot](https://t.me/MafiaNextBot)** | The Telegram bot |

Both website addresses lead to the same server: rooms, accounts and points are shared. A login is remembered separately for each address.

Which version is live: https://mafianext.duckdns.org/static/version.txt (commit, deploy time, whether the services restarted). The same is in `<meta name="version">` on the main page.

The first page asks **how you will play**:
- **🌐 Everyone on their own device** — the online game: login, rooms, each player sees their role and votes on their own screen.
- **📱 One device for everyone** — the host passes one phone or computer around to show roles and enters moves and votes. No login; works offline once the page is loaded (`/static/offline.html`).

The choice is remembered; "Other way to play" on the login page (or `/?choose`) shows it again. Invite links (`/?room=3`) go straight to the online game.

The web server imports the bot's own code, so the rules, roles, night order, stories and points are identical. Rooms and games on the site and in Telegram are separate.

**Accounts.** On the site people log in with a username and password, or play as a guest. Someone who also plays in the bot sends `/web` to the bot, enters the code on the site, and gets **one account** with one nickname, one points total and one history for both.

## Files

| File | Purpose |
|---|---|
| `mafia_bot.py` | The bot. Includes `/web` (website codes), `/translate` and `/review` |
| `translations/*.json` | **All texts**, one file per language (`ru` is the reference). Edited through the translation system, committed automatically |
| `texts.py` | Loads `translations/*.json` and reloads them on the fly when a file changes |
| `i18n.py` | Translation suggestions: validation, review queue, language moderators |
| `web_server.py` | Web game server: rooms, game flow, logins, WebSocket updates |
| `web/index.html` | The multiplayer web app (served by `web_server.py`) |
| `web/offline.html` | "One device for everyone" version: the host runs the game from one device, works without a server |
| `deploy/mafiaweb.service` | systemd service for the web server |
| `deploy/Caddyfile` | HTTPS proxy config (Caddy gets the certificate automatically) |
| `deploy/cloudflare-worker.js` | Second address on Cloudflare Workers, for networks that block duckdns.org |
| `.github/workflows/deploy.yml` | Auto-deploy: every push to `main` updates the server |
| `requirements.txt` | Python packages |
| `.env`, `mafia.db` | Secrets and data. **Only on the server, never in Git** |

## How the web game works

- **Login:** username and password, or guest (just a nickname; it lives in that browser and can be saved later with a username and password in the profile).
- **"I have Telegram":** send `/web` to the bot, enter the 6-digit code on the site (valid 10 minutes, works once), choose a username and password. The same code later resets a forgotten password. A site account can also be linked from the profile: its history moves into the Telegram account.
- **Admin** (only the owner, `HOST_ID`, after linking their Telegram): find accounts and reset a password to a temporary one.
- **Leaderboard:** everyone who has played on the site, with points from all their games.
- **Layout:** two columns on a computer screen (actions on the left, story, players and line-up on the right), one column on phones.
- **Rooms:** create a room and share the invite link (`https://your-domain/?room=3`). The creator becomes the host.
- **Host** settings are the same as in the bot (and shared with it), plus one web-only setting:
  - **Night moves:** *via host* (classic: players gesture, the host enters choices) or *from own devices* (each role picks on their own screen; the host sees ✓ when someone has chosen and can still override).
  - **Voting:** *via host* or *from own devices* (secret ballots), same as the bot.
- **Players** see their role card (hidden until tapped), private results (Detective/Lawyer checks if enabled, "you were killed", Turncoat joining the Mafia), ballots, rock-paper-scissors duels, the dice roll, and the story once the host publishes it.
- Games survive server restarts and deploys: room state is saved after every action.
- Finished web games are written to the same `games` / `game_players` tables as bot games.

## One-time server setup

Everything happens on the existing Oracle VM (`158.101.99.123`) next to the bot. Run the commands from Cloud Shell or the server as shown.

### 1. Get a free domain (DuckDNS)

Passwords must travel over HTTPS, and HTTPS needs a domain.

1. Open [duckdns.org](https://www.duckdns.org) and sign in (GitHub or Google).
2. Add a subdomain, for example `mafianext` → `mafianext.duckdns.org`.
3. In **current ip** enter `158.101.99.123` and press **update ip**.

### 2. Open ports 80 and 443

**In the Oracle Cloud console:** Networking → Virtual cloud networks → your VCN → your subnet → *Default Security List* → **Add Ingress Rules**: Source CIDR `0.0.0.0/0`, IP protocol TCP, destination port range `80,443`.

**On the server** (Oracle's Ubuntu image also blocks ports in its own firewall):

Check where the `REJECT` rule is, then put the two new rules **above** it (rules are checked top to bottom; anything below `REJECT` never applies):

```bash
sudo iptables -L INPUT -n --line-numbers
```

If `REJECT` is on line 5, insert at 5 (otherwise use its number):

```bash
sudo iptables -I INPUT 5 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 5 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

### 3. Install Caddy (HTTPS)

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
```

### 4. Put the code on GitHub

1. Create a repository on github.com (public is fine, because secrets stay in `.env` on the server; for a private repo see *Private repository* below).
2. **Add file → Upload files** and drag in everything from this folder.
3. The `.github` folder is hidden on many computers and may not upload. If `.github/workflows/deploy.yml` is missing in the repo, create it: **Add file → Create new file**, type `.github/workflows/deploy.yml` as the name and paste the file's contents.

### 5. Turn `~/mafia` on the server into a copy of the repository

This is done once. After that the server updates itself from GitHub. On the server (`ubuntu@instance-...`):

```bash
cd ~/mafia
mkdir -p ~/backup && cp *.py .env mafia.db ~/backup/
rm -f mafia_bot.py texts.py
git init -b main
git remote add origin https://github.com/YOUR-USER/YOUR-REPO.git
git fetch origin main
git reset --hard origin/main
./venv/bin/pip install -r requirements.txt
```

`.env` and `mafia.db` stay untouched: they are ignored by Git.

### 6. Start the web server

```bash
sudo cp ~/mafia/deploy/mafiaweb.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mafiaweb
sudo systemctl restart mafiabot
sudo systemctl status mafiaweb --no-pager
```

Then point Caddy at your domain:

```bash
sed "s/YOUR-NAME.duckdns.org/mafianext.duckdns.org/" ~/mafia/deploy/Caddyfile | sudo tee /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

Open `https://mafianext.duckdns.org` — the game should load. The first start may take a minute while Caddy gets the certificate.

### 7. Tell the bot the site address

Add this line to `~/mafia/.env`, then restart the bot so `/web` shows the link:

```bash
echo "WEB_URL=https://mafianext.duckdns.org" >> ~/mafia/.env
sudo systemctl restart mafiabot mafiaweb
```

Then link your own Telegram account: send `/web` to the bot, open the site → **I have Telegram**, enter the code, choose a username and password. Your account becomes the site admin (Profile → Admin).

### 8. Connect GitHub auto-deploy

In the repository: **Settings → Secrets and variables → Actions → New repository secret**, three times:

| Name | Value |
|---|---|
| `SSH_HOST` | `158.101.99.123` |
| `SSH_USER` | `ubuntu` |
| `SSH_KEY` | the full contents of `oracle.key` (in Cloud Shell: `cat oracle.key`, copy everything including the `BEGIN` and `END` lines) |

Test it: **Actions → Deploy to Oracle VM → Run workflow**. A green check means the server pulled the code and restarted both services.

### 9. Connect translations to GitHub (optional)

Without this, approved translations still go live, but stay only on the server. With it, every approval is also a commit in the repository.

1. On GitHub: your avatar → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Name: `mafianext-translations`. Expiration: up to a year (put a reminder to renew it; the admin page shows an error when it expires).
3. **Repository access** → *Only select repositories* → `mafianext/mafia`.
4. **Permissions** → **Repository permissions** → **Contents** → *Read and write*. Nothing else.
5. **Generate token** and copy it (it's shown once).

On the server:

```bash
printf '\nGITHUB_TOKEN=paste-the-token-here\nGITHUB_REPO=mafianext/mafia\n' >> ~/mafia/.env
sudo systemctl restart mafiaweb
```

Check: Profile → Admin shows "GitHub connected".

### 10. A second address through Cloudflare (if a network blocks duckdns.org)

Some networks, like school filters, block dynamic-DNS domains such as `duckdns.org`. Cloudflare Workers gives a free second address, `mafianext.<your-name>.workers.dev`, that forwards everything (pages, logins, the live game connection) to the server. Both addresses work at the same time.

1. On [cloudflare.com](https://dash.cloudflare.com) (free plan): **Workers & Pages** → **Create** → **Start with Hello World** → name it `mafianext` → **Deploy**.
2. **Edit code** → delete everything → paste the contents of `deploy/cloudflare-worker.js` → **Deploy**.
3. On the server, make a secret key and copy it:
   ```bash
   openssl rand -hex 24
   ```
4. In Cloudflare: the worker → **Settings** → **Variables and Secrets** → **Add** → Type **Secret**, Name `PROXY_SECRET`, Value: the key → **Deploy**.
5. On the server, add the same key and restart the site:
   ```bash
   printf '\nPROXY_SECRET=paste-the-key\n' >> ~/mafia/.env
   sudo systemctl restart mafiaweb
   ```
6. Open `https://mafia.shamilganiev7.workers.dev` (the address is shown on the worker's page).

The key lets the server see each player's real IP through Cloudflare, so the login lockout after wrong passwords applies to that one player, not to everyone on the same network. Without the key the site still works.

Optionally, make the bot's `/web` message point to this address, so it works on the blocked network too: change `WEB_URL` in `~/mafia/.env` and run `sudo systemctl restart mafiabot`.

The free plan allows 100,000 requests a day; a page load is a few requests and a whole game over one live connection counts as one, so this is plenty.

## Translations

All texts live in `translations/<lang>.json`. Anyone with an account (website login or Telegram) can suggest a translation; the owner or a moderator of that language approves it.

- **Suggest on the website:** Translate page. Pick a language (with % done), filter untranslated lines, search, suggest. Your suggestions and their status are listed beside.
- **Suggest in Telegram:** `/translate` → pick a language → the bot sends untranslated lines one by one; reply with the translation, or press Skip / Stop.
- **Checks:** a translation must keep the original's placeholders (`{v}`), HTML tags (`<b>`) and valid word forms (`[he|she]`, `day | days`). Broken text is refused with an explanation. One person can have up to 20 suggestions waiting.
- **Review:** on the website (Review page: approve, reject, or edit and approve) or in Telegram — reviewers get each new suggestion with ✅/❌ buttons; `/review` lists pending ones. The author is told the decision.
- **Moderators:** Profile → Admin → tick language codes next to a person. A moderator reviews that language; their own edits there apply at once, like the owner's.
- **After approval:** the text is live in the bot and on the website within seconds (no restart) and committed to GitHub as `Translation tt: T.btn_play` with the author and reviewer. Commits that change only translations don't restart the server.
- **Editing the files directly on GitHub** also works: the deploy picks them up without a restart. A broken file is refused before it reaches the server.

## Everyday workflow

Edit a file on GitHub (pencil icon) or upload a new version → **Commit**. GitHub Actions deploys within about a minute. It first checks the new version in a temporary folder (Python compiles, translation files are valid JSON) and stops if something is broken, leaving the server untouched. Then it pulls the code, installs packages, and restarts the bot and the web server. Running games continue after the restart. Commits that change only `translations/` or READMEs are pulled without a restart.

**Patches.** Claude can't `git push` here, and the GitHub connector writes only whole files. So for changes it commits a small patch made with `git format-patch` into `patches/`; `.github/workflows/apply-patch.yml` applies it as a normal commit (`git am --3way`, original message and author), removes the patch, checks the result and starts the deploy. A patch that doesn't apply changes nothing and the run fails. This lets the whole project be steered from a phone.

The old Cloud Shell routine (`scp` + `ssh` + `systemctl restart`) is no longer needed. Don't edit files directly on the server either, because the next deploy overwrites them.

Logs on the server:

```bash
journalctl -u mafiaweb -n 50 --no-pager
journalctl -u mafiabot -n 50 --no-pager
```

## Troubleshooting

- **Site doesn't open:** check DuckDNS points to the right IP, both firewall steps (console *and* `iptables`) are done, and `sudo systemctl status caddy mafiaweb --no-pager` is green.
- **The `/web` code is rejected:** codes work for 10 minutes and only once; send `/web` again. If the bot doesn't know `/web` at all, it's still running the old version (check the deploy).
- **Someone forgot their password:** with Telegram, they send `/web` and set a new one. Without Telegram, you reset it in Profile → Admin and give them the temporary password.
- **Deploy fails at `git fetch`:** the server folder isn't a Git copy yet (step 5) or the repo is private (see below).
- **Deploy fails at SSH:** the `SSH_KEY` secret must contain the whole key, including the first and last lines.
- **"Connection lost — reconnecting…" on the site:** the web server is restarting (a deploy) or stopped. Check `journalctl -u mafiaweb`.

## Private repository

If the repo is private, the server needs read access:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/github_deploy -N ""
cat ~/.ssh/github_deploy.pub
printf "Host github.com\n  IdentityFile ~/.ssh/github_deploy\n" >> ~/.ssh/config
cd ~/mafia && git remote set-url origin git@github.com:YOUR-USER/YOUR-REPO.git
```

Paste the printed key into the repo under **Settings → Deploy keys → Add deploy key** (read-only), then run `git fetch origin main` once and answer `yes`.

## Good to know

- **Passwords** are stored only as scrypt hashes. After 5 wrong attempts a username is locked for 10 minutes (a reset lifts the lock).
- **Languages:** untranslated lines fall back to Russian. The Translate page shows exactly what's missing per language.
- **Settings are shared with the bot** (for linked accounts), but the bot keeps its own copy in memory: a change made on the site reaches the bot after its next restart (every deploy restarts it). The bot also drops the web-only *Night moves* setting when it saves its own settings, so check it before a web game.
- **Site data** lives in the same `mafia.db` in tables the bot doesn't use: `web_accounts`, `web_guests` (site-only profiles), `web_rooms`, `web_games`, `link_codes` (shared with `/web`), `tr_suggestions`, `tr_moderators`.
- The 1 GB Micro VM handles the bot, the web server and Caddy together with room to spare for a few dozen simultaneous players.
