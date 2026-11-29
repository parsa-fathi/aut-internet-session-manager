# AUT Internet Session Manager

A lightweight Python utility that checks and refreshes an authenticated session on the Amirkabir University of Technology (AUT) internet portal: <https://internet.aut.ac.ir/>.

It is useful when you need the portal session to be active before a scheduled task, such as an overnight download. The tool manages the portal session only; it does not manage the download itself.

[فارسی](README_FA.md)

> **Unofficial project:** This project is not affiliated with, endorsed by, or supported by Amirkabir University of Technology. Use it only with an account that you are authorized to access, and follow the university's applicable network usage rules.

## Features

- Checks the portal status page to determine whether the current session is active.
- If the session is active, uses the session-specific logout link and verifies that the old session has ended.
- If the session is already logged out, skips the logout step.
- Retrieves the current login form and preserves its hidden fields and session cookies.
- Reads the account username and password from a local `credentials.json` file.
- Verifies authentication by checking the portal status page after login. An HTTP `200` response alone is not considered proof of success.
- Supports an immediate one-time run or a daily scheduled run.
- Retries failed scheduled refreshes at a configurable interval.
- Writes English logs to the console and to a rotating `aut_internet.log` file.

## How it works

The script uses Python's `requests.Session` to retain cookies during the portal flow. It sends HTTP requests directly; it does not open a browser or automate mouse and keyboard input.

1. The script checks the portal status page.
2. If an active session is detected, it requests the session-specific logout URL and checks the status page until logout is confirmed.
3. It retrieves the portal home page, parses the login form, and keeps the form's hidden fields.
4. It submits the configured username and password to the form's HTTPS action URL.
5. It checks the status page again and reports success only when the portal shows an active session.

If the script cannot confirm that the previous session has ended, it does not submit a new login request during that refresh attempt.

## Requirements

- Python 3.10 or newer.
- Network access to the AUT internet portal.
- A valid account that is authorized to use the portal.

The instructions and command examples in this README are for Windows PowerShell. Windows is the documented environment for this project; other operating systems have not been verified as part of this release.

## Installation

Clone this repository:

```powershell
git clone https://github.com/parsa-fathi/aut-internet-session-manager.git
cd aut-internet-session-manager
```

Create a virtual environment and install the required package:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The only direct Python dependency is `requests`.

## Configuration

### 1. Create the credentials file

Copy the example file:

```powershell
Copy-Item credentials.example.json credentials.json
```

Open `credentials.json` and enter the username and password used on the university portal login page:

```json
{
  "username": "YOUR_USERNAME",
  "password": "YOUR_PASSWORD"
}
```

Use the account identifier in the same format that you normally enter on the portal. Do not add a domain suffix unless the portal requires it for your account.

**Security:** `credentials.json` stores the password as plain text. Keep the file on your own computer, protect access to it, and never send it to anyone or commit it to Git. The repository's `.gitignore` excludes this file, but you should still check `git status` before committing or pushing changes. `.gitignore` does not remove a file that has already been committed.

### 2. Set the schedule

Open `aut_internet.py` and edit the settings near the top of the file:

| Setting | Default | Description |
|---|---:|---|
| `RUN_AT` | `"00:10"` | Daily refresh time, using the computer's local 24-hour `HH:MM` clock. |
| `RETRY_EVERY_MINUTES` | `5` | Delay before retrying a failed scheduled refresh. |
| `REQUEST_TIMEOUT_SECONDS` | `25` | Timeout for each HTTP request. |
| `LOGOUT_VERIFY_ATTEMPTS` | `6` | Status checks performed after each logout request. |
| `LOGOUT_VERIFY_INTERVAL_SECONDS` | `2` | Delay between logout verification checks. |

For example, if your download manager is scheduled to start at `00:30`, you could set `RUN_AT = "00:20"` to give the script time to refresh and verify the session. Choose a suitable gap for your network conditions.

The schedule uses the computer's local clock. The script does not change the system time or time zone.

## Usage

### Run once immediately

Use this for the first test after configuration:

```powershell
.\.venv\Scripts\python.exe aut_internet.py --now
```

The script performs one refresh attempt and exits. In this mode, it does not wait for the daily schedule or retry automatically after a failure.

### Run the daily scheduler

```powershell
.\.venv\Scripts\python.exe aut_internet.py
```

Keep the process running. The script waits until `RUN_AT`, refreshes the session, and schedules the next run for the following day after a successful refresh.

**Startup behavior:** if you start the scheduler after the configured time, it runs a refresh immediately. This behavior applies each time the process is started after that day's scheduled time; the script does not persist a previous run's success across process restarts.

If a scheduled refresh fails, the script logs the error and retries after `RETRY_EVERY_MINUTES` until the refresh succeeds or you stop the process. Press `Ctrl+C` to stop it.

## Logs

Logs are written to:

- The terminal window.
- `aut_internet.log` in the project directory.

The log file rotates at approximately 1 MB and keeps up to three backup files. The session-specific token in the normal logout-response URL summary is replaced with `<redacted>`. Review logs before sharing them, and remove personal or sensitive information.

Never share your password, `credentials.json`, session cookies, or unredacted session URLs.

## Running an overnight download

1. Set `RUN_AT` a few minutes before the download manager's planned start time.
2. Start the daily scheduler before leaving the computer unattended.
3. Connect the computer to power.
4. Configure Windows so it does not enter Sleep or Hibernate during the scheduled time and download.
5. Before the download starts, check the log for:

   ```text
   Login successful. The status page confirms an active session.
   ```

The Python process must remain running. Closing its terminal or shutting down the computer stops the scheduler. A sleeping computer cannot run the refresh at the scheduled time.

This utility only manages the portal session. It cannot prevent Wi-Fi disconnections or network outages, keep the computer awake, start or control a download manager, or guarantee that a download will finish.

## Troubleshooting

| Message or symptom | What to check |
|---|---|
| `Credentials file not found` | Copy `credentials.example.json` to `credentials.json` and fill in both fields. |
| `Username or password is not configured` | Check that the JSON is valid and that the example values have been replaced. |
| `Could not identify the portal response` | Check network access and whether the portal page or authentication flow has changed. |
| Logout is not confirmed | The script will not continue to login until logout is confirmed. Review the HTTP status and final page in the log. |
| Login is not confirmed | Check the account identifier, password, account status, and current portal login page. |
| Network or timeout errors | Check Wi-Fi and internet access. Scheduled mode retries after the configured interval. |
| No run at the expected time | Confirm that the Python process is still running and Windows has not entered Sleep or Hibernate. |

The university may change the portal's HTML, form fields, or authentication flow. Such changes may require updates to the script.

## Tests

The repository includes 12 offline unit tests for login-form parsing, logout-link parsing, URL validation, logout-token redaction, credentials validation, and schedule parsing. These tests do not connect to the university portal and do not verify real account authentication.

Run the tests from the project directory:

```powershell
py -m unittest discover -s tests -v
```

## Project structure

```text
aut-internet-session-manager/
├── aut_internet.py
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
