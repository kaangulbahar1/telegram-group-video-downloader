"""Download every video from one Telegram group you are a member of.

Run it with run.cmd on Windows or run.sh on macOS / Linux.
It is safe to stop with Ctrl+C and run again: finished videos are skipped
and a half-downloaded video continues where it stopped.

Files written next to this script:
  config.json   your api_id / api_hash and the chosen group and folder
  tg.session    your Telegram login. Treat it like a password.
"""

import asyncio
import csv
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from telethon import TelegramClient
from telethon.errors import FileReferenceExpiredError, FloodWaitError
from telethon.tl.types import InputMessagesFilterDocument, InputMessagesFilterVideo

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
SESSION_PATH = HERE / "tg"

CHUNK = 512 * 1024  # Telegram's largest request size; resume offsets are aligned to it
PAUSE_BETWEEN_FILES = 1.0  # seconds; keeps the request rate gentle
MAX_ATTEMPTS = 5
MAX_FAILURES_IN_A_ROW = 3  # then stop, so a blocked account is not hammered


# ---------- small helpers (no network) ----------

def load_config():
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return {}


def save_config(cfg):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def safe_name(text, limit=120):
    """Make text usable as a Windows file or folder name."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text or "").strip(" .")
    return text[:limit].rstrip(" .") or "untitled"


def file_name_for(msg_id, original_name, ext):
    """<message id>_<original name>.<ext>, so names are unique and sort by time."""
    ext = ext or ".mp4"
    stem = Path(original_name).stem if original_name else "video"
    return f"{msg_id:07d}_{safe_name(stem)}{ext}"


def resume_offset(part_size):
    """Largest chunk-aligned offset not past what is already on disk."""
    return part_size - (part_size % CHUNK)


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def ask(prompt, default=None):
    suffix = f" [{default}]" if default else ""
    answer = input(f"{prompt}{suffix}: ").strip()
    return answer or (default or "")


def yes(prompt):
    return ask(f"{prompt} (y/n)", "y").lower().startswith("y")


# ---------- Telegram ----------

async def pick_group(client, cfg):
    groups = [d async for d in client.iter_dialogs() if d.is_group or d.is_channel]
    if not groups:
        sys.exit("This account is not in any group or channel.")

    saved = next((d for d in groups if d.id == cfg.get("chat_id")), None)
    if saved and yes(f'Continue with "{saved.name}"?'):
        return saved

    print("\nYour groups and channels:")
    for i, d in enumerate(groups, 1):
        print(f"  {i:3d}. {d.name}")
    while True:
        choice = ask("\nNumber of the group")
        if choice.isdigit() and 1 <= int(choice) <= len(groups):
            return groups[int(choice) - 1]
        print("Type one of the numbers above.")


def is_video(msg):
    f = msg.file
    return bool(f and f.mime_type and f.mime_type.startswith("video/") and not msg.gif)


async def list_videos(client, chat):
    """All video messages, oldest first. Includes videos sent 'as a file'."""
    found = {}
    for label, flt in (("videos", InputMessagesFilterVideo), ("files", InputMessagesFilterDocument)):
        async for msg in client.iter_messages(chat, filter=flt):
            if is_video(msg):
                found[msg.id] = msg
            print(f"\r  scanning {label}... {len(found)} found", end="", flush=True)
    print()
    return [found[i] for i in sorted(found)]


async def fetch_message(client, chat, msg_id):
    """Fetch one message again (fresh download link), waiting out any slow-down."""
    while True:
        try:
            msg = await client.get_messages(chat, ids=msg_id)
        except FloodWaitError as e:
            print(f"    Telegram asked to wait {e.seconds}s. Waiting...")
            await asyncio.sleep(e.seconds + 5)
            continue
        if msg is None or not msg.file:
            raise RuntimeError("the message was deleted")
        return msg


async def download_one(client, chat, msg, dest):
    """Download one video to dest, resuming a .part file if there is one.

    Returns "skipped" or "done". Raises if it cannot finish.
    """
    size = msg.file.size
    if dest.exists() and dest.stat().st_size == size:
        return "skipped"

    part = dest.with_name(dest.name + ".part")
    started = time.monotonic()
    attempt = 0
    while True:
        offset = resume_offset(part.stat().st_size) if part.exists() else 0
        first_offset = offset
        try:
            with open(part, "r+b" if part.exists() else "wb") as fh:
                fh.truncate(offset)
                fh.seek(offset)
                if offset < size:
                    async for chunk in client.iter_download(
                        msg.media, offset=offset, request_size=CHUNK, file_size=size
                    ):
                        fh.write(chunk)
                        offset += len(chunk)
                        elapsed = max(time.monotonic() - started, 0.001)
                        speed = (offset - first_offset) / elapsed
                        print(
                            f"\r    {offset * 100 // max(size, 1):3d}%  "
                            f"{human(offset)} / {human(size)}  {human(speed)}/s   ",
                            end="", flush=True,
                        )
                        if offset >= size:
                            break
            break
        except FloodWaitError as e:
            print(f"\n    Telegram asked to wait {e.seconds}s. Waiting...")
            await asyncio.sleep(e.seconds + 5)
        except FileReferenceExpiredError:
            attempt += 1
            if attempt >= MAX_ATTEMPTS:
                raise
            msg = await fetch_message(client, chat, msg.id)
        except (ConnectionError, asyncio.TimeoutError, OSError) as e:
            attempt += 1
            if attempt >= MAX_ATTEMPTS:
                raise
            print(f"\n    Connection problem ({e}). Retrying in 10s...")
            await asyncio.sleep(10)

    print()
    got = part.stat().st_size
    if got != size:
        raise RuntimeError(f"got {got} bytes, expected {size}")
    os.replace(part, dest)
    stamp = msg.date.timestamp()
    os.utime(dest, (stamp, stamp))
    return "done"


def write_index(out_dir, videos, names):
    """index.csv: which file came from which message, with its caption."""
    with open(out_dir / "index.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["message_id", "date", "file", "size_bytes", "caption"])
        for msg in videos:
            w.writerow([msg.id, msg.date.isoformat(), names[msg.id], msg.file.size, msg.message or ""])


async def main():
    cfg = load_config()
    if not cfg.get("api_id") or not cfg.get("api_hash"):
        print("First run: enter the values from my.telegram.org -> API development tools.")
        api_id = ask("api_id")
        while not api_id.isdigit():
            api_id = ask("api_id is a number, like 12345678. Try again")
        cfg["api_id"] = int(api_id)
        cfg["api_hash"] = ask("api_hash")

    # flood_sleep_threshold: wait out any "slow down" up to an hour instead of failing.
    client = TelegramClient(str(SESSION_PATH), cfg["api_id"], cfg["api_hash"],
                            flood_sleep_threshold=3600)
    async with client:  # asks for phone, login code and 2FA password on first run
        save_config(cfg)  # only now: the login worked, so the API values are right
        me = await client.get_me()
        print(f"Logged in as {me.first_name} (id {me.id}).\n")

        dialog = await pick_group(client, cfg)
        chat = dialog.entity
        cfg["chat_id"] = dialog.id

        default_dir = cfg.get("out_dir") if cfg.get("out_chat_id") == dialog.id else None
        default_dir = default_dir or str(Path.home() / "Videos" / "Telegram" / safe_name(dialog.name))
        out_dir = Path(ask("Folder to save into", default_dir)).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        cfg["out_dir"], cfg["out_chat_id"] = str(out_dir), dialog.id
        save_config(cfg)

        print(f'\nLooking for videos in "{dialog.name}"...')
        videos = await list_videos(client, chat)
        if not videos:
            sys.exit("No videos found in this group.")

        names = {m.id: file_name_for(m.id, m.file.name, m.file.ext) for m in videos}
        todo = [m for m in videos
                if not ((out_dir / names[m.id]).exists()
                        and (out_dir / names[m.id]).stat().st_size == m.file.size)]
        total = sum(m.file.size for m in videos)
        remaining = sum(m.file.size for m in todo)
        free = shutil.disk_usage(out_dir).free
        print(f"\n  {len(videos)} videos, {human(total)} in total")
        print(f"  {len(videos) - len(todo)} already downloaded, {len(todo)} to go ({human(remaining)})")
        print(f"  Free space on that drive: {human(free)}")
        write_index(out_dir, videos, names)
        if not todo:
            print("\nEverything is already downloaded.")
            return
        if remaining > free:
            print("\n  Warning: not enough free space for all of them.")

        if len(todo) == len(videos):
            # Nothing downloaded yet: prove it works on the smallest video first.
            test = min(todo, key=lambda m: m.file.size)
            print(f"\nTest: downloading the smallest video first ({human(test.file.size)})...")
            try:
                await download_one(client, chat, test, out_dir / names[test.id])
            except Exception as e:
                sys.exit(f"\nThe test download FAILED: {type(e).__name__}: {e}\n"
                         "Nothing else was attempted.")
            print(f"  Saved: {out_dir / names[test.id]}")
            print("  Open it and check that it plays.")
            todo = [m for m in todo if m.id != test.id]
            if not todo:
                return
            if not yes(f"\nDownload the other {len(todo)} videos now?"):
                print("Stopped. Run again whenever you want to continue.")
                return

        failed = []
        in_a_row = 0
        for n, msg in enumerate(todo, 1):
            name = names[msg.id]
            print(f"[{n}/{len(todo)}] {name}")
            try:
                # Fetch the message again so its download link is fresh.
                fresh = await fetch_message(client, chat, msg.id)
                await download_one(client, chat, fresh, out_dir / name)
                in_a_row = 0
            except Exception as e:
                print(f"    FAILED: {type(e).__name__}: {e}")
                failed.append(name)
                in_a_row += 1
                if in_a_row >= MAX_FAILURES_IN_A_ROW:
                    print(f"\n{in_a_row} videos failed in a row, so stopping here instead of "
                          "pushing on.\nWait a while, then run again. Finished videos are kept.")
                    break
            await asyncio.sleep(PAUSE_BETWEEN_FILES)

        done = sum(1 for m in todo if (out_dir / names[m.id]).exists())
        print(f"\nFinished this run: {done} of {len(todo)} downloaded, {len(failed)} failed.")
        print(f"Folder: {out_dir}")
        if failed:
            print("Failed (run again to retry them):")
            for name in failed:
                print(f"  {name}")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\nStopped. Run again to continue where it left off.")
