# Windows Cloudflare demo

[Home](../README.md) · [Documentation](README.md) · [Deployment](../DEPLOYMENT.md)

The demo runs on a Windows host and reaches users through Cloudflare Access → existing Worker → Quick Tunnel → BRON 4 on loopback port 9635. The app independently verifies the signed Access identity. The database stays local. Preserve the existing allowed audience; this launcher does not change Access policies.

## Host preparation

1. Build `ui/`, install Python dependencies, and restore the authorized database/original-file backup if needed.
2. Create `secrets/access.json` from `access.example.json`, with the existing Access team and application audience.
3. Create private `secrets/demo.env` with `BRON_DATABASE_URL`, `BRON_ENCRYPTION_KEY`, `BRON_ACCESS_CONFIG`, `BRON_SHARED_API_KEY` if used, `BRON_HOST=127.0.0.1`, `BRON_PORT=9635`, `BRON_ALLOWED_DOMAINS=scp.nl,pbl.nl,uu.nl`, and `BRON_ALLOWED_HOSTS` containing the public Worker hostname plus `127.0.0.1,localhost`. Do not include `BRON_DEV_USER` or `BRON_DEV_INHERIT_API_KEY`.
4. Copy `scripts/demo-host.example.json` to `secrets/demo-host.json` and fill in the host paths, existing Worker/account identifiers and DPAPI token-file location. The credential must be scoped to editing the intended Worker. Its encrypted file is tied to the Windows user that saved it.

The desktop icon `Start-BRON.vbs` starts a separate private local copy. It does not publish or update this demo.

## Allowed sign-in domains

The app accepts verified email addresses at the exact domains `scp.nl`, `pbl.nl`
and `uu.nl` by default. Subdomains and lookalike suffixes do not match. An explicit
legacy `BRON_ALLOWED_DOMAIN` still restricts the app to that single domain;
`BRON_ALLOWED_DOMAINS` overrides it. Administrators use the same list when adding
accounts or group members. Roles, collection grants and private ownership remain separate.

The upstream Cloudflare Access application must allow the same addresses before
the app can receive their verified identity. In its existing **Allow** policy,
set **Include → Emails ending in** to `@scp.nl`, `@pbl.nl` and `@uu.nl` as alternatives.
Keep the existing OTP/identity-provider requirements, application audience, scope
and session lifetime. Do not add a broad **Include → Login methods** rule.
This launcher does not edit that policy. Verify both accepted partner logins and
rejection of an unrelated domain after the policy update.

Cloudflare verifies the email via its identity provider (including OTP). Its
[standard application token](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/application-token/)
does not require a separate `email_verified` claim. BRON rejects an explicit false
or non-boolean verification claim and still validates the signature, issuer,
audience, expiry and subject. See Cloudflare's
[email-domain policy guidance](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/common-policies/).

## Start and verify

After host preparation, double-click **`Start-Demo.cmd`** in File Explorer under
the Windows account that owns the saved demo credential. The launcher uses
PowerShell 7, keeps errors visible and waits for you to close its console.
You can create a desktop shortcut to this file. Start it from your normal
Windows session; do not use a restricted automation shell for the live demo.

Alternatively, from this checkout in PowerShell 7:

```powershell
./scripts/Start-Demo.ps1
```

The launcher starts the existing local database when configured, starts the app with the explicit deployment file, checks the expected release version, checks that anonymous `/api/me` requests return 401, and creates or reuses a verified tunnel. It changes only the Worker's `BRON_ORIGIN` binding and reads the value back. Unexpected binding types stop the update. Public login must redirect to Cloudflare Access.

A newly created tunnel can temporarily fail through the host's DNS resolver. The health probe can use Cloudflare's HTTPS DNS answer while retaining the original hostname and normal HTTPS certificate verification. It does not change system DNS or disable TLS checks.

After startup, sign in with an authorized account, open a collection, ask a question and open a cited source. A public login redirect alone is not an end-to-end answer check. Logs and deployment readback are under `var/logs/`; none are committed.

## Keep the demo available

Keep the host powered, awake and online with BRON, PostgreSQL and cloudflared running. The tunnel is not a permanent hosted service and does not have an uptime guarantee. This release does not install Windows autostart or change sleep settings. After a reboot, run the same launcher; it refreshes the tunnel binding while preserving the public address.

## Recovery

The previous Worker origin is recorded locally before a routing update. Restore only a known healthy, authenticated origin. Stopping the current app/tunnel requires matching the recorded PIDs to their executable paths first; never kill an arbitrary reused PID. Do not start the historical root launcher expecting it to publish an old version: on the original workstation it now delegates to this demo launcher.

The application data and encryption key require a separate backup. Git and release ZIPs do not contain them. New chats are not automatically copied back into the older app's database.
