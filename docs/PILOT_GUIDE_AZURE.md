# PRAYOGA pilot on Azure: set-up guide

The pilot runs the whole web platform on **one Azure Linux virtual machine** with Docker: Caddy (HTTPS), the web
front end, the API, Keycloak (accounts), PostgreSQL, Redis and the calculation workers. Users' files are kept on the
VM's disk. Backups: Azure Backup of the whole VM, plus nightly application backups copied to Blob Storage.
(`PILOT_GUIDE.md` is the same guide with AWS as well.)

In this guide the site's address is **`prayoga-qp.in`** - use a subdomain such as `app.prayoga-qp.in` if the bare
domain is used for something else; put your address wherever `prayoga-qp.in` appears below.

What you need: an Azure subscription where you can create resources, the DNS settings of the domain, and about two
hours. Prices change: use the [Azure Pricing Calculator](https://azure.microsoft.com/pricing/calculator/) with the
sizes below, and set a budget (step 9).

```
Internet ── 80/443 ── [NSG prayoga-web] ── VM prayoga-vm (Ubuntu 24.04, Docker)
                         22 from your office only        ├─ caddy (HTTPS) → web, api, keycloak
                                                         ├─ worker, beat, postgres, redis
                                                         └─ disk: users' files, databases
VM ── Azure Backup (Recovery Services vault, daily)
VM ── managed identity ── nightly backup.sh → Storage account / container "backups"
```

## Sizing

| Pilot | VM size | OS disk | `deploy/.env` |
| --- | --- | --- | --- |
| Up to ~20 active users | `Standard_D8s_v6` or `Standard_D8as_v6` (8 vCPU, 32 GB); if not offered in your region: `Standard_D8s_v5` | Premium SSD, 256 GB (P15) | `WORKER_CONCURRENCY=3`, `WORKER_MEMORY=20g` |
| Demo / testing | `Standard_D4s_v6` (4 vCPU, 16 GB) or `D4s_v5` | Premium SSD, 128 GB (P10) | `WORKER_CONCURRENCY=1`, `WORKER_MEMORY=8g` |

Each calculation uses up to 2 CPU threads; `WORKER_CONCURRENCY` is how many run at the same time (others wait in
the queue), and together they may use at most `WORKER_MEMORY`. About 2 vCPU and 8 GB stay free for Keycloak,
PostgreSQL and the API. The disk can be enlarged later (VM stopped → Disks → Size + performance).
WannierBerri jobs (Properties: AHC, SHC) use `WB_THREADS` BLAS threads each (default 2); keep
`WB_THREADS` × `WORKER_CONCURRENCY` ≤ the worker's cores (the machine's vCPUs minus those kept for the rest, and
minus `QE_CPUS` when the QE worker runs): e.g. 8 vCPU with `WORKER_CONCURRENCY=3` -> `WB_THREADS=2` (6 cores).
Refined WannierBerri results can differ by about 1% between thread counts (docs/PROPERTIES.md).

---

## 1. Resource group and region

Portal → Resource groups → Create: name **`prayoga-pilot`**, region near the users (e.g. **Central India**).
Everything below goes into this group, in this region.

## 2. Network security group (firewall)

Portal → Network security groups → Create: name **`prayoga-web`**, group `prayoga-pilot`. Then *Inbound security
rules* → Add:

| Priority | Name | Port | Protocol | Source | Action |
| --- | --- | --- | --- | --- | --- |
| 100 | `allow-https` | 443 | TCP | Any (Service tag *Internet*) | Allow |
| 110 | `allow-http` | 80 | TCP | Any (*Internet*) - needed for the HTTPS certificate | Allow |
| 120 | `allow-ssh-office` | 22 | TCP | *IP Addresses*: your office's public address, e.g. `203.0.113.7/32` | Allow |

Nothing else: PostgreSQL, Redis, Keycloak and the API are reachable only inside the VM. (Find your office address
with "what is my IP" from the office network; add a rule per address if you work from several places.)

## 3. The virtual machine

Portal → Virtual machines → Create → Azure virtual machine:

**Basics**
- Resource group `prayoga-pilot`; name **`prayoga-vm`**; region as above; availability options: *No infrastructure
  redundancy required* (one VM; Azure Backup covers recovery).
- Security type: **Trusted launch** (the default).
- Image: **Ubuntu Server 24.04 LTS - x64 Gen2**.
- Size: see Sizing ("See all sizes" and search e.g. `D8s_v6`). The v6 sizes use an NVMe disk controller; Ubuntu
  24.04 Gen2 supports it.
- Authentication: **SSH public key**, user name `azureuser`, key: *Generate new key pair* (download the `.pem` and
  keep it safe) or use your existing public key.
- Inbound port rules: *None* (the NSG from step 2 is attached below).

**Disks**
- OS disk size: see Sizing; type **Premium SSD (locally-redundant storage)**; *Delete with VM* off.
- Encryption at rest with a platform-managed key is on by default.

**Networking**
- Virtual network / subnet: new (defaults are fine).
- Public IP: *Create new* → SKU Standard, assignment **Static**.
- NIC network security group: **Advanced** → select **`prayoga-web`**.
- *Delete public IP and NIC when VM is deleted*: off.

**Management**
- **Enable system assigned managed identity**: on (the nightly backup uses it to write to Blob Storage).
- Auto-shutdown: **off** (the site must stay up).
- Guest OS updates: *Image default* (Ubuntu's unattended-upgrades is set up in step 5).

**Monitoring**: boot diagnostics on (managed storage account) - useful if the VM does not start.

Review + create. Afterwards note the VM's **public IP address** (VM → Overview).

## 4. DNS

At the DNS provider of `prayoga-qp.in` (or in an Azure DNS zone), add an **A record** for the site's address
(`PRAYOGA_DOMAIN`, e.g. `www`) → the VM's public IP, TTL 1 hour. Wait until `nslookup` returns that address (minutes
to an hour) - the HTTPS certificate is requested only after this works.

**Also reachable under another name** (e.g. the site is `www.prayoga-qp.in` and `https://prayoga-qp.in` should work
too): add an A record for that name as well (for the bare domain: host `@`, the same IP - a CNAME is not allowed
there), and set `PRAYOGA_REDIRECT_DOMAINS=prayoga-qp.in` in `deploy/.env` (step 6). It gets its own certificate and
redirects permanently to `PRAYOGA_DOMAIN`; logins and links always use the one main address.

## 5. Docker and the code

From your computer (Windows: PowerShell or Windows Terminal; the `.pem` from step 3):

```bash
ssh -i prayoga-vm_key.pem azureuser@prayoga-qp.in
```

On the VM:

```bash
sudo apt-get update && sudo apt-get -y upgrade
sudo apt-get install -y unattended-upgrades                 # automatic security updates of the OS
curl -fsSL https://get.docker.com | sudo sh                 # Docker Engine + the compose plugin
sudo usermod -aG docker azureuser

# AzCopy (for the nightly backups to Blob Storage), from Microsoft's package repository
curl -sSL -O https://packages.microsoft.com/config/ubuntu/24.04/packages-microsoft-prod.deb
sudo dpkg -i packages-microsoft-prod.deb && rm packages-microsoft-prod.deb
sudo apt-get update && sudo apt-get install -y azcopy

# a read-only deploy key: the VM can fetch the (private) repository without a password or token
ssh-keygen -t ed25519 -N "" -C "prayoga-vm deploy key" -f ~/.ssh/prayoga_deploy
printf 'Host github.com\n  IdentityFile ~/.ssh/prayoga_deploy\n  IdentitiesOnly yes\n' >> ~/.ssh/config && chmod 600 ~/.ssh/config
cat ~/.ssh/prayoga_deploy.pub                                # add this line on GitHub (below), then:

sudo mkdir -p /opt/prayoga && sudo chown azureuser /opt/prayoga
git clone git@github.com:prayoga-qp/prayoga.git /opt/prayoga     # first time: answer "yes" to GitHub's key
exit                                                        # log in again so the docker group applies
```

