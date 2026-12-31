# PRAYOGA pilot: set-up guide (AWS, Azure)

The pilot runs the whole web platform on **one Linux virtual machine** with Docker: Caddy (HTTPS), the web front
end, the API, Keycloak (accounts), PostgreSQL, Redis and the calculation workers. Users' files are kept on the
VM's disk; on AWS they can live in S3 instead. Part A is the AWS walk-through; Part B maps each step to Azure;
Parts C and D are the same on both. Setting up on Azure only: `PILOT_GUIDE_AZURE.md` (the same, step by step).

What you need: a domain name you can add a DNS record to (e.g. `prayoga.example.org`), an e-mail address for the
HTTPS certificates, and an account on AWS or Azure. Prices change: use the
[AWS Pricing Calculator](https://calculator.aws/) or the [Azure Pricing Calculator](https://azure.microsoft.com/pricing/calculator/)
with the sizes below.

## Sizing

| Pilot | VM | Disk | `.env` |
| --- | --- | --- | --- |
| Up to ~20 active users | 8 vCPU, 32 GB RAM: AWS `m8i.2xlarge` or `m8a.2xlarge` (or `m7i.2xlarge`); Azure `D8s_v6` or `D8as_v6` (or `D8s_v5`) | 200 GB SSD (AWS gp3; Azure Premium SSD) | `WORKER_CONCURRENCY=3`, `WORKER_MEMORY=20g` |
| Demo / testing | 4 vCPU, 16 GB RAM (`m8i.xlarge`, `D4s_v6`) | 100 GB | `WORKER_CONCURRENCY=1`, `WORKER_MEMORY=8g` |

Each calculation uses up to 2 CPU threads; `WORKER_CONCURRENCY` is how many run at the same time (others wait in
the queue), and together they may use at most `WORKER_MEMORY`. Keep about 2 vCPU and 8 GB for the rest (Keycloak,
PostgreSQL, API). Check that the VM family is offered in your region; the previous generation works just as well.
WannierBerri jobs (Properties: AHC, SHC) use `WB_THREADS` BLAS threads each (default 2); keep
`WB_THREADS` × `WORKER_CONCURRENCY` ≤ the worker's cores (the machine's vCPUs minus those kept for the rest, and
minus `QE_CPUS` when the QE worker runs): e.g. 8 vCPU with `WORKER_CONCURRENCY=3` -> `WB_THREADS=2` (6 cores).
Refined WannierBerri results can differ by about 1% between thread counts (docs/PROPERTIES.md).

---

## Part A - AWS

Region: choose one near the users (e.g. Asia Pacific (Mumbai) `ap-south-1`).

### A1. Network access (security group)

EC2 → Security Groups → Create: name `prayoga-web`, inbound rules:

