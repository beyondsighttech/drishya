# Release notes

## 0.3.0

- Upgrade the local vision model from SmolVLM2 500M to **VisionPsy2 850M (Q8_0)** (`qvac/VisionPsy2-850M-GGUF`, built on Qwen3.5-0.8B) for substantially stronger OCR, document understanding, and visual perception.
- Configure `llama-server` with `--jinja`, non-thinking mode (`--chat-template-kwargs '{"enable_thinking":false}'`), and native dynamic image token limits (`--image-min-tokens 64 --image-max-tokens 3072`).
- Place image content before text in vision requests as expected by VisionPsy2, defensively strip any `<think>` tags from responses, and raise the installed runtime disk budget to 1.2 GB for the lossless Q8_0 weights (~951 MB one-time download).
- Continue model downloads in the background when Settings is closed instead of cancelling on close/Escape; restore live progress and button state when Settings is reopened, keep Settings accessible from `NVDA+Shift+I` during download, and announce completion or failure even when Settings is closed.
- Simplify user-facing prompts, status labels, and speech announcements to avoid technical model jargon, and improve download stability with a 30-second socket timeout and finer progress updates.
- Prompt existing users on upgrade to download and verify the new offline model (atomically replacing the previous runtime).

## 0.2.1

- Open Drishya settings from NVDA’s Tools menu.
- Correct the labels and access keys NVDA reports for description detail, maximum image size, and CPU threads.
- Add assignable gestures to describe the entire screen, current window, current focus, and navigator object directly.

## 0.2.0

- Run capture/menu work outside NVDA's script pump, keeping speech and input responsive.
- Keep menu/Settings available when capture fails; focus controls after showing dialogs.
- Offer Download or Later after installation/restart when the model is missing.
- Distribute a small add-on; download only SmolVLM2 and its CPU runtime separately.
- Use available Windows Graphics Capture without disabling Screen Curtain;
  otherwise explain the capture limitation instead of describing black pixels.
- Preserve checksum verification, cancellation and local process safeguards.
