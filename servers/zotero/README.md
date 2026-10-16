# zotero: Zotero library (web API)

| | |
|---|---|
| Upstream | [54yyyu/zotero-mcp](https://github.com/54yyyu/zotero-mcp) 0.15.0 |
| Image | `ghcr.io/54yyyu/zotero-mcp:0.15.0-core`, pinned by digest (upstream's published image, no semantic/PDF extras) |
| Public hostname | `https://zotero-mcp.fabiserver.de/mcp` (tunnel → `http://gateway:8080`) |
| Portal server ID | `zotero` (tools appear as `zotero_zotero_<tool>`) |
| Token variable | `ZOTERO_UPSTREAM_TOKEN` in `$MCP_SECRETS_DIR/gateway.env` |
| Secrets | `$MCP_SECRETS_DIR/zotero.env`: `ZOTERO_API_KEY`, `ZOTERO_LIBRARY_ID` |
| Egress | own `zotero-egress` network (bridge `mcp-zotero-egr`): api.zotero.org, plus DOI/arXiv/Unpaywall/OpenAlex lookups |
| Tools | 41 in `tools.json` → `allow`; 8 of them on **Ask** |

## Mode: web API only

Upstream's quick start assumes the Zotero desktop app on the same machine
(`ZOTERO_LOCAL=true`). The VM has no Zotero app, so this server talks to the
Zotero **web API** with an API key, which is upstream's "remote setup" mode.
Compose forces `ZOTERO_LOCAL=false`; nothing in `zotero.env` can change that,
the tool groups, or the Host check.

Consequences: changes made in the desktop app show up once Zotero has synced;
PDFs are read from Zotero Storage (WebDAV storage is not configured). Semantic
search (needs embeddings + ChromaDB) and PDF page images/layout (PyMuPDF) are
not in the core image.

## Setup

1. zotero.org → Settings → Security → **Create new private key**
   (<https://www.zotero.org/settings/security#applications>):
   - Name: `mcp-host`
   - Personal library: **Allow library access**, **Allow notes access**, and
     **Allow write access** (leave write off for a read-only connector: every
     write tool then fails cleanly)
   - Default group permissions: **None** (add groups only if you want them)
2. Note "Your user ID for use in API calls" on the same page.
3. On the VM:

   ```bash
   git pull && ./mcp init            # creates /etc/mcp-host/zotero.env + token
   $EDITOR /etc/mcp-host/zotero.env  # ZOTERO_API_KEY, ZOTERO_LIBRARY_ID
   ./mcp up && ./mcp verify zotero
   ./mcp token zotero                # Custom headers JSON for the portal
   ```

4. Cloudflare (as for every server, `docs/RUNBOOK-cloudflare.md` → "Adding
   another server"): tunnel hostname `zotero-mcp.fabiserver.de` →
   `http://gateway:8080`; MCP server `zotero` with URL
   `https://zotero-mcp.fabiserver.de/mcp` and the Custom headers; add it to the
   portal with the allowlist from `tools.json`; `./mcp verify zotero --public`.
5. Portal → Sync capabilities; claude.ai → connector → set the `ask` tools to **Ask**.

**Revoke:** delete the key on zotero.org (cuts all access immediately), then
`./mcp remove zotero` if you want the server gone.

## Tools and risk

Hidden (`never`): `zotero_authorize_local_writes` and
`zotero_get_attachment_path` only work with a local Zotero app.

On **Ask** (`tools.json` → `ask`):

- **Deletes:** `delete_item` and `merge_duplicates` move items to the Zotero
  trash (recoverable); `delete_collection` and `delete_annotation` are
  permanent; `manage_note` can delete notes; `batch_update` edits tags/Extra
  on up to 50 items per call.
- **Local file paths:** `add_item(source=<path>)` and
  `attach_file(file_path=…)` upload any file the server process can read.
  The container holds no user files, but it can read `/proc/self/environ`,
  which contains `ZOTERO_API_KEY`. A prompt-injected call could therefore
  upload the key as an attachment, but only into a library the key can write
  to (your own). Keep these on Ask, and do not give the key write access to a
  group library that other people can read.
- **Server-side downloads:** `attach_file(url=…)`, `add_item` with a URL, and
  the lookup tools fetch URLs from the container. The VM cannot reach the LAN
  (Proxmox firewall), and `zotero-egress` reaches no other container.

Paper content is the main prompt-injection source (abstracts, full text,
notes). The worst outcome without your approval is wrong tags, notes,
annotations or collection changes in your own library.

## Updates

Renovate bumps the tag + digest. Before merging, compare the tool list with
`tools.json` (upstream renames and merges tools between minor versions; new
tools stay hidden until added), and check the changelog for new env vars.