The repository is private. Before `git clone`: GitHub → the **prayoga-qp/prayoga** repository → Settings → **Deploy keys** →
Add deploy key: title `prayoga-vm`, paste the line printed by `cat`, **Allow write access off**. The VM can then only
read this one repository, and `git pull` never asks for a password. (If the repository was cloned with https and a
token earlier: `cd /opt/prayoga && git remote set-url origin git@github.com:prayoga-qp/prayoga.git`.)

## 6. Settings (`deploy/.env`)

```bash
ssh -i prayoga-vm_key.pem azureuser@prayoga-qp.in
cd /opt/prayoga
cp deploy/.env.example deploy/.env && chmod 600 deploy/.env
python3 -c "import secrets; print(secrets.token_urlsafe(40))"   # run once for each password below
nano deploy/.env
```

| Setting | Value |
| --- | --- |
| `PRAYOGA_DOMAIN` | the site's address from step 4, without https:// (e.g. `www.prayoga-qp.in`) |
| `PRAYOGA_REDIRECT_DOMAINS` | optional: other names that redirect to it, separated by spaces (e.g. `prayoga-qp.in`) |
| `PRAYOGA_ALSO_DOMAINS` | optional: other names served as the site itself, not redirected (e.g. an old name for a while); then run `deploy/keycloak-domains.sh` so that logins from them work. Later, move a name to `PRAYOGA_REDIRECT_DOMAINS` |
| `ACME_EMAIL` | `support@prayoga-qp.in` (Let's Encrypt's certificate notices) |
| `PRAYOGA_SECRET_KEY`, `POSTGRES_PASSWORD`, `KEYCLOAK_DB_PASSWORD`, `KEYCLOAK_ADMIN_PASSWORD` | each a **different** random value from the command above |
| `KEYCLOAK_ADMIN_USER` | e.g. `kcadmin` (temporary; replaced in step 8) |
| `KEYCLOAK_ADMIN_ALLOW` | your office's address, e.g. `203.0.113.7/32` (several: separated by spaces) |
| `PRAYOGA_BOOTSTRAP_ADMINS` | `["<the e-mail you will sign in with>"]` - that account is a PRAYOGA admin |
| `PRAYOGA_REQUIRE_APPROVAL` | `true` (new accounts wait for an admin before they can compute) |
| `WORKER_CONCURRENCY`, `WORKER_MEMORY` | from Sizing |
| `WB_THREADS` | optional, default 2: `WB_THREADS` × `WORKER_CONCURRENCY` ≤ the worker's cores (Sizing) |
| `BACKUP_AZURE_URL` | `https://<storage account>.blob.core.windows.net/backups` (step 7) |
| `PRAYOGA_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_FROM` | `smtp.titan.email`, `587`, `support@prayoga-qp.in`, its mailbox password, `PRAYOGA <support@prayoga-qp.in>` ("Mail" in step 8) |

Keep a copy of the filled-in `deploy/.env` in a password manager: a restore on a new VM needs the same values.

## 7. Storage account for backups

