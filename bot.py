# bot.py
import os
import re
import logging
from html import escape

from dotenv import load_dotenv
load_dotenv()

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from services.openai_images import generate_image_b64, edit_image_b64
from services.drive import upload_bytes, get_file_bytes_by_id

# ──────────────────────────────
# Logging
# ──────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("photo_agent")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

HEADER = (
    "🤖 AI Photo Agent\n\n"
    "I can:\n"
    "• Generate an image from a prompt (type: <b>combine image</b>)\n"
    "• Edit an existing Google Drive image by file ID (type: <b>edit image</b>)\n\n"
    "<b>Combine example</b>\n"
    "<pre>combine image:\nprompt = A lion blended into a red Ferrari, city at golden hour\nimageTitle = lion_ferrari.jpg</pre>\n\n"
    "<b>Edit example</b>\n"
    "<pre>edit image:\nimageID = &lt;Drive file id or full link&gt;\nimagePrompt = make colors warmer, cinematic contrast\nimageTitle = my_edit.jpg</pre>"
)

# ──────────────────────────────
# Helpers
# ──────────────────────────────
def parse_kv_block(text: str) -> dict:
    """
    Parse simple k=v lines from a message block.
    Keys are lowercased; leading/trailing whitespace is stripped.
    """
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip().lower()] = v.strip()
    return out

def extract_drive_id(value: str) -> str:
    """
    Accepts a full Google Drive link or a raw ID and returns fileId.
    Supports:
      https://drive.google.com/file/d/<ID>/view...
      https://drive.google.com/open?id=<ID>
      <ID> (already an ID)
    """
    value = (value or "").strip()
    # /file/d/<ID>/
    m = re.search(r"/d/([A-Za-z0-9_-]{10,})", value)
    if m:
        return m.group(1)
    # ?id=<ID>
    m = re.search(r"[?&]id=([A-Za-z0-9_-]{10,})", value)
    if m:
        return m.group(1)
    # raw ID fallback
    return value

def ensure_image_filename(name: str) -> str:
    name = (name or "").strip()
    if not re.search(r"\.(jpg|jpeg|png)$", name, re.I):
        name += ".jpg"
    return name

# ──────────────────────────────
# Command handlers
# ──────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_html(HEADER)

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_html(HEADER)

async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    /id <drive-link-or-id>  -> returns only the ID (useful for debugging)
    """
    args = " ".join(context.args)
    if not args:
        await update.message.reply_text("Usage: /id <Google Drive link or file ID>")
        return
    fid = extract_drive_id(args)
    await update.message.reply_text(f"fileId = {fid}")

# ──────────────────────────────
# Main text handler
# ──────────────────────────────
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    low = text.lower()

    # ── Combine image ───────────────────────────────────────────────────────────
    if low.startswith("combine image"):
        kv = parse_kv_block(text)
        prompt = kv.get("prompt", "")
        image_title = ensure_image_filename(kv.get("imagetitle", "combined_image.jpg"))

        if not prompt:
            await update.message.reply_text(
                "Please provide:\n"
                "prompt = <your description>\n"
                "imageTitle = <output name>.jpg"
            )
            return

        await update.message.reply_text("Generating… please wait ⏳")
        try:
            img_bytes = generate_image_b64(prompt)
        except Exception as e:
            log.exception("OpenAI generate failed")
            await update.message.reply_text(f"❌ OpenAI image generation failed.\nError: {e}")
            return

        try:
            file = upload_bytes(image_title, img_bytes, mime_type="image/jpeg")
            await update.message.reply_html(
                f"✅ Image created: <b>{escape(file.get('name',''))}</b>\n"
                f"{escape(file.get('webViewLink',''))}"
            )
        except Exception as e:
            log.exception("Drive upload failed")
            await update.message.reply_text(
                "❌ Upload to Drive failed. Ensure the service account has <Editor> on the destination folder.\n"
                f"Error: {e}"
            )
        return

    # ── Edit image ──────────────────────────────────────────────────────────────
    if low.startswith("edit image"):
        kv = parse_kv_block(text)
        image_id_raw = kv.get("imageid", "")
        image_id = extract_drive_id(image_id_raw)
        image_prompt = kv.get("imageprompt", "")
        image_title = ensure_image_filename(kv.get("imagetitle", "edited_image.jpg"))

        if not image_id or not image_prompt:
            await update.message.reply_text(
                "Please provide:\n"
                "imageID = <Drive file id or full link>\n"
                "imagePrompt = <what to change>\n"
                "imageTitle = <output name>.jpg"
            )
            return

        await update.message.reply_text("Editing… please wait ⏳")

        # Download from Drive
        try:
            base_bytes = get_file_bytes_by_id(image_id)
        except Exception as e:
            log.exception("Drive download failed")
            await update.message.reply_text(
                "❌ I couldn’t download that Drive file.\n"
                "- Make sure the service account has access to the file/folder (Viewer is enough for read).\n"
                "- Double-check the file ID.\n"
                f"- Error: {e}"
            )
            return

        # Call OpenAI edit
        try:
            img_bytes = edit_image_b64(image_prompt, base_bytes, mask_bytes=None)
        except Exception as e:
            log.exception("OpenAI edit failed")
            await update.message.reply_text(
                "❌ OpenAI image edit failed.\n"
                "Try simplifying the prompt and ensure the image is PNG/JPG.\n"
                f"Error: {e}"
            )
            return

        # Upload to Drive
        try:
            file = upload_bytes(image_title, img_bytes, mime_type="image/jpeg")
            await update.message.reply_html(
                f"✅ Image edited: <b>{escape(file.get('name',''))}</b>\n"
                f"{escape(file.get('webViewLink',''))}"
            )
        except Exception as e:
            log.exception("Drive upload failed (edited)")
            await update.message.reply_text(
                "❌ Upload to Drive failed. Ensure the destination folder is shared with the service account as <Editor>.\n"
                f"Error: {e}"
            )
        return

    # ── Fallback help ───────────────────────────────────────────────────────────
    await update.message.reply_html(HEADER)

# ──────────────────────────────
# Global error handler
# ──────────────────────────────
async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.exception("Unhandled error: %s", context.error)
    try:
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text("⚠️ An unexpected error occurred. Please try again.")
    except Exception:
        pass

# ──────────────────────────────
# Entry point
# ──────────────────────────────
def main():
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN missing in .env")

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("id", id_cmd))  # /id <drive-link-or-id>
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    app.add_error_handler(on_error)

    log.info("✅ Telegram bot is running. Press Ctrl+C to stop.")
    app.run_polling()

if __name__ == "__main__":
    main()
