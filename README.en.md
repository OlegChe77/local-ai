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

**[⬇ Download the latest version (zip)](https://github.com/OlegChe77/local-ai/releases/latest/download/LocalAI.zip)** (`LocalAI.zip`, about 41 MB, a single `LocalAI.exe` inside)

Nothing to install, no Python needed. Works on Windows 10 and 11. The current version is **1.1**; the app shows its number next to the name.

## What's new in 1.1

- **Models from Hugging Face:** search, a link or the popular list; the variant for your PC is picked automatically.
- **Self-update:** the app tells you about a new version and installs it at the click of a button.
- **Chats are stored in files**, with no limit on their number, and are saved while the reply is still being written.
- **Bad connections and VPNs:** an interrupted download continues on its own, network errors are explained in plain words.
- **Long chats:** the context length is chosen to fit your memory, and the app warns you if the text does not fit.
- **Fixed:** closing the window now ends the app completely instead of leaving it in the background. An Ollama it did not start is left alone.
- Version number on the main screen, a "Contacts" button.

## Features

- **Picks a model for your hardware.** Detects the graphics card (NVIDIA, AMD), VRAM, RAM and free space. Recommends the strongest catalog model that fits entirely in VRAM; with no discrete GPU, a light model for the CPU. The picker lists only models that suit your PC.
- **A catalog of 34 models:** Qwen3, Gemma 3 and 3n, Llama 3.1 and 3.2, Mistral, Phi-4, DeepSeek-R1, Qwen2.5-Coder, Qwen2.5-VL, LLaVA, gpt-oss. Each shows its size, run mode (GPU, mixed, CPU) and capability badges: text, code, reasoning, images, tools. What a model cannot do is clear at a glance.
- **Models from Hugging Face.** A tab in the “Models” window: popular models, search by name, or a huggingface.co link. The app picks the variant (quantization) for your VRAM, RAM and disk and says plainly whether it will be “fast”, “slow” or “too heavy”. One button installs it, and the chat opens right away.
- **Sets everything up by itself.** Downloads the Ollama installer with resume, verifies its digital signature, installs silently (no administrator rights), downloads the model with a progress bar. You can choose the folders for Ollama and for models, and move models with one button.
- **Chat.** Streaming replies, Markdown and code blocks, several chats, a "Think" mode (shows the reasoning), attaching text files and images (for models that understand them), reply speed in tokens per second.
- **"About the model" panel:** capabilities, size, context length, where the model runs (GPU or CPU), Ollama version.
- **Updates:** checks for new versions of Ollama, your models and the app itself and updates them on request; chats and models stay in place.
- **Copes with a bad connection:** an interrupted download continues on its own, and if a VPN gets in the way, the app explains what to switch.
- **Long chats and files:** the context length is chosen to fit your memory, and if the text still does not fit, the app warns you.
- **Clean uninstall:** "Remove everything…" deletes, at your choice, the models, Ollama and the app itself.
- Every model change (install, switch, delete) asks for your confirmation first.
- Interface in **Russian and English**, dark and light themes.

| ![Welcome: hardware and the recommended model](docs/screenshots/en/01-welcome.png) | ![Model picker](docs/screenshots/en/04-models.png) |
|:--|:--|
| Welcome: hardware and the recommended model | Catalog: only what suits your PC |

| ![About the model panel](docs/screenshots/en/03-about-model.png) | ![Your computer window](docs/screenshots/en/05-computer.png) |
|:--|:--|
| About the model | "Your computer": hardware, folders, uninstall |

## Install

1. Download **[LocalAI.zip](https://github.com/OlegChe77/local-ai/releases/latest/download/LocalAI.zip)** (always the latest version) and unpack it.
2. Run `LocalAI.exe`. The app shows your hardware and the recommended model.
3. Click "Install and open chat" and confirm. Ollama (about 1.6 GB) and the model download by themselves; then the chat opens.

If Windows shows the blue SmartScreen window ("Windows protected your PC"): the app is not code-signed. Click "More info" → "Run anyway". Antivirus tools sometimes flag executables built with PyInstaller; the source is open, so you can build it yourself (see below).

Disk space: the Ollama installer and Ollama itself take about 3 GB, plus the model (1 to 20 GB). Downloading needs the internet; chatting does not.

## What goes where

- The chat talks to Ollama on the same computer (`127.0.0.1`); nothing is sent out.
- The network is used only to download Ollama from ollama.com and models from registry.ollama.ai and huggingface.co, to search on the Hugging Face tab, and to check for and download updates (GitHub, the Ollama registry, Hugging Face).
- If a system proxy is turned on in Windows, model downloads go through it.
- Settings and chats live in `%APPDATA%\LocalAI`; no accounts, no telemetry.
- On exit the app stops Ollama if it started it. An Ollama that was already running keeps running.

## Models from Hugging Face

Open “Choose a model” → **Hugging Face**. Models your PC can handle come first; each one shows its author, downloads over the last month and license. Single-file GGUF models are supported: Ollama downloads and runs them (`hf.co/author/model:variant`).

![The Hugging Face tab: popular models rated for your PC](docs/screenshots/en/06-huggingface.png)

If a model cannot be installed, the app explains why: it is gated and needs a Hugging Face sign-in, split into parts, not supported by Ollama, or not made for chatting. For a link to such a model, or to one without GGUF files, the app looks for ready-made builds by other authors.

These models are published by third parties and are not reviewed by Local AI. Check the author and the license before installing.

## The model does not download

The error “resolves to non-public 198.18…” means that your VPN replaces site addresses (TUN mode with fake-ip), and Ollama does not download from such addresses. Turn the VPN off while downloading or switch it to “System proxy” mode, then press “Retry”.

## Moving from version 1.0

Version 1.0 could not update itself, so replace `LocalAI.exe` by hand once. Chats, models and settings are kept; after that the app updates itself.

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

[MIT](LICENSE). Ollama and the models have their own licenses.