Portal → Storage accounts → Create:
- Group `prayoga-pilot`; name e.g. **`prayogabackups`** (globally unique, lower case); same region; performance
  *Standard*; redundancy **ZRS** or **GRS** (a copy outside the VM's datacenter).
- Advanced: *Allow enabling anonymous access on individual containers* **off**; minimum TLS 1.2.
- Data protection: blob **soft delete** on (e.g. 14 days).

Then:
1. Storage account → Containers → **+ Container** `backups`, access level *Private*.
2. Container `backups` → **Access control (IAM)** → Add role assignment → role **Storage Blob Data Contributor** →
   *Managed identity* → Virtual machine → `prayoga-vm`.
3. Storage account → **Lifecycle management** → Add rule: delete blobs in `backups/` 90 days after they were
   created.
4. In `deploy/.env`: `BACKUP_AZURE_URL=https://prayogabackups.blob.core.windows.net/backups`.

## 8. Start the platform

```bash
cd /opt/prayoga
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build   # first build: 10-20 min
docker compose -f deploy/docker-compose.yml ps        # all "running"; api, postgres, redis, worker "healthy"
curl https://prayoga-qp.in/api/health                  # {"ok": true, ...}
```

The build needs internet access (Python packages). Open
`https://prayoga-qp.in` and **sign up with the e-mail in `PRAYOGA_BOOTSTRAP_ADMINS`** - that account gets the Admin
page.

**Keycloak** (accounts and passwords): open `https://prayoga-qp.in/auth/admin/` (works only from
`KEYCLOAK_ADMIN_ALLOW` addresses) and sign in with `KEYCLOAK_ADMIN_USER` / `KEYCLOAK_ADMIN_PASSWORD`.
- **master** realm: Users → Add user (your personal admin), set a password, Role mapping → `admin`; sign in with it
  and delete the temporary bootstrap admin.
- **prayoga** realm (**prayog** on installs from before the rename) → Realm settings → **Email**: the SMTP server for
  password-reset and verification e-mails ("Mail" below). Azure blocks outgoing connections on port 25: use 587
  (STARTTLS) or 465 (SSL).
- **prayoga** realm (**prayog** on installs from before the rename) → Identity providers: Google and/or ORCID sign-in if wanted (client id/secret from Google Cloud /
  ORCID).
- Brute-force protection is already on (an account is locked for up to 15 minutes after 10 wrong passwords).

**Mail** (needed for v1.0: Keycloak cannot send "Forgot password" or "Verify email" mails without it; PRAYOGA's own
notices, e.g. expiry warnings, use it too). The site sends from the support mailbox at Titan Mail, so replies reach
support:

1. **Sending address:** `PRAYOGA <support@prayoga-qp.in>` (the existing Titan mailbox; a separate no-reply mailbox
   would be an extra paid seat). SMTP server `smtp.titan.email`, port **587** (STARTTLS) or 465 (SSL), user = the
   mailbox address, password = the mailbox password. In Titan, turn on **third-party app access** for the mailbox
   (else SMTP answers 535). Check the plan's daily sending limit (verification mails at
   the start of a course arrive all at once).
