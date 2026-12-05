# Telegram group video downloader

Download every video from a Telegram group or channel you are a member of, one
at a time, into a folder on your computer.

It was written to rescue videos from a group whose owner account was lost
after "Restrict saving content" had been switched on by mistake. It logs in as
your own Telegram account, so it can only reach chats you can already open.

**Use it for content you have the right to keep**, such as your own group's
videos. Do not use it to copy other people's protected content.

## What you need

- Python 3.9 or newer ([python.org](https://www.python.org/downloads/); on
  Windows tick "Add python.exe to PATH" in the installer)
- A Telegram account that is a member of the group
- An `api_id` and `api_hash` for that account:
  1. Log in at <https://my.telegram.org> with your phone number.
  2. Open "API development tools".
  3. Fill in any app name and short name and create the application.

## How to use it

1. Download this repository (Code -> Download ZIP) and unzip it.
2. Start it:
   - **Windows:** double-click `run.cmd`
   - **macOS / Linux:** run `sh run.sh` in a terminal
3. Type in your `api_id`, `api_hash`, phone number and the login code Telegram
   sends you. Everything is typed into that window and stays on your computer.
4. Pick the group from the numbered list and choose where to save.

The first start installs what it needs into a `.venv` folder next to the
script, which takes about a minute.

## What it does

- Counts the videos and shows their total size before downloading anything.
- Downloads the smallest video first as a test and asks before continuing.
- Downloads one video at a time and waits whenever Telegram asks it to slow down.
- Can be stopped with Ctrl+C and started again: finished videos are skipped and
  a half-downloaded video continues where it stopped.
- Stops after three failures in a row instead of pushing on.
- Includes videos that were sent "as a file".
- Writes `index.csv` listing each file with its message date and caption.

Files are named `<message id>_<original name>`, so they sort in the order
they were posted.

## Keep your login safe

The script creates two files next to itself:

- `config.json` holds your `api_id` and `api_hash`.
- `tg.session` is your Telegram login. Anyone who has this file can use your
  account.

Never share or upload them. When you are finished, delete both files and end
the session in Telegram under Settings -> Devices.

## Good to know

- Telegram sometimes limits accounts that log in through third-party tools.
  This script is deliberately slow and sequential to keep that unlikely, but
  you use it at your own risk.
- Before downloading everything, compare the script's video count with the
  count Telegram shows in the group's shared media.
- Voice-style round video messages and GIFs are not downloaded.
- This project is not affiliated with Telegram.

## License

MIT. See [LICENSE](LICENSE).
