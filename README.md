# AUT Internet Session Manager

A lightweight Python utility that checks and refreshes an authenticated session on the Amirkabir University of Technology (AUT) internet portal: <https://internet.aut.ac.ir/>.

It is useful when you need the portal session to be active before a scheduled task, such as an overnight download. The tool manages the portal session only; it does not manage the download itself.

[فارسی](README_FA.md)

> **Unofficial project:** This project is not affiliated with, endorsed by, or supported by Amirkabir University of Technology. Use it only with an account that you are authorized to access, and follow the university's applicable network usage rules.

## Features

- Desktop interface for account details, scheduling, advanced options, and live logs.
- Saves non-secret preferences locally, so you do not need to edit Python source code.
- Can store the password in the operating system credential vault through Python Keyring.
- Supports a one-time refresh or a daily scheduled refresh.
- Retries failed scheduled refreshes at a configurable interval.
- Checks the portal status page before and after login. An HTTP 200 response alone is not considered proof of success.
- Uses the session-specific logout link and confirms that the previous session has ended before submitting a new login request.
- Keeps the command-line interface for existing workflows and scripts.

## Screenshots

A preview of the desktop application will appear here.

To add the screenshot, save your image as `docs/screenshots/desktop-app.png` and uncomment the image line below:

<!-- ![AUT Internet Session Manager desktop application](docs/screenshots/desktop-app.png) -->

## Desktop app (Windows)

### First launch

1. Install Python 3.10 or newer. Make sure the Python launcher command `py` is available.
2. Download or clone this repository.
3. Double-click `run_gui.bat`.

The launcher creates a local `.venv` environment and installs the required packages on the first run. It then opens the desktop app. You can also start it from PowerShell:

```powershell
.\\.venv\\Scripts\\python.exe aut_internet_gui.py
```

### Configure the app

Enter your portal username and password in the **Account** section. Set the daily time and retry options in **Schedule & behavior**, then choose **Save settings**, **Run once now**, or **Start daily schedule**.

- **Remember password securely:** saves the password in the Windows credential store through the Keyring library. The password is not written to `settings.json`.
- **Remember password disabled:** the password is kept in the app process memory only. It is not saved for the next launch.
- **Saved preferences:** username and scheduling options are kept in the local `settings.json` file. This file is ignored by Git.
- **Activity log:** shows the current operation and is also written to `aut_internet.log`.

The daily scheduler runs inside the app. Keep the app open, and prevent Windows from entering Sleep or Hibernate at the scheduled time. The Stop button ends the scheduler after any in-progress network request finishes.

### Existing credentials file

If you already have a local `credentials.json`, the desktop app can read it and fill in the account fields for migration. After you save the password to the operating system credential store and confirm that it works, delete the old `credentials.json` file yourself. The old file stores the password as plain text.

## How it works

The script uses Python's `requests.Session` to retain cookies during the portal flow. It sends HTTP requests directly; it does not open a browser or automate mouse and keyboard input.

1. The script checks the portal status page.
2. If a session is active, it requests that session's logout URL and checks the status page until logout is confirmed.
3. It retrieves the portal home page, parses the login form, and keeps its hidden fields.
4. It submits the configured username and password to the form's HTTPS action URL.
5. It checks the status page again and reports success only when the portal shows an active session.

If the script cannot confirm that the previous session has ended, it does not submit a new login request during that refresh attempt.

## Settings and local files

The desktop app stores non-secret preferences in `settings.json`. The password is stored separately in the operating system credential vault when password remembering is enabled. Both `settings.json` and `credentials.json` are excluded by `.gitignore`.

The old command-line credential file is still supported. To use the CLI without the desktop app, create `credentials.json`:

```json
{
  "username": "YOUR_USERNAME",
  "password": "YOUR_PASSWORD"
}
```

This legacy file stores the password as plain text. Protect it, never share it, and do not commit it to Git. Check `git status` before pushing changes. `.gitignore` does not remove a file that has already been committed.

The schedule uses the computer's local clock and 24-hour `HH:MM` format. Default values are:

| Setting | Default | Description |
|---|---:|---|
| Daily run time | `00:10` | Time for the daily refresh. |
| Retry interval | `5` minutes | Delay before retrying a failed scheduled refresh. |
| Request timeout | `25` seconds | Timeout for each HTTP request. |
| Logout checks | `6` | Status checks after a logout request. |
| Check interval | `2` seconds | Delay between logout verification checks. |

## Command-line usage

Install the dependencies in a virtual environment:

```powershell
py -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt
```

Run a one-time refresh:

```powershell
.\\.venv\\Scripts\\python.exe aut_internet.py --now
```

Run the daily scheduler in a terminal:

```powershell
.\\.venv\\Scripts\\python.exe aut_internet.py
```

The scheduler stays active in the terminal. If it starts after the configured time, it runs a refresh immediately. If a scheduled refresh fails, it retries at the configured interval until it succeeds or you stop the process with `Ctrl+C`.

## Logs

Logs are written to the app's activity panel (desktop app), the terminal (CLI), and `aut_internet.log`. The log file rotates at approximately 1 MB and keeps up to three backup files. The session-specific token in the normal logout-response URL summary is replaced with `<redacted>`.

Review logs before sharing them. Never share your password, `credentials.json`, session cookies, or unredacted session URLs.

## Requirements

- Python 3.10 or newer.
- Windows for the documented desktop workflow.
- Network access to the AUT internet portal.
- A valid account that is authorized to use the portal.

The project uses `requests` for portal communication and `keyring` for operating-system credential storage. The desktop interface uses Python's built-in Tkinter library.

## Troubleshooting

| Message or symptom | What to check |
|---|---|
| The desktop app does not open | Confirm Python and Tkinter are installed. Run `run_gui.bat` from a terminal to see startup errors. |
| Password could not be saved | Check that Windows Credential Manager is available, then enter the password again. |
| Saved password is not found | Open the app, enter the password again, and save it with **Remember password securely** enabled. |
| `Could not identify the portal response` | Check network access and whether the portal page or authentication flow has changed. |
| Logout is not confirmed | The program will not continue to login until logout is confirmed. Review the log details. |
| Login is not confirmed | Check the account identifier, password, account status, and current portal login page. |
| No run at the expected time | Keep the app or CLI scheduler running and prevent Windows from entering Sleep or Hibernate. |

The university may change the portal's HTML, form fields, or authentication flow. Such changes may require updates to the script.

## Tests

The repository includes offline unit tests for login-form parsing, logout-link parsing, URL safety, token redaction, credentials validation, schedule parsing, saved settings, and GUI credential injection. The tests do not connect to the university portal or verify real account authentication.

Run the tests from the project directory:

```powershell
.\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v
```

## Project structure

```text
aut-internet-session-manager/
├── aut_internet.py
├── aut_internet_gui.py
├── run_gui.bat
├── credentials.example.json
├── requirements.txt
├── README.md
├── README_FA.md
├── CHANGELOG.md
├── .gitignore
└── tests/
    └── test_aut_internet.py
```

## Disclaimer

This software is provided as-is, without a guarantee that it will remain compatible with future versions of the university portal. Confirm that automated use is permitted under the university's current network policies. You are responsible for protecting your credentials and using the tool appropriately.

## License

No license file is currently included. Unless a license is added, the repository is publicly viewable on GitHub but reuse, modification, and redistribution are not expressly granted.
