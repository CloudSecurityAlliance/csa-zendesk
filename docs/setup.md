# Set up csa-zendesk in your AI app

The server runs on your own computer and signs in to Zendesk as you. Set it up once per AI app; the apps on one computer
share the sign-in.

| App | Works? | How far it was checked (2026-12-24, macOS 27.3, csa-zendesk 0.4.0) |
|---|---|---|
| Claude Code | Yes | Used throughout development. Command tried on 2.1.358 |
| Claude Desktop | Yes, as documented by Anthropic | Registered on a Mac with 19.56994.1; a tool call was not recorded |
| Codex CLI (`codex`) | Yes | Command tried on 0.179.0, and it called `auth_status` successfully |
| ChatGPT Desktop | **Not in chats** | [OpenAI says](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) ChatGPT connects to remote servers only. Use Codex |
| Antigravity CLI (`agy`) | Should work | Command tried on 1.6.2: it writes the right file. No tool call was made |
| Antigravity app | Should work | Uses the same file as `agy`, [according to Google](https://antigravity.google/docs/mcp/) |
| Gemini Desktop | **No** | [Google documents](https://support.google.com/gemini/answer/17209137) custom apps by server URL only. Use Antigravity |

Nothing here has been checked on Windows yet, apart from the automated tests, which run there.

## 1. Before you start

- **A Zendesk OAuth client.** An administrator creates it once: see [OAuth client](../README.md#oauth-client). You need its
  identifier and your Zendesk subdomain, the `<subdomain>` in `<subdomain>.zendesk.com`.
- **[uv](https://docs.astral.sh/uv/getting-started/installation/).** It also fetches Python 3.14 if you don't have it.

CSA staff: [DesktopSetup](https://github.com/CloudSecurityAlliance/DesktopSetup) does the installation for you.

## 2. Install

```bash
uv tool install --python 3.14 'csa-zendesk[server]'
```

The same line works in PowerShell. Then find the full path of the server, because desktop apps often can't find a bare name:

| | Command | Usual answer |
|---|---|---|
| macOS | `command -v csa-zendesk-mcp` | `/Users/<you>/.local/bin/csa-zendesk-mcp` |
| Windows PowerShell | `(Get-Command csa-zendesk-mcp).Source` | `C:\Users\<you>\.local\bin\csa-zendesk-mcp.exe` |

If nothing is found, run `uv tool update-shell` and open a new terminal.

## 3. Add it to your app

Replace `<path>`, `<subdomain>` and `<client-id>`. `CSA_ZD_ALLOWLIST_READ=*` lets it read every ticket **you** can read.
Without that
setting it can search and list tickets, but not open one. Writing needs more: see [Allow changes](#5-allow-changes-optional).

**Claude Code**

```bash
claude mcp add --scope user csa-zendesk -e CSA_ZENDESK_SUBDOMAIN=<subdomain> -e CSA_ZENDESK_MCP_SERVER_IDENTIFIER=<client-id> -e 'CSA_ZD_ALLOWLIST_READ=*' -- <path>
```

**Codex CLI**

```bash
codex mcp add csa-zendesk --env CSA_ZENDESK_SUBDOMAIN=<subdomain> --env CSA_ZENDESK_MCP_SERVER_IDENTIFIER=<client-id> --env 'CSA_ZD_ALLOWLIST_READ=*' -- <path>
```

**Antigravity CLI**

```bash
agy mcp add --env CSA_ZENDESK_SUBDOMAIN=<subdomain> --env CSA_ZENDESK_MCP_SERVER_IDENTIFIER=<client-id> --env 'CSA_ZD_ALLOWLIST_READ=*' csa-zendesk <path>
```

**Claude Desktop and the Antigravity app** use a settings file. Add the `csa-zendesk` entry beside any servers already there;
don't replace the file.

| App | File |
|---|---|
| Claude Desktop | **Settings → Developer → Edit Config** opens `claude_desktop_config.json` |
| Antigravity app | `~/.gemini/config/mcp_config.json`, or `%USERPROFILE%\.gemini\config\mcp_config.json` on Windows |

```json
{
  "mcpServers": {
    "csa-zendesk": {
      "command": "<path>",
      "env": {
        "CSA_ZENDESK_SUBDOMAIN": "<subdomain>",
        "CSA_ZENDESK_MCP_SERVER_IDENTIFIER": "<client-id>",
        "CSA_ZD_ALLOWLIST_READ": "*"
      }
    }
  }
}
```

In JSON, write each `\` in a Windows path twice. **Then quit the app completely and open it again.**

## 4. Sign in and check

Ask your AI app, one line at a time:

1. *"Use csa-zendesk to sign me in to Zendesk."* A browser opens. The link works for five minutes.
2. *"Call csa-zendesk auth_status."* It should say Zendesk accepts the sign-in.
3. *"Call csa-zendesk whoami."* Check that it is you.
4. *"Use csa-zendesk to read ticket &lt;a ticket number you know&gt;."*

The sign-in is kept in a file only your account can read; `auth_status` says where. It renews itself while you keep using
it. To sign out, ask for `logout`.

**No browser on that computer?** Run this in its terminal, and finish in a browser anywhere:

```bash
csa-zendesk auth login --paste --subdomain <subdomain> --mcp-server-identifier <client-id>
```

## 5. Allow changes (optional)

Two settings are needed, and both are explained in
[the README](../README.md#e2-needs-two-things-e1-did-not-and-neither-is-guessable):

- `CSA_ZENDESK_SCOPES="read tickets:write ticket_attachments:write"`, then sign in again.
- `CSA_ZD_ALLOWLIST_WRITE`, naming the tickets it may change. Uploading a file, or deleting an upload, needs only the first
  setting, because an upload isn't on any ticket yet.

## 6. Update

```bash
uv tool upgrade csa-zendesk
```

Then restart the AI app. Your settings and sign-in stay as they are.

## If something is wrong

| What you see | What to do |
|---|---|
| The server isn't listed | Use the full path from step 2, and restart the app completely |
| "Not authorized" or a 401 | Ask for `authenticate` |
| `PolicyError` naming a `CSA_ZD_ALLOWLIST_…` setting | That setting is empty or too narrow |
| 403 on a change | Ask for `auth_status`. If the scope lacks `tickets:write`, see step 5 and sign in again. If it has it, your Zendesk role or plan doesn't allow the change |
| It behaves like an old version | Ask for `describe_configuration` and read `running_from` (added after 0.4.0; if it is missing, the copy is 0.4.0 or older). If it isn't the copy you upgraded, correct `<path>` in the app's settings and keep the other settings |
| Anything else | Ask for `report_a_problem` |
