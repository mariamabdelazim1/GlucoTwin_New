# Oracle deployment

This deployment runs the Node API and restricted LinX receiver as systemd services.
Docker Compose runs PostgreSQL 17 and Caddy. The React/Flutter builds and Python
prediction service are not deployed by these files.

## Current server

Deployment status: API, PostgreSQL, LinX receiver, and the backup timer are
running. OCI has stateful public TCP ingress rules for destination ports 80 and
443. Both public health URLs returned HTTP 200 with trusted Let's Encrypt TLS
certificates. A synthetic-patient test through public HTTPS passed, including
login, upload authentication, persisted glucose, duplicate retries, snapshot
access and its upload URL, and credential revocation. The temporary patient was
removed. The original migration preserved 6 users, 168,723 readings, and 1 LinX
connection. The phone's LinX URL still needs to be changed by its owner before
real sensor uploads can be confirmed.

The Flutter browser CORS preflight passed for `http://127.0.0.1:5173`.
PostgreSQL and the Node ports 5432/8787/8788 were confirmed unreachable from the
public internet. Certificates are automatically renewed by Caddy; the issued
certificates were verified to expire on April 1, 2027.

- SSH: `ubuntu@92.6.26.54` using the owner's existing private key.
- LinX origin: `https://linx.92-6-26-54.sslip.io`
- Application API origin: `https://api.92-6-26-54.sslip.io`
- Source: `/opt/glucotwin/source` (base Git revision `9cead95ba07ec48e6b057c041e088cea5bbc3246`, plus the deployed patient snapshot `linxUpload.uploadUrl` change).
- Deployment files: `/opt/glucotwin/deploy`.
- Secrets: `/etc/glucotwin/*.env`, owned by root with mode 600.
- Backups: `/var/backups/glucotwin`, owned by root with mode 700.

The owner elected to continue on the existing A2.Flex instance after being told
that this shape is outside the documented Always Free compute allowance. Moving
to A1 is a separate migration; these files support ARM64 and x86-64 Node runtimes.

The sslip.io names resolve the IP encoded in the hostname. They depend on that
third-party DNS service and do not follow an IP change. For a new IP, replace the
hosts in `/etc/glucotwin/hosts.env` and `LINX_UPLOAD_BASE_URL` in `api.env`, restart
the API and Caddy, and update LinX. A domain controlled by the owner can replace
these hostnames later.

## Service management

```sh
sudo systemctl status glucotwin-api glucotwin-linx glucotwin-stack
sudo journalctl -u glucotwin-api -u glucotwin-linx --since '15 minutes ago'
sudo systemctl restart glucotwin-api glucotwin-linx
cd /opt/glucotwin/deploy
sudo docker compose ps
sudo docker compose logs --tail=50 caddy
```

The firewall service allows only web ports 80/443 in addition to existing host
rules. OCI security lists or NSGs must also allow inbound TCP 80/443. PostgreSQL
is published only on `127.0.0.1:5432`; the API and receiver listen only on loopback
ports 8787/8788. Never add public ingress for those three internal ports.

## Patient and client cutover

The owner explicitly approved migrating the local application database to this
server. The backup is restored only into an empty database. Existing patient
records and LinX credential digests are preserved. The original local database
is unchanged and is now independent of the cloud database.

Cloud session tokens use a new random signing secret, so sign in again. The
five seeded demo accounts that still used the published `password` credential
received random cloud-only passwords before the API was made public. Their
recovery credentials are root-only files at `/etc/glucotwin/demo-credentials-*.json`.
The real patient's password was not changed. Do not run `db:seed` on this server.

For the Flutter client, run from `apps/mobile` with:

```sh
flutter run -d chrome --web-hostname 127.0.0.1 --web-port 5173 \
  --dart-define=API_BASE_URL=https://api.92-6-26-54.sslip.io
```

