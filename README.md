# Thread Pins for Codex

**Pin the conclusions you’ll want to find again.** Thread Pins gives each Codex conversation its own set of cards for findings, decisions, and longer analyses. Codex can revise a card as the evidence changes, while the original excerpt and earlier revisions stay available.

![Thread Pins overview showing a Codex conversation alongside two pinned findings](docs/images/thread-pins-overview.webp)

[Install](#install) · [Try it](#try-it) · [Compatibility](#compatibility) · [Development](#development)

## Install

You’ll need the ChatGPT desktop app with local Codex, the Codex CLI, and **Python 3.10 or later**. The plugin server runs with the Python standard library.

```sh
codex plugin marketplace add noknov/codex-thread-pins
```

Open **Plugins** in the desktop app, choose the **Thread Pins** marketplace, and install **Thread Pins**. If the marketplace was just added, restart the desktop app and open a local Codex conversation.

## Try it

| When | Ask Codex |
| --- | --- |
| A finding should guide later work | “Pin the retry analysis, including the evidence and recommended fix.” |
| New evidence changes the conclusion | “Update the retry pin. Replay traces ruled out connection pool saturation.” |
| You want to return to the current findings | “List the pins in this conversation.” |

Open **Pins** from the conversation’s side panel on a desktop build that supports plugin thread tabs. Expand **Original excerpt** to read the text captured when the card was created, or **Revision history** to see earlier conclusions and why they changed. Use **Refresh** after Codex saves a change while the panel is open.

<table>
  <tr>
    <td width="50%"><img src="docs/images/source-excerpt.webp" alt="Light-mode pin with its original excerpt expanded"></td>
    <td width="50%"><img src="docs/images/revision-history.webp" alt="Dark-mode pin showing revisions 2 and 1 with their conclusions"></td>
  </tr>
  <tr>
    <td align="center">Original excerpt · light mode</td>
    <td align="center">Revision history · dark mode</td>
  </tr>
</table>

The images show the plugin panel rendered with example data.

## Compatibility

- **Local Codex.** The plugin bundles a local MCP server. The three tools return text as well as card data, so you can still ask Codex to list and revise pins on clients that lack the panel.
- **Source navigation.** **Open source thread** uses Codex’s documented thread link. If the host blocks the link from the panel, the address is displayed for manual opening. You can read the saved excerpt on the card. Precise message-level navigation depends on a future Codex API. [Desktop deep links](https://learn.chatgpt.com/docs/app/commands#deep-links) · [Message navigation request](https://github.com/openai/codex/issues/30790)
- **Local storage.** Pins live in SQLite under `~/.codex/thread-pins/` by default. The MCP server honors `CODEX_HOME` when it’s present in its process environment. The plugin has no hosted service and sends no network requests itself.

## Development

```sh
git clone https://github.com/noknov/codex-thread-pins.git
cd codex-thread-pins
python3 -m unittest discover -s tests -v
codex plugin marketplace add .
```

| MCP tool | What it does |
| --- | --- |
| `create_pin` | Saves a title, conclusion, and verbatim excerpt for the current thread. |
| `update_pin` | Revises an existing card, records the reason, and checks the expected revision before saving. |
| `list_pins` | Lists the thread’s cards or loads one card’s revision history. Also provides the Pins panel. |

Tests cover the stdio protocol, persistence, thread isolation, duplicate creation, pagination, and concurrent revisions. For standalone testing, set `THREAD_PINS_DB` to a temporary SQLite path in the MCP server’s environment.

[MIT license](LICENSE)