| Type | Port | Source |
| --- | --- | --- |
| HTTP | 80 | Anywhere (0.0.0.0/0, ::/0) - needed for the HTTPS certificate |
| HTTPS | 443 | Anywhere |
| SSH | 22 | **My IP** only (your office's address) |

Nothing else: PostgreSQL, Redis, Keycloak and the API are only reachable inside the VM.

### A2. The virtual machine

EC2 → Launch instance:

- Image: **Ubuntu Server 24.04 LTS** (64-bit x86).
- Type: see Sizing.
- Key pair: create one (keep the `.pem` file safe) - or use Session Manager instead of SSH.
- Network: the `prayoga-web` security group; "Auto-assign public IP" on.
- Storage: one gp3 volume of the size above, **encrypted** (default KMS key).
- Advanced details → Metadata: IMDSv2 **required**; if you will keep files in S3 (A7), set "Metadata response hop
  limit" to **2** (Docker containers are one hop further away).

Then EC2 → Elastic IPs → Allocate → Associate with the instance, so the address stays the same.

### A3. DNS

At your DNS provider (or Route 53), add an **A record**: `prayoga.example.org` → the Elastic IP. Wait until
`nslookup prayoga.example.org` shows it (minutes to an hour).

### A4. Docker and the code

```bash
ssh -i prayoga.pem ubuntu@prayoga.example.org
sudo apt-get update && sudo apt-get -y upgrade
curl -fsSL https://get.docker.com | sudo sh             # Docker Engine + the compose plugin
sudo usermod -aG docker ubuntu && exit                  # log in again so the group applies
ssh -i prayoga.pem ubuntu@prayoga.example.org
sudo apt-get install -y unattended-upgrades            # security updates of the OS
sudo snap install aws-cli --classic                     # aws cli (for backups to S3)
sudo mkdir -p /opt/prayoga && sudo chown ubuntu /opt/prayoga
git clone https://github.com/prayoga-qp/prayoga.git /opt/prayoga
```

The repository is private: GitHub asks for a user name and a **personal access token** (fine-grained, read-only,
this repository only) - better, give the VM a read-only **deploy key** so `git pull` never asks (step 5 of
`PILOT_GUIDE_AZURE.md` shows how; it is the same on AWS).

### A5. Settings

```bash
cd /opt/prayoga
cp deploy/.env.example deploy/.env && chmod 600 deploy/.env
python3 -c "import secrets; print(secrets.token_urlsafe(40))"   # run once per password below
nano deploy/.env
```

Fill in `PRAYOGA_DOMAIN`, `ACME_EMAIL`, `PRAYOGA_SECRET_KEY`, `POSTGRES_PASSWORD`, `KEYCLOAK_DB_PASSWORD`,
`KEYCLOAK_ADMIN_PASSWORD` (each a different random value), `PRAYOGA_BOOTSTRAP_ADMINS` (your e-mail),
`WORKER_CONCURRENCY` / `WORKER_MEMORY` (Sizing), and `KEYCLOAK_ADMIN_ALLOW` with your office's address
(e.g. `203.0.113.7/32`). Keep a copy of this file in a password manager: a restore needs it.

### A6. Start

```bash
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build   # first build: 10-20 min
docker compose -f deploy/docker-compose.yml ps           # all "running"; api, postgres, redis "healthy"
curl https://prayoga.example.org/api/health              # {"ok": true, ...}
```

The build needs internet access (Python packages). Then open
`https://prayoga.example.org`, sign up with the e-mail in `PRAYOGA_BOOTSTRAP_ADMINS`: that account is an admin
(Admin page). Continue with Part C.

### A7. Optional: users' files in S3

Instead of the VM's disk (the default), files can live in an S3 bucket (durable, no disk to grow). Uploads then go
from the browser straight to S3 (S3 itself refuses files larger than the size the user reserved); files above 64 MB go
as a multipart upload, which needs `PUT` in the bucket's CORS (below) and `s3:ListBucketMultipartUploads`,
`s3:ListMultipartUploadParts`, `s3:AbortMultipartUpload` in the role's policy.

1. S3 → Create bucket `prayoga-files-<something>` in the same region; **Block all public access** on; default
   encryption on.
2. Bucket → Permissions → CORS:
   ```json
   [{"AllowedOrigins": ["https://prayoga.example.org"], "AllowedMethods": ["GET", "POST", "PUT"],
     "AllowedHeaders": ["*"], "ExposeHeaders": ["ETag"], "MaxAgeSeconds": 3600}]
   ```
3. IAM → Roles → Create role for EC2 with this policy, then EC2 → the instance → Actions → Security → Modify IAM
   role:
   ```json
   {"Version": "2012-10-17", "Statement": [
     {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListMultipartUploadParts",
                                     "s3:AbortMultipartUpload"],
      "Resource": "arn:aws:s3:::prayoga-files-<something>/*"},
     {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:ListBucketMultipartUploads"],
      "Resource": "arn:aws:s3:::prayoga-files-<something>"}]}
   ```
4. Metadata hop limit 2 (A2), or:
   `aws ec2 modify-instance-metadata-options --instance-id i-... --http-put-response-hop-limit 2 --http-tokens required`
5. In `deploy/.env`: `PRAYOGA_STORAGE_BACKEND=s3`, `PRAYOGA_S3_BUCKET=prayoga-files-<something>`,
   `PRAYOGA_S3_REGION=ap-south-1`; then `docker compose ... up -d`.

Decide before users upload files: files already on the disk are not moved automatically (copy them with
`aws s3 sync` from the `prayoga_files` volume if needed).

### A8. Backups on AWS

- **Snapshots of the whole disk**: EC2 → Lifecycle Manager → Create policy (EBS snapshot policy, target the
  instance's volume, every 24 h, keep 14). Restores the whole VM state.
- **Application backups** (`deploy/backup.sh`, Part C2) copied to a separate S3 bucket
  `prayoga-backups-<something>` (block public access; a lifecycle rule deleting objects after e.g. 90 days). Give the
  instance role `s3:PutObject` on `arn:aws:s3:::prayoga-backups-<something>/*` and set
  `BACKUP_S3_URI=s3://prayoga-backups-<something>/pilot` in `deploy/.env`.

---

## Part B - Azure

| Step | Azure |
| --- | --- |
| Region | e.g. Central India |
| B1. Network (A1) | Create a **Network security group** `prayoga-web`: inbound allow TCP 80 and 443 from Any; TCP 22 from your address only. Attach it to the VM's network interface or subnet. |
| B2. VM (A2) | Virtual machines → Create: image **Ubuntu Server 24.04 LTS - x64 Gen2**; size (Sizing; the v6 sizes need an NVMe-capable image, which Ubuntu 24.04 Gen2 is); authentication: SSH public key; OS disk **Premium SSD** of the size above (encryption at rest is on by default); public IP: new, **Static**; select the `prayoga-web` NSG. Management: enable **System assigned managed identity** (for backups to Blob). |
| B3. DNS (A3) | A record `prayoga.example.org` → the VM's static public IP (or Azure DNS). |
| B4-B6 (A4-A6) | The same commands: `ssh azureuser@prayoga.example.org`, Docker, clone to `/opt/prayoga`, `.env`, `docker compose ... up -d --build`. Install `azcopy` instead of the aws cli (see Microsoft's "Get started with AzCopy"). |
| Files | Kept on the VM's disk (Azure Blob Storage has no S3 interface; the disk is the pilot's store). |
| B8. Backups (A8) | **Azure Backup** for the VM: VM → Backup → Enable (daily policy, keep 14-30 days) - restores the whole VM. Application backups: a Storage account → container `backups` (private); give the VM's managed identity the role **Storage Blob Data Contributor** on that container; in `deploy/.env` set `BACKUP_AZURE_URL=https://<account>.blob.core.windows.net/backups`, and the backup uses the VM's managed identity (Part C2). A lifecycle management rule can delete blobs older than 90 days. |

---

## Part C - after the first start (AWS and Azure)

### C1. Keycloak (accounts)

Open `https://prayoga.example.org/auth/admin/` (only from `KEYCLOAK_ADMIN_ALLOW` addresses) and sign in with
`KEYCLOAK_ADMIN_USER` / `KEYCLOAK_ADMIN_PASSWORD`. In the **master** realm, create your own permanent admin user
(Users → Add user, role `admin`), sign in with it, and delete the temporary bootstrap admin. Then, in the
**prayoga** realm (**prayog** on installs from before the rename):

- Realm settings → Email: your SMTP server (password-reset e-mails need it).
- Identity providers: Google and/or ORCID sign-in, if wanted (client id/secret from Google Cloud / ORCID).
- Realm settings → Security defenses → Brute force detection: on (the pilot set-up locks an account for up to 15
  minutes after 10 wrong passwords).

The realm file (`deploy/keycloak/prayoga-realm.json`) is imported only when the realm does not exist yet; later
changes are made in this console.

The registration form asks for "Organization(s) affiliated with", "Country", and two tick boxes: **"I'm joining
PRAYOGA as a student in a course"** (the account starts with illustrative projects closed, see
[Classes](guide/CLASSES.md)) and **"I want to teach with PRAYOGA"** (a request for the Teacher permission, decided
under Admin → Access requests). A new installation has them from the realm file. **An existing server gets them by
running `deploy/keycloak-profile.sh` once** after the update that brings them (the stack running; safe to run again).

### C2. Nightly backups

```bash
sudo mkdir -p /var/backups/prayoga && sudo chown ubuntu /var/backups/prayoga
cd /opt/prayoga && deploy/backup.sh                     # try once: databases + files, then the copy off the VM
crontab -e                                             # add:
15 2 * * *  cd /opt/prayoga && deploy/backup.sh >> /var/backups/prayoga/backup.log 2>&1
```

Each backup is a folder with `prayoga.dump`, `keycloak.dump`,
`files.tar.gz` and `SHA256SUMS`; local copies older than `BACKUP_KEEP_DAYS` (14) are removed.

**Test a restore** before real users arrive, e.g. on a second VM: install as above, copy a backup folder there,
then `deploy/restore.sh /var/backups/prayoga/<time>` (it checks the checksums, stops the site, drops and restores both
databases - Keycloak's first - and the files, each onto an empty target, checks the migration, the row counts, Keycloak's accounts and the number of
files on the volume against the archive, and starts the site again; any error or failed check stops it before the site
starts). It takes backup.sh's files archive (`files/...`) and a copy of the volume (`./...`) alike. Use the same `deploy/.env` values.

### C3. Monitoring

- An external uptime check (e.g. UptimeRobot, AWS CloudWatch Synthetics, Azure Monitor availability test) on
  `https://prayoga.example.org/api/health`, alerting you by e-mail.
- Disk space: `df -h /` and `docker system df` weekly, or a cloud alert at 80 % (users' files and backups grow).
- Status and logs: `docker compose -f deploy/docker-compose.yml ps`, `... logs --since 1h api worker`
  (logs are rotated: 5 × 20 MB per service).
- In the web app: Admin → Users (usage, plans, access requests) and the Jobs page.

---

## Part D - running the pilot

**Updates** (a new version on GitHub) - one command:

```bash
cd /opt/prayoga && deploy/update.sh
```

Servers installed before the PRAYOGA rename: see docs/RENAME_PRAYOGA.md, "Upgrading a server installed before the
rename" (leave PRAYOGA_VOLUME_PREFIX, PRAYOGA_DB_NAME and PRAYOGA_KEYCLOAK_REALM unset).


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

**Shared projects (v1.0)**: users share projects with each other (docs/guide/SHARING.md). For administrators:

- Admins open any project read-only; each view is in the audit log (Admin → Audit, action `admin.view`). To keep
  admins to users, plans, quotas and job status only, set `PRAYOGA_ADMIN_CAN_VIEW_PROJECTS=false` in `deploy/.env`
  and `deploy/update.sh --rebuild`.
- Removing a user's project or file (an account closed, a file that should not be there): **Admin → Users → the user →
  Projects** - Delete, with a reason; the owner gets a notice, the audit log keeps owner, name, files and reason. A
  project with a queued or running job is refused until the job is cancelled (Admin → Running jobs, or the user's
  Jobs tab).
- Invitations go only to active accounts: with `PRAYOGA_REQUIRE_APPROVAL=true`, activating an account is also what
  makes it invitable.
- Storage of a shared project counts against its owner: a user over their storage may be the owner of a project
  others upload to (Admin → Users → the user → Projects shows each project's files, their size and who it is shared with).
- Audit actions: `project.member_invited`, `project.invitation_accepted` / `_declined`, `project.member_role`,
  `project.member_removed`, `project.member_left`, `project.transferred`, `admin.view`, `admin.project_deleted`,
  `admin.file_deleted`.

**OS updates**: unattended-upgrades installs security updates; reboot now and then (`sudo reboot`; everything
starts again by itself).

**Security checklist**

- [ ] SSH only from your address; no other inbound ports than 80/443.
- [ ] `deploy/.env`: all values random and different, file mode 600, a copy in a password manager.
- [ ] `KEYCLOAK_ADMIN_ALLOW` set; the bootstrap Keycloak admin replaced by a personal one.
- [ ] `PRAYOGA_REQUIRE_APPROVAL=true`: new accounts wait for an admin before they can compute.
- [ ] Nightly backups copied off the VM, and a restore tested.
- [ ] Disk snapshots / Azure Backup on.
- [ ] Uptime check on `/api/health`.

**Troubleshooting**

| Symptom | Look at |
| --- | --- |
| No HTTPS certificate / browser warning | DNS must point to the VM and ports 80 and 443 must be open; `docker compose ... logs caddy` |
| "Unsafe production settings" in `logs api` | the named `.env` value (secret key length, https address, ...) |
| Login page does not load | `logs keycloak` (first start takes ~1 min); `PRAYOGA_DOMAIN` must match the address used |
| Jobs stay "queued" | `ps` (worker running and healthy?), `logs worker` |

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