For a native target, replace `-d chrome` with the device ID and omit the web
flags. The compiled `API_BASE_URL` must be included in future builds too. The
current CORS origin allows the browser client at `http://127.0.0.1:5173`.

In the official LinX app's Nightscout settings, replace the old ngrok URL with
the LinX origin above. Keep the existing upload secret because its database
credential digest was migrated. Replacing the upload secret in GlucoTwin will
invalidate the old secret. Do not enable Nightscout polling for this direct
upload connection. Leave the official LinX app responsible for its own alerts.

## Verification

The owner's current security-list rule page is:

<https://cloud.oracle.com/networking/vcns/ocid1.vcn.oc1.eu-frankfurt-1.amaaaaaaeqx4m5qaaww6aniyld6iyuebrwyd3bewycmgcr5rs2nxvcgjmgzq/security-lists/ocid1.securitylist.oc1.eu-frankfurt-1.aaaaaaaaeutovizj3cejfr6sfrl3sg2tmpggz4fs55saotndbbns3yinzzoa/security-rules?region=eu-frankfurt-1>

The current deployment already has two stateful TCP ingress rules from
`0.0.0.0/0`, source ports All, with destination port 80 on one rule and 443 on the
other. Existing SSH and ICMP rules were preserved. For a new deployment, apply
the equivalent rules and verify Caddy certificate issuance. Public checks:

```sh
curl --fail https://api.92-6-26-54.sslip.io/api/health
curl --fail https://linx.92-6-26-54.sslip.io/api/v1/status.json
```

For the full synthetic-patient check through public HTTPS, run on the server:

```sh
sudo env PUBLIC_API_URL=https://api.92-6-26-54.sslip.io \
  PUBLIC_LINX_URL=https://linx.92-6-26-54.sslip.io \
  /usr/local/bin/node --env-file=/etc/glucotwin/api.env \
  /opt/glucotwin/deploy/verify-upload.mjs
```

An upload without an API-SECRET must return 401. Requests such as
`https://linx.92-6-26-54.sslip.io/api/auth/login` must return 404 because the upload
hostname only forwards LinX routes. Confirm the actual sensor's newest reading
and upload time in the patient account after changing the phone's URL.

## Backups and migration

The daily backup timer retains roughly 14 days of successful custom-format
PostgreSQL dumps. `pre-cloud-migration.dump` is the original migration backup and
is excluded from automatic retention. These backups are on the same VM; copy
them to an owner-controlled separate location for recovery after VM loss.

```sh
sudo systemctl start glucotwin-backup.service
sudo systemctl list-timers glucotwin-backup.timer
sudo journalctl -u glucotwin-backup.service --no-pager
```

For a future A1 migration, pause client writes and LinX uploads during final
cutover, create a fresh backup, restore to an empty PostgreSQL 17 database on the
new VM, apply pending migrations, and verify account/reading/connection counts.
Preserve the cloud token secret if existing sessions should survive. Keep
database passwords server-specific. Update DNS/hostnames and the mobile API URL,
verify a real upload, and only then retire the old VM. A stopped VM can still
retain billable storage; inspect Oracle billing before deleting any resources.

## Initial installation

`prepare-server.sh` installs a checksum-verified Node.js 24 runtime, creates the
service user, clones the complete repository, and installs API dependencies with
dependency lifecycle hooks disabled. Install Docker and Compose first. Copy the
deployment directory to `/opt/glucotwin/deploy` and generate secrets once with:

```sh
sudo node /opt/glucotwin/deploy/configure-server.mjs LINX_HOST API_HOST
```

The configuration script refuses to overwrite existing secret files. Restore
an approved existing database before running migrations; otherwise run migrations
against the fresh database. Review seeded example credentials before public
exposure. Install the `glucotwin-*.service` and timer files into
`/etc/systemd/system`, reload systemd, and enable the firewall, stack, API,
receiver, and backup timer. Check public HTTPS before changing the phone.
