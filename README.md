# Thread Pins for Codex

Thread Pins lets you save findings from a Codex conversation and revise them as you learn more. Each pin keeps its current conclusion, the original excerpt, and earlier revisions.

![Thread Pins cover illustration with three violet cards suspended from a pin](docs/images/thread-pins-overview.webp)

[Install](#install) · [Use Thread Pins](#use-thread-pins) · [How it works](#how-it-works) · [Development](#development)

## Install

Use the ChatGPT desktop app with local Codex, the Codex CLI, and Python 3.10 or later.

```sh
codex plugin marketplace add noknov/codex-thread-pins
```

Open **Plugins** in the desktop app, choose the **Thread Pins** marketplace, and install **Thread Pins**. If the marketplace was just added, restart the desktop app and open a local Codex conversation.

## Use Thread Pins

Ask Codex to pin a finding, revise an existing pin, or list the pins for this conversation. On desktop builds that support plugin thread tabs, open **Pins** beside the conversation. If the panel is already open when Codex saves a change, click **Refresh**.

### Read the original excerpt

Expand **Original excerpt** to read the saved quote. **Open source thread** opens the conversation. If the desktop host declines the link request, the panel displays the address.

![Light-mode Pins panel with two cards and the first card's original excerpt expanded](docs/images/source-excerpt.webp)

### Review changes to a pin

Expand **Revision history** to see earlier conclusions and the reason for each update. You can also ask Codex for the latest version of a pin in the conversation.

![Dark-mode Pins panel with a revised conclusion and two versions in its history](docs/images/revision-history.webp)

The panel images use sample findings and show the actual UI in a browser test host. Source links currently open at the conversation level. [Desktop deep links](https://learn.chatgpt.com/docs/app/commands#deep-links) · [Message navigation request](https://github.com/openai/codex/issues/30790)

## How it works

Codex uses its configured model to write the title, conclusion, and revision notes. It passes that text to the plugin's tools. The plugin stores and displays the text.

Codex starts the tool process on the local host and communicates with it over stdio. MCP is the protocol Codex uses to discover and call the tools and load the panel. The process uses the Python standard library, writes to local SQLite, and opens no listening port or model connection.

| Tool | Behavior |
| --- | --- |
| `create_pin` | Stores a new pin with its original excerpt in the current thread. |
| `update_pin` | Saves a revision and checks that the card has not changed since it was read. |
| `list_pins` | Lists the thread's pins or reads one pin's revision history. Also supplies the Pins panel. |

The tools also return text, so Codex clients without the panel can use them. The database defaults to `~/.codex/thread-pins/pins.sqlite3`. If the process receives `CODEX_HOME`, it uses the `thread-pins` directory there.

## Development

```sh
git clone https://github.com/noknov/codex-thread-pins.git
cd codex-thread-pins
python3 -m unittest discover -s tests -v
codex plugin marketplace add .
```

Set `THREAD_PINS_DB` in the tool process environment to use a separate SQLite database while testing.

[MIT license](LICENSE)