2. **DNS for prayoga-qp.in** (at the domain's DNS provider): the **SPF** and **DKIM** records exactly as Titan's admin
   panel shows them (email authentication settings), and a **DMARC** record, e.g. `_dmarc` TXT
   `v=DMARC1; p=none; rua=mailto:support@prayoga-qp.in` to start with (tighten to `p=quarantine` once reports show
   the mail passes). Without them the mails land in spam. Check with Titan's panel or an online SPF / DKIM checker.
3. **PRAYOGA**: the `PRAYOGA_SMTP_*` settings in `deploy/.env` (step 6) with port **587** - PRAYOGA's sender speaks
   STARTTLS only, not SSL on 465 - then `deploy/update.sh --rebuild`.
4. **Keycloak**: **prayoga** realm → Realm settings → **Email**: From `support@prayoga-qp.in`, display name
   `PRAYOGA`, reply-to the same; host `smtp.titan.email`, port 587 with *Enable StartTLS* (or 465 with *Enable SSL*);
   *Enable authentication* with the mailbox address and password; **Test connection** (sends to the admin's own
   address). Then Realm settings → **Login**: **Forgot password** on and **Verify email** on. With Verify email on,
   existing accounts whose address is not verified are asked to verify it at their next sign-in (one mail each).
5. **Test**: register a new account (the verification mail arrives, the link works); "Forgot password?" on the sign-in
   page (the reset mail arrives, the new password works); and one PRAYOGA mail:
   `docker compose -f deploy/docker-compose.yml exec api python -c "from prayoga_server.cleanup import send_email; print(send_email('<your address>', 'PRAYOGA test', 'It works.'))"`
   (prints `True`; `False` means see `... logs api`). Check that the mails are not in spam.

The realm file (`deploy/keycloak/prayoga-realm.json`) is imported only on the very first start; later changes are
made in this console.

**Sign-up fields** *Organization(s) affiliated with* and *Country* (a list of all countries): a new installation
has them from the realm file. On a platform that was already running before they were added, add them once with

```bash
cd /opt/prayoga && KEYCLOAK_ADMIN_USER=<your admin> KEYCLOAK_ADMIN_PASSWORD='<password>' deploy/keycloak-profile.sh
```

(without the two settings it uses those in `deploy/.env`). It is safe to run again. Existing users are asked for the
two fields once, at their next sign-in; the values then appear in Admin → Users (and in the usage CSV). The fields
are defined in `deploy/keycloak/user_profile.py`; after changing them, run the script again. They can also be
edited in Keycloak: prayoga (prayog before the rename) → Realm settings → User profile.

## 9. Backups, monitoring and cost alerts

**Azure Backup (the whole VM)**: VM → **Backup** → Recovery Services vault: create new (`prayoga-vault`, group
`prayoga-pilot`) → policy type **Enhanced** (needed for Trusted Launch VMs) → daily, keep 14-30 days → Enable backup.
Then *Backup now* once. Do not choose the "agentless crash-consistent" option: the v6 sizes do not support it.

**Nightly application backups** (both databases and the users' files, checked with SHA256 sums, copied to the
`backups` container):

```bash
sudo mkdir -p /var/backups/prayoga && sudo chown azureuser /var/backups/prayoga
cd /opt/prayoga && deploy/backup.sh                                 # try once; the output ends with "backup done"
crontab -e                                                         # add this line:
15 2 * * *  cd /opt/prayoga && deploy/backup.sh >> /var/backups/prayoga/backup.log 2>&1
```

Check in the portal (Storage account → Containers → `backups`) that a folder with `prayoga.dump`, `keycloak.dump`,
`files.tar.gz` and `SHA256SUMS` arrived. Local copies on the VM are kept 14 days (`BACKUP_KEEP_DAYS`).

**Test a restore** before real users arrive: create a second small VM the same way (steps 3, 5, 6 with the same
`.env`, start it with step 8), copy a backup folder to it (`azcopy copy` from the container), then run
`deploy/restore.sh /var/backups/prayoga/<time>` - it checks the checksums, stops the site, drops and restores both
databases (Keycloak's first) and the files, each onto an empty target, checks them (the migration, the row counts,
Keycloak's accounts, the number of files on the volume against the archive) and starts the site again; any error or
failed check stops it before the site starts. Delete the test VM afterwards.

**Monitoring**
- Portal → Application Insights (or Azure Monitor) → **Availability test** (standard test) on
  `https://prayoga-qp.in/api/health`, with an e-mail alert. (UptimeRobot or similar works too.)
- VM → Alerts → alert rules on *Percentage CPU* (e.g. > 90 % for 30 min) and *OS Disk IOPS Consumed Percentage*.
- Disk space: `df -h /` weekly, or install the Azure Monitor Agent (VM insights) for a disk-space alert at 80 %.
- On the VM: `docker compose -f deploy/docker-compose.yml ps` and `... logs --since 1h api worker` (logs are
  rotated: 5 × 20 MB per service). In the web app: Admin → Users (usage, plans, access requests) and the Jobs page.

**Cost alert**: Cost Management → Budgets → a monthly budget for `prayoga-pilot` with an e-mail alert at 80 %.

## 10. Running the pilot

**Updates** (a new version on GitHub) - one command:

```bash
cd /opt/prayoga && deploy/update.sh
```

Servers installed before the PRAYOGA rename: see docs/RENAME_PRAYOGA.md, "Upgrading a server installed before the
rename" (leave PRAYOGA_VOLUME_PREFIX, PRAYOGA_DB_NAME and PRAYOGA_KEYCLOAK_REALM unset).

Upgrading to v1.0 on a server set up without mail: set up **Mail** (step 8) as part of the upgrade - the DNS records a
day ahead (they take time to spread), the `PRAYOGA_SMTP_*` settings before `deploy/update.sh`, the Keycloak e-mail
settings and the Forgot password / Verify email switches after it, then the test. Tell users beforehand that they will
be asked once to verify their e-mail address at their next sign-in.


It makes a backup, gets the new version (`git pull`), rebuilds and restarts only what changed (database changes are
applied when the api starts), and waits until every service is up and healthy - or stops and shows the log lines of
the one that is not. Then reload the site in the browser with Ctrl+Shift+R. `deploy/update.sh --rebuild` restarts
with the current version (e.g. after editing `deploy/.env`); `--no-backup` skips the backup.

The site stays up while the new images are built: the running containers are replaced only after every image has
been built, so if a build fails, the old version keeps running (fix the problem, then `deploy/update.sh --rebuild`).
The first update with NEGF Transport compiles Kwant (the transport solver) into the server image: about 5-10 extra
minutes, once. Check it afterwards (prints `Kwant solver: kwant.solvers.mumps`):
`docker compose -f deploy/docker-compose.yml exec worker python -c "from kwant.solvers import default; print('Kwant solver:', default.smodule.__name__)"`.
If Kwant could not be built, the site runs as before and NEGF calculations say that Kwant is missing.

**OS updates**: unattended-upgrades installs security updates; reboot now and then (`sudo reboot`; the site starts
again by itself). Keep the VM running - a stopped (deallocated) VM keeps its static IP and disks.

**Security checklist**
- [ ] NSG: 80 and 443 from the internet; 22 only from your office address.
- [ ] `deploy/.env`: every password random and different, mode 600, a copy in a password manager.
- [ ] `KEYCLOAK_ADMIN_ALLOW` set; the bootstrap Keycloak admin replaced by a personal one.
- [ ] `PRAYOGA_REQUIRE_APPROVAL=true`.
- [ ] Azure Backup enabled (Enhanced policy) and one backup done.
- [ ] Nightly `backup.sh` arriving in the `backups` container, and a restore tested.
- [ ] Availability test on `/api/health`; budget alert.

**Troubleshooting**

| Symptom | Look at |
| --- | --- |
| No HTTPS certificate / browser warning | DNS must point to the VM's IP and NSG ports 80 and 443 must be open; `docker compose ... logs caddy` |
| `ssh` times out | NSG rule 22 must allow your current public address; or VM → Connect → *Serial console* |
| "Unsafe production settings" in `logs api` | the named `.env` value (secret key length, `PRAYOGA_DOMAIN`, ...) |
| Login page does not load | `logs keycloak` (first start takes about a minute); `PRAYOGA_DOMAIN` must be the address in the browser |
| No password-reset e-mails | Keycloak → prayoga (prayog before the rename) → Realm settings → Email: port 587, not 25 (blocked on Azure); *Test connection* |
| Jobs stay "queued" | `ps` (worker running and healthy?), `logs worker` |
| `backup.sh` says "the copy to Azure Blob FAILED" (exit 3; the backup on the server is kept, `update.sh` continues) | it prints AzCopy's message. Check all three, in this order - each failure hides the next: **(1) the identity**: "Identity not found" / "no identity" / MSI errors → switch on the VM's system-assigned identity (VM → Identity); **(2) the role**: `AuthorizationPermissionMismatch` / 403 → give that identity *Storage Blob Data Contributor* on the storage account (or the `backups` container) and wait 5-10 min; **(3) the container**: 404 "container does not exist" → Storage account → Containers → **+ Container** `backups` (Private). `azcopy: command not found`: step 5. Check by hand: `AZCOPY_AUTO_LOGIN_TYPE=MSI azcopy list "$(grep ^BACKUP_AZURE_URL deploy/.env | cut -d= -f2-)"`; `BACKUP_AZURE_URL` must be `https://<account>.blob.core.windows.net/backups`. A failing copy does not stop the nightly backup, so look at its last lines now and then (on the live server it failed unnoticed every night until 20 Dec 2026) |
| SMTP `535` (authentication failed) from Titan although webmail works, on 587 and 465 alike | Titan → the mailbox's settings → turn on **third-party app access** (off by default for a mailbox: SMTP from other programs is refused until then). Then `live_check --send-test <your address>` and Keycloak's *Test connection* |

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
