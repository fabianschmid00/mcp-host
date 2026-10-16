# linkedin: LinkedIn (browser session)

| | |
|---|---|
| Upstream | [stickerdaniel/linkedin-mcp-server](https://github.com/stickerdaniel/linkedin-mcp-server) 4.27.0 |
| Image | `mcp-host/linkedin:local`: upstream's `stickerdaniel/linkedin-mcp-server:4.27.0`, pinned by digest, + Debian security updates + `CHROME_PATH` (`Dockerfile`) |
| Public hostname | `https://linkedin-mcp.fabiserver.de/mcp` (tunnel → `http://gateway:8080`) |
| Portal server ID | `linkedin` (tools appear as `linkedin_<tool>`) |
| Token variable | `LINKEDIN_UPSTREAM_TOKEN` in `$MCP_SECRETS_DIR/gateway.env` |
| Secrets | **your LinkedIn session (cookies + browser profile) on the `linkedin-data` volume**. `linkedin.env` holds only an optional proxy. |
| Egress | own `linkedin-egress` network (bridge `mcp-linkedin-eg`); upstream only navigates to linkedin.com hosts |
| Tools | 18 read tools; `send_message` and `connect_with_person` hidden |
| Resources | Chromium: 2 CPUs, 2 GB RAM, 512 MB `/dev/shm`, 1024 pids; image ~2 GB |

## Before you use it

There is no LinkedIn API here. The server drives a real Chromium with your
logged-in session and reads pages like a person would. **LinkedIn's User
Agreement prohibits automated access**, and LinkedIn does restrict accounts
it flags. Keep usage light (no bulk profile or search crawling), and accept
that the account could get a checkpoint or restriction.

The VM signs in from your home address. That matters: LinkedIn scores the IP
a session was created from, and moving a session to a new IP triggers a
checkpoint. If the VM ever moves elsewhere, set `PROXY_SERVER` in
`linkedin.env` **before** logging in (see `env.example`).

## One-time login

The login opens Chromium inside the container, and you drive it from your own
browser through a token-protected noVNC viewer. The viewer is published on the
VM's **loopback only**, only for this one-shot command, and you reach it over
SSH:

```bash
# On the VM
./mcp up                          # builds mcp-host/linkedin:local
./mcp dc stop linkedin            # the login and the server share the session volume
./mcp dc run --rm -p 127.0.0.1:6080:6080 linkedin --login --login-viewer
```

```bash
# On your laptop, in a second terminal
ssh -N -L 6080:127.0.0.1:6080 <you>@<vm>
```

Open the full `http://127.0.0.1:6080/vnc_lite.html#…` URL the command prints
(it carries the access token), sign in, complete 2FA / the app confirmation,
and let the command exit by itself so the session is stored completely. It
gives up after 30 minutes. Then:

```bash
./mcp dc start linkedin
./mcp verify linkedin
```

Sessions expire. When tool calls answer "No valid LinkedIn session is
available in Docker", repeat the login.

**Revoke:** LinkedIn → Settings → Sign in & security → *Where you're signed in*
→ end the session (this alone cuts access). Then `./mcp remove linkedin`
(deletes the volume) or `docker volume rm mcp-host_linkedin-data`.

## Tools and risk

Profiles, posts, company pages, job ads and especially **messages from
strangers** are attacker-controlled text that Claude reads. So the tools that
act as you are hidden in the portal:

- `send_message`: its `confirm_send` flag is set by the model, so it is not a
  real confirmation.
- `connect_with_person`: sends or accepts connection requests.

With them hidden, the worst a prompt injection can do is make Claude repeat
LinkedIn content (including your inbox) into other tools in the same
conversation. Keep outbound tools on Ask in chats that read LinkedIn.

To enable the two: move them from `never` to `allow` and `ask` in
`tools.json`, add them to the portal allowlist, and set them to **Ask** in
claude.ai.

## Local image (`Dockerfile`)

- **Debian security updates:** upstream's 4.27.0 image ships GnuTLS with two
  fixable CRITICAL CVEs (CVE-2026-33845, CVE-2026-42010) plus fixable HIGHs in
  pcre2 and OpenSSL. The build upgrades those packages; after it, trivy reports
  no fixable HIGH/CRITICAL. Drop the step when a newer upstream image scans clean.
- **`CHROME_PATH`** points at the bundled Chromium. Without it, the server
  runs Patchright's browser installer on every new session volume and image
  bump. The installer needs a lock file in `/opt/patchright`, and on the
  read-only rootfs it waits forever (verified: `--login` hung at "Installing
  Patchright Chromium browser…").

## Updates

Renovate bumps the `FROM` tag + digest in `Dockerfile`. Before merging:
compare the tool list with `tools.json` (new tools stay hidden), check the
changelog for anything that writes outside the session volume, and re-run
`./mcp scan` to see whether the apt step is still needed.
