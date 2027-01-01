<p align="center">
  <a href="https://dalink.to/olegche"><img src="docs/donate-en.svg" width="388" height="72" alt="❤ Support the project"></a>
</p>

# Local AI

[Русский](README.md) · **English**

[![Latest release](https://img.shields.io/github/v/release/OlegChe77/local-ai?label=version&color=6a55e6)](../../releases/latest)
[![Downloads](https://img.shields.io/github/downloads/OlegChe77/local-ai/total?label=downloads&color=2ea44f)](../../releases)
[![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078d6)](#install)
[![Ollama](https://img.shields.io/badge/engine-Ollama-black)](https://ollama.com)
[![Hugging Face](https://img.shields.io/badge/models-Hugging%20Face-ffcc4d)](#models-from-hugging-face)
[![Telegram](https://img.shields.io/badge/Telegram-Contacts-229ed9)](https://t.me/ZeroCool77)
[![MIT license](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

Your own AI chat on your own PC in one click. The app checks your graphics card, memory and free disk space, **picks a model that fits**, installs [Ollama](https://ollama.com) and downloads the model. After that it is a plain chat: no internet, no subscription, no account, and your conversations never leave the computer.

![Local AI: a chat with a local model, chat list and model stats on the left](docs/screenshots/en/02-chat.png)

**[⬇ Download the latest version (zip)](https://github.com/OlegChe77/local-ai/releases/latest/download/LocalAI.zip)** (`LocalAI.zip`, about 50 MB, a single `LocalAI.exe` inside)

Nothing to install, no Python needed. Works on Windows 10 and 11. The current version is **1.3.1**; the app shows its number next to the name.

## What's new in 1.3.1

- **Empty window at startup:** some users got a dark window with nothing in it instead of the app. The app did not notice when the engine behind its window, Microsoft WebView2, could not start. Now it detects this and opens in Edge, Chrome or your default browser, with the same chats and models. If the window is still empty, [here is what to do](#empty-window-at-startup).
- **Running in the browser:** the app no longer exits when the browser window stays minimized for a long time, and starting it again shows the page that is already open.

Highlights of 1.3:

- **Chat groups:** sort your chats by topic. You can name, rename and collapse a group, and move a chat with the mouse or from the right-click menu. When you delete a group, you choose whether its chats are erased or kept.
- **Copy and paste:** text in the chat can be selected and copied (Ctrl+C or right-click), and every reply has a "Copy" button. Before, text in the app window could not be selected at all.
- **Your own Ollama address:** if your Ollama already runs behind a proxy, on another port or on another computer, enter its address in the "Your computer" window.
- **Context length for each model:** "Auto", "From Modelfile" or your own number. The app warns you if the model with that context will not fit in video memory.

For earlier versions, see the [releases page](../../releases).

## Features

- **Picks a model for your hardware.** Detects the graphics card (NVIDIA, AMD), VRAM, RAM and free space. Recommends the strongest catalog model that fits entirely in VRAM; with no discrete GPU, a light model for the CPU. The picker lists only models that suit your PC.
- **A catalog of 34 models:** Qwen3, Gemma 3 and 3n, Llama 3.1 and 3.2, Mistral, Phi-4, DeepSeek-R1, Qwen2.5-Coder, Qwen2.5-VL, LLaVA, gpt-oss. Each shows its size, run mode (GPU, mixed, CPU) and capability badges: text, code, reasoning, images, tools. What a model cannot do is clear at a glance.
- **Models from Hugging Face.** A tab in the “Models” window: popular models, search by name, or a huggingface.co link. The app picks the variant (quantization) for your VRAM, RAM and disk and says plainly whether it will be “fast”, “slow” or “too heavy”. One button installs it, and the chat opens right away.
- **Sets everything up by itself.** Downloads the Ollama installer with resume, verifies its digital signature, installs silently (no administrator rights), downloads the model with a progress bar. You can choose the folders for Ollama and for models, and move models with one button.
- **Chat.** Streaming replies, Markdown and code blocks, several chats, a "Think" mode (shows the reasoning), attaching text files and images (for models that understand them), reply speed in tokens per second.
- **Chat groups.** Sort chats by topic: move them with the mouse or from a menu, collapse groups, start a new chat right inside a group.
- **Copying.** Select with the mouse, Ctrl+C and Ctrl+V, right-click menu, a "Copy" button under replies and on code blocks.
- **Questions about your documents.** Choose a folder with PDF, DOCX, TXT or MD files and the model answers from them, showing its sources under the reply: the file and the PDF page. Click one to open the file. Everything runs on your PC; the documents are not sent anywhere and not changed.
- **One-click helpers:** translate, fix a text, summarize, write a letter, explain code.
- **"About the model" panel:** capabilities, size, context length, where the model runs (GPU or CPU), Ollama version.
- **Updates:** checks for new versions of Ollama, your models and the app itself and updates them on request; chats and models stay in place.
- **Copes with a bad connection:** an interrupted download continues on its own, and if a VPN gets in the way, the app explains what to switch.
- **Long chats and files:** the context length is chosen to fit your memory, or you set it yourself for each model. If the text does not fit, the app warns you.
- **Your own Ollama:** the app can work with Ollama at an address you enter.
- **Clean uninstall:** "Remove everything…" deletes, at your choice, the models, Ollama and the app itself.
- Every model change (install, switch, delete) asks for your confirmation first.
- Interface in **Russian and English**, dark and light themes.

| ![Welcome: hardware and the recommended model](docs/screenshots/en/01-welcome.png) | ![Model picker](docs/screenshots/en/04-models.png) |
|:--|:--|
| Welcome: hardware and the recommended model | Catalog: only what suits your PC |

| ![About the model panel](docs/screenshots/en/03-about-model.png) | ![Your computer window](docs/screenshots/en/05-computer.png) |
|:--|:--|
| About the model | "Your computer": hardware, folders, uninstall |

| ![An answer from documents with sources and page numbers below it](docs/screenshots/en/06-documents.png) | ![Helpers: cards in a new chat](docs/screenshots/en/07-helpers.png) |
|:--|:--|
| An answer from documents and its sources | Helpers in a new chat |

![Chat groups in the side panel and the menu for moving a chat](docs/screenshots/en/08-groups.png)

## Chat groups

The folder button above the chat list creates a group. To move a chat into it, drag the chat with the mouse, or right-click it and pick the group. The group's own menu also opens with a right-click: new chat in this group, rename, delete. When deleting, you can keep the chats; they go back to the main list.

## Questions about documents

1. Click "My documents" and choose a folder. The first time, the app asks for permission to download a small search model (EmbeddingGemma, about 0.6 GB, multilingual).
2. Wait while the app reads the files. You can cancel and continue later; an update reads only new and changed files.
3. Ask in the chat with the "Documents" button turned on. Specific questions work best: amounts, dates, terms, names. It cannot summarize a whole folder at once: the model sees only the matching fragments.

Scans without text, password-protected and damaged files and old `.doc` files are skipped and listed with the reason. The limit is 5,000 files or roughly 20,000 pages. Check the answers against the sources: any model can be wrong.

## Install

1. Download **[LocalAI.zip](https://github.com/OlegChe77/local-ai/releases/latest/download/LocalAI.zip)** (always the latest version) and unpack it.
2. Run `LocalAI.exe`. The app shows your hardware and the recommended model.
3. Click "Install and open chat" and confirm. Ollama (about 1.6 GB) and the model download by themselves; then the chat opens.

If Windows shows the blue SmartScreen window ("Windows protected your PC"): the app is not code-signed. Click "More info" → "Run anyway". Antivirus tools sometimes flag executables built with PyInstaller; the source is open, so you can build it yourself (see below).

Disk space: the Ollama installer and Ollama itself take about 3 GB, plus the model (1 to 20 GB). Downloading needs the internet; chatting does not.

## What goes where

- The chat talks to Ollama on the same computer (`127.0.0.1`); nothing is sent out. The one exception is when you enter an Ollama address on another computer and confirm it yourself.
- The network is used only to download Ollama from ollama.com and models from registry.ollama.ai and huggingface.co, to search on the Hugging Face tab, and to check for and download updates (GitHub, the Ollama registry, Hugging Face).
- If a system proxy is turned on in Windows, model downloads go through it.
- Settings, chats and the document index (it contains the text of your files) live in `%APPDATA%\LocalAI`; you can delete the index in the "My documents" window; no accounts, no telemetry.
- On exit the app stops Ollama if it started it. An Ollama that was already running keeps running.

## Your own Ollama address and context length

By default there is nothing to set up: the app starts Ollama on your PC by itself. If you already have your own Ollama, open "Your computer" → "Ollama address" → "Change…", enter the address, for example `http://127.0.0.1:11435`, and click "Save".

- The app only uses Ollama at your own address: it does not start, stop, update or remove it.
- If the address leads to another computer, the app warns you that your messages, images, files and document fragments will be sent there, and switches only after you agree.
- "Back to standard" puts everything back as it was.

The context length is how much text the model sees at once. Set it in the "About the model" panel (click the model name above the chat), separately for each model. "Auto" is right almost every time; "From Modelfile" uses the value set in the model itself; your own value is a number or a short form such as `32k`. A longer context needs more video memory and can make replies slower.

## Models from Hugging Face

Open “Choose a model” → **Hugging Face**. Models your PC can handle come first; each one shows its author, downloads over the last month and license. Single-file GGUF models are supported: Ollama downloads and runs them (`hf.co/author/model:variant`).

![The Hugging Face tab: popular models rated for your PC](docs/screenshots/en/06-huggingface.png)

If a model cannot be installed, the app explains why: it is gated and needs a Hugging Face sign-in, split into parts, not supported by Ollama, or not made for chatting. For a link to such a model, or to one without GGUF files, the app looks for ready-made builds by other authors.

These models are published by third parties and are not reviewed by Local AI. Check the author and the license before installing.

## Empty window at startup

1. Update the app to 1.3.1 or later: if its window fails, it opens in the browser by itself. If the window does not respond, this takes up to a minute.
2. Still empty? Keep that window open and go to `http://127.0.0.1:28765` in your browser: it is the same app with your chats.
3. To get the normal window back, install WebView2 Runtime [from Microsoft](https://developer.microsoft.com/microsoft-edge/webview2/) (the Evergreen version) and start the app again.
4. If that does not help, send the file `%APPDATA%\LocalAI\log.txt` to [Telegram](https://t.me/ZeroCool77). It contains the versions of the app, Windows and WebView2 and the reason for the failure, but none of your conversations.

Do not delete the `%APPDATA%\LocalAI` folder: your chats are in it.

## The model does not download

The error “resolves to non-public 198.18…” means that your VPN replaces site addresses (TUN mode with fake-ip), and Ollama does not download from such addresses. Turn the VPN off while downloading or switch it to “System proxy” mode, then press “Retry”.

## Moving from older versions

- **From 1.2:** the app offers the update by itself, click "Update".
- **From 1.1:** the app offers the update by itself, click "Update". If it does not (on PCs with the certificate error 1.1 cannot see the update), replace `LocalAI.exe` by hand once.
- **From 1.0:** that version could not update itself, so replace `LocalAI.exe` by hand once.

Chats, models and settings are kept; after that the app updates itself.

## Build from source

Needs Python 3.10+. Stack: Python, [pywebview](https://pywebview.flowrl.com/), a built-in HTTP server and plain HTML/CSS/JS in `ui/` (no bundlers or frameworks).

```
pip install -r requirements.txt
python app/main.py                       # run from source
powershell -ExecutionPolicy Bypass -File build.ps1   # dist\LocalAI.exe and LocalAI.zip (PyInstaller, one file)
```

Debugging the UI in a browser without Ollama: `set LOCALAI_DEMO=1` and `python app/dev.py` (simulated install and chat; port from `LOCALAI_PORT`).

## Support the project

If the app is useful to you, you can support the author here: **https://dalink.to/olegche**. It is also the "Support the project" button inside the app.

Questions and bug reports: Telegram, **https://t.me/ZeroCool77** (the "Contacts" button).

## License

[MIT](LICENSE). Ollama and the models have their own licenses. PDF text is read by [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (BSD-3-Clause / Apache-2.0) with the PDFium library.
