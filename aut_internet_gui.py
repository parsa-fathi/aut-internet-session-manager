#!/usr/bin/env python3
"""Desktop interface for AUT Internet Session Manager.

Run with: python aut_internet_gui.py
"""

from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from pathlib import Path
from typing import Optional

import aut_internet as engine


class TkLogHandler(logging.Handler):
    """Forward log messages to the Tk event loop safely."""

    def __init__(self, app: "InternetManagerApp") -> None:
        super().__init__()
        self.app = app
        self.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)s  %(message)s", "%H:%M:%S")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = self.format(record)
            self.app.log_queue.put(message)
            self.app.root.after(0, self.app.flush_log_queue)
        except (RuntimeError, tk.TclError):
            # The window may already be closing.
            pass


class InternetManagerApp:
    """A compact desktop dashboard for portal session refreshes."""

    BG = "#0B1220"
    PANEL = "#111C2E"
    PANEL_ALT = "#16243A"
    TEXT = "#E8EEF8"
    MUTED = "#93A4BC"
    ACCENT = "#6D8CFF"
    ACCENT_HOVER = "#829CFF"
    GREEN = "#34D399"
    RED = "#FB7185"
    BORDER = "#24344D"

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("AUT Internet Session Manager")
        self.root.geometry("1000x790")
        self.root.minsize(880, 700)
        self.root.configure(bg=self.BG)

        self.log_queue: queue.Queue[str] = queue.Queue()
        self.worker: Optional[threading.Thread] = None
        self.stop_event: Optional[threading.Event] = None
        self.busy = False
        self.closing = False

        try:
            self.settings = engine.load_settings()
        except engine.PortalError as exc:
            self.settings = dict(engine.DEFAULT_SETTINGS)
            messagebox.showwarning(
                "Settings could not be loaded",
                f"{exc}\n\nDefault values will be used until you save new settings.",
                parent=self.root,
            )

        try:
            engine.apply_settings(self.settings)
        except engine.PortalError:
            pass

        self.username_var = tk.StringVar(value=self.settings.get("username", ""))
        self.password_var = tk.StringVar()
        self.show_password_var = tk.BooleanVar(value=False)
        self.remember_password_var = tk.BooleanVar(
            value=self.settings.get("remember_password", True)
        )
        self.run_at_var = tk.StringVar(value=self.settings.get("run_at", "00:10"))
        self.retry_var = tk.StringVar(value=str(self.settings.get("retry_every_minutes", 5)))
        self.timeout_var = tk.StringVar(value=str(self.settings.get("request_timeout_seconds", 25)))
        self.logout_attempts_var = tk.StringVar(value=str(self.settings.get("logout_verify_attempts", 6)))
        self.logout_interval_var = tk.StringVar(value=str(self.settings.get("logout_verify_interval_seconds", 2)))
        self.status_var = tk.StringVar(value="Ready")
        self.status_detail_var = tk.StringVar(
            value="Configure your account, then run a one-time refresh or start the daily schedule."
        )

        self._load_saved_password()
        self._configure_styles()
        self._build_layout()

        self.logger = engine.setup_logging()
        self.logger.addHandler(TkLogHandler(self))
        self.logger.info("Desktop interface ready.")
        self.logger.info("Preferences are stored locally; the password is kept in the OS credential store.")

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _load_saved_password(self) -> None:
        if not self.remember_password_var.get():
            return
        username = self.username_var.get().strip()
        if username:
            try:
                saved = engine.get_saved_password(username)
                if saved:
                    self.password_var.set(saved)
                    self.remember_password_var.set(True)
                    return
            except engine.PortalError:
                pass

        # Import old local credentials into the form without changing the file.
        if engine.CREDENTIALS_FILE.exists():
            try:
                old_username, old_password = engine.load_credentials_from_file()
                if not username:
                    self.username_var.set(old_username)
                self.password_var.set(old_password)
                self.remember_password_var.set(True)
            except engine.PortalError:
                pass

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "TEntry",
            fieldbackground="#0D1728",
            foreground=self.TEXT,
            insertcolor=self.TEXT,
            bordercolor=self.BORDER,
            lightcolor=self.BORDER,
            darkcolor=self.BORDER,
            padding=(10, 9),
        )
        style.map(
            "TEntry",
            bordercolor=[("focus", self.ACCENT)],
            lightcolor=[("focus", self.ACCENT)],
        )
        style.configure(
            "TSpinbox",
            fieldbackground="#0D1728",
            foreground=self.TEXT,
            arrowcolor=self.TEXT,
            bordercolor=self.BORDER,
            padding=(8, 7),
        )
        style.configure(
            "TCheckbutton",
            background=self.PANEL,
            foreground=self.MUTED,
            focuscolor=self.PANEL,
            padding=(0, 5),
        )
        style.map(
            "TCheckbutton",
            background=[("active", self.PANEL)],
            foreground=[("active", self.TEXT)],
        )
        style.configure(
            "Accent.TButton",
            background=self.ACCENT,
            foreground="#FFFFFF",
            borderwidth=0,
            focusthickness=0,
            padding=(17, 11),
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("active", self.ACCENT_HOVER), ("disabled", "#34425D")],
            foreground=[("disabled", "#91A0B7")],
        )
        style.configure(
            "Secondary.TButton",
            background="#243650",
            foreground=self.TEXT,
            borderwidth=0,
            focusthickness=0,
            padding=(14, 10),
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", "#314866"), ("disabled", "#1B293C")],
            foreground=[("disabled", "#71819A")],
        )
        style.configure(
            "Stop.TButton",
            background="#552738",
            foreground="#FFDDE4",
            borderwidth=0,
            focusthickness=0,
            padding=(14, 10),
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Stop.TButton",
            background=[("active", "#713249"), ("disabled", "#2B2937")],
            foreground=[("disabled", "#8D8496")],
        )

    def _label(
        self,
        parent: tk.Widget,
        text: str,
        *,
        color: Optional[str] = None,
        size: int = 10,
        weight: str = "normal",
        **kwargs,
    ) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            bg=kwargs.pop("bg", self.PANEL),
            fg=color or self.TEXT,
            font=("Segoe UI", size, weight),
            **kwargs,
        )

    def _card(self, parent: tk.Widget, title: str, subtitle: str) -> tk.Frame:
        card = tk.Frame(
            parent,
            bg=self.PANEL,
            highlightbackground=self.BORDER,
            highlightthickness=1,
            bd=0,
        )
        header = tk.Frame(card, bg=self.PANEL)
        header.pack(fill="x", padx=20, pady=(17, 2))
        self._label(header, title, size=13, weight="bold").pack(anchor="w")
        self._label(header, subtitle, color=self.MUTED, size=9).pack(
            anchor="w", pady=(4, 0)
        )
        return card

    def _field(
        self,
        parent: tk.Widget,
        label: str,
        variable: tk.StringVar,
        *,
        show: Optional[str] = None,
        width: Optional[int] = None,
    ) -> ttk.Entry:
        self._label(parent, label, color=self.MUTED, size=9, weight="bold").pack(
            anchor="w", pady=(10, 5)
        )
        entry = ttk.Entry(parent, textvariable=variable, show=show, width=width)
        entry.pack(fill="x")
        return entry

    def _build_layout(self) -> None:
        outer = tk.Frame(self.root, bg=self.BG)
        outer.pack(fill="both", expand=True, padx=26, pady=22)

        header = tk.Frame(outer, bg=self.BG)
        header.pack(fill="x", pady=(0, 19))
        title_side = tk.Frame(header, bg=self.BG)
        title_side.pack(side="left", fill="x", expand=True)
        self._label(
            title_side,
            "AUT  /  INTERNET SESSION",
            color=self.ACCENT,
            size=9,
            weight="bold",
        ).pack(anchor="w")
        self._label(
            title_side,
            "Session Manager",
            color=self.TEXT,
            size=25,
            weight="bold",
        ).pack(anchor="w", pady=(3, 0))
        self._label(
            title_side,
            "A simple control panel for your university internet session.",
            color=self.MUTED,
            size=10,
        ).pack(anchor="w", pady=(3, 0))

        self.status_pill = tk.Label(
            header,
            text="●  READY",
            bg="#15352F",
            fg=self.GREEN,
            font=("Segoe UI", 9, "bold"),
            padx=13,
            pady=8,
        )
        self.status_pill.pack(side="right", anchor="ne", pady=(9, 0))

        cards = tk.Frame(outer, bg=self.BG)
        cards.pack(fill="x")
        cards.columnconfigure(0, weight=1, uniform="cards")
        cards.columnconfigure(1, weight=1, uniform="cards")

        account = self._card(
            cards,
            "Account",
            "Your portal login details",
        )
        account.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        account_body = tk.Frame(account, bg=self.PANEL)
        account_body.pack(fill="both", expand=True, padx=20, pady=(3, 18))

        self._field(account_body, "USERNAME", self.username_var)
        self._field(account_body, "PASSWORD", self.password_var, show="•")

        options = tk.Frame(account_body, bg=self.PANEL)
        options.pack(fill="x", pady=(7, 0))
        ttk.Checkbutton(
            options,
            text="Remember password securely",
            variable=self.remember_password_var,
        ).pack(side="left")
        ttk.Checkbutton(
            options,
            text="Show",
            variable=self.show_password_var,
            command=self._toggle_password,
        ).pack(side="right")

        self._label(
            account_body,
            "Password is stored in your operating system credential vault, not in settings.json.",
            color=self.MUTED,
            size=8,
            wraplength=400,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

        schedule = self._card(
            cards,
            "Schedule & behavior",
            "These preferences are saved on this computer",
        )
        schedule.grid(row=0, column=1, sticky="nsew", padx=(9, 0))
        schedule_body = tk.Frame(schedule, bg=self.PANEL)
        schedule_body.pack(fill="both", expand=True, padx=20, pady=(3, 18))

        self._field(schedule_body, "DAILY RUN TIME  ·  24-HOUR FORMAT", self.run_at_var)
        grid = tk.Frame(schedule_body, bg=self.PANEL)
        grid.pack(fill="x", pady=(4, 0))
        for col in range(2):
            grid.columnconfigure(col, weight=1, uniform="settings")

        self._mini_field(grid, "RETRY INTERVAL (MIN)", self.retry_var, 0, 0)
        self._mini_field(grid, "REQUEST TIMEOUT (SEC)", self.timeout_var, 0, 1)
        self._mini_field(grid, "LOGOUT CHECKS", self.logout_attempts_var, 1, 0)
        self._mini_field(grid, "CHECK INTERVAL (SEC)", self.logout_interval_var, 1, 1)

        actions = tk.Frame(outer, bg=self.BG)
        actions.pack(fill="x", pady=(17, 13))
        self.save_button = ttk.Button(
            actions,
            text="Save settings",
            style="Secondary.TButton",
            command=self.on_save,
        )
        self.save_button.pack(side="left")
        self.run_button = ttk.Button(
            actions,
            text="▶  Run once now",
            style="Accent.TButton",
            command=self.on_run_once,
        )
        self.run_button.pack(side="right", padx=(8, 0))
        self.schedule_button = ttk.Button(
            actions,
            text="◷  Start daily schedule",
            style="Secondary.TButton",
            command=self.on_start_schedule,
        )
        self.schedule_button.pack(side="right", padx=(8, 0))
        self.stop_button = ttk.Button(
            actions,
            text="■  Stop",
            style="Stop.TButton",
            command=self.on_stop,
            state="disabled",
        )
        self.stop_button.pack(side="right")

        status_card = tk.Frame(
            outer,
            bg=self.PANEL_ALT,
            highlightbackground=self.BORDER,
            highlightthickness=1,
        )
        status_card.pack(fill="x", pady=(0, 13))
        status_body = tk.Frame(status_card, bg=self.PANEL_ALT)
        status_body.pack(fill="x", padx=17, pady=13)
        self._label(
            status_body, "CURRENT STATUS", color=self.ACCENT, size=8, weight="bold",
            bg=self.PANEL_ALT,
        ).pack(anchor="w")
        self.status_heading = self._label(
            status_body, self.status_var.get(), size=12, weight="bold",
            bg=self.PANEL_ALT,
        )
        self.status_heading.pack(anchor="w", pady=(3, 0))
        self.status_detail = self._label(
            status_body, self.status_detail_var.get(), color=self.MUTED,
            size=9, bg=self.PANEL_ALT, wraplength=850, justify="left",
        )
        self.status_detail.pack(anchor="w", pady=(3, 0))

        logs = self._card(
            outer,
            "Activity log",
            "Live output from the session manager",
        )
        logs.pack(fill="both", expand=True)
        logs_body = tk.Frame(logs, bg=self.PANEL)
        logs_body.pack(fill="both", expand=True, padx=16, pady=(10, 15))

        self.log_text = tk.Text(
            logs_body,
            height=10,
            bg="#08111F",
            fg="#C8D5E8",
            insertbackground=self.TEXT,
            relief="flat",
            bd=0,
            padx=12,
            pady=10,
            font=("Cascadia Code", 9),
            wrap="word",
            state="disabled",
        )
        scrollbar = ttk.Scrollbar(logs_body, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        footer = tk.Frame(outer, bg=self.BG)
        footer.pack(fill="x", pady=(9, 0))
        self._label(
            footer,
            "Unofficial utility  •  Use only an account you are authorized to access",
            color="#71829B",
            size=8,
            bg=self.BG,
        ).pack(side="left")
        self._label(
            footer,
            "Settings are local to this computer",
            color="#71829B",
            size=8,
            bg=self.BG,
        ).pack(side="right")

    def _mini_field(
        self,
        parent: tk.Widget,
        label: str,
        variable: tk.StringVar,
        row: int,
        column: int,
    ) -> None:
        cell = tk.Frame(parent, bg=self.PANEL)
        cell.grid(
            row=row,
            column=column,
            sticky="ew",
            padx=(0, 10) if column == 0 else (10, 0),
            pady=(5, 1),
        )
        self._label(cell, label, color=self.MUTED, size=8, weight="bold").pack(
            anchor="w", pady=(7, 4)
        )
        ttk.Entry(cell, textvariable=variable).pack(fill="x")

    def _toggle_password(self) -> None:
        for child in self.root.winfo_children():
            self._set_password_visibility(child)

    def _set_password_visibility(self, widget: tk.Widget) -> None:
        if isinstance(widget, ttk.Entry) and str(widget.cget("show")) in {"•", ""}:
            # Only the account password field is toggled.
            if str(widget.cget("textvariable")) == str(self.password_var):
                widget.configure(show="" if self.show_password_var.get() else "•")
        for child in widget.winfo_children():
            self._set_password_visibility(child)

    def _collect_settings(self) -> dict:
        return engine.normalize_settings(
            {
                "username": self.username_var.get(),
                "remember_password": self.remember_password_var.get(),
                "run_at": self.run_at_var.get().strip(),
                "retry_every_minutes": self.retry_var.get(),
                "request_timeout_seconds": self.timeout_var.get(),
                "logout_verify_attempts": self.logout_attempts_var.get(),
                "logout_verify_interval_seconds": self.logout_interval_var.get(),
            }
        )

    def _save_form(
        self,
        *,
        require_credentials: bool = True,
    ) -> tuple[dict, tuple[str, str]]:
        settings = self._collect_settings()
        username = settings["username"]
        password = self.password_var.get()

        if require_credentials and (not username or not password):
            raise engine.PortalError("Enter both your username and password.")

        # Save preferences first. Never put the password in settings.json.
        settings = engine.save_settings(settings)
        password_saved = False
        if settings["remember_password"]:
            if username and password:
                engine.store_password(username, password)
                password_saved = True
            elif require_credentials:
                raise engine.PortalError("Enter both your username and password.")
        elif username:
            engine.delete_saved_password(username)

        engine.apply_settings(settings)
        self.settings = settings
        self.logger.info("Settings saved.")
        if password_saved:
            self.logger.info("Password saved in the operating system credential store.")
        elif not settings["remember_password"]:
            self.logger.info("Password remembering is disabled; the password is not stored.")
        return settings, (username, password)

    def on_save(self) -> None:
        try:
            self._save_form(require_credentials=False)
        except engine.PortalError as exc:
            messagebox.showerror("Could not save settings", str(exc), parent=self.root)
            return
        self._set_status("Settings saved", "Your preferences have been saved on this computer.", "ready")

    def on_run_once(self) -> None:
        try:
            _, credentials = self._save_form()
        except engine.PortalError as exc:
            messagebox.showerror("Check your settings", str(exc), parent=self.root)
            return
        self._start_worker("once", credentials)

    def on_start_schedule(self) -> None:
        try:
            _, credentials = self._save_form()
        except engine.PortalError as exc:
            messagebox.showerror("Check your settings", str(exc), parent=self.root)
            return
        self._start_worker("schedule", credentials)

    def _safe_after(self, callback, *args) -> None:
        """Schedule a UI callback unless the window is already closing."""
        if self.closing:
            return
        try:
            self.root.after(0, callback, *args)
        except (RuntimeError, tk.TclError):
            pass

    def _start_worker(self, mode: str, credentials: tuple[str, str]) -> None:
        if self.busy:
            return
        self.busy = True
        self.stop_event = threading.Event()
        self._set_buttons(running=True)
        if mode == "once":
            # A one-time HTTP transaction is allowed to finish safely; Stop
            # is reserved for the interruptible daily scheduler.
            self.stop_button.configure(state="disabled")
        if mode == "once":
            self._set_status("Running now", "Checking the current portal session and refreshing it if needed.", "running")
        else:
            self._set_status(
                "Daily schedule active",
                f"The manager will run every day at {self.run_at_var.get()}. It runs immediately when started after today's scheduled time.",
                "running",
            )

        def task() -> None:
            try:
                if mode == "once":
                    engine.refresh_session(self.logger, credentials=credentials)
                else:
                    engine.run_daily(
                        self.logger,
                        stop_event=self.stop_event,
                        credentials=credentials,
                    )
            except engine.PortalError as exc:
                self.logger.error("Operation failed: %s", exc)
                self._safe_after(
                    lambda message=str(exc): self._set_status(
                        "Operation failed", message, "error"
                    )
                )
            except Exception:
                self.logger.exception("Unexpected application error.")
                self._safe_after(
                    lambda: self._set_status(
                        "Unexpected error",
                        "An unexpected error occurred. Review the activity log for details.",
                        "error",
                    )
                )
            finally:
                self._safe_after(self._worker_finished, mode)

        self.worker = threading.Thread(
            target=task,
            name="aut-session-manager",
            daemon=True,
        )
        self.worker.start()

    def _worker_finished(self, mode: str) -> None:
        self.busy = False
        self._set_buttons(running=False)
        if mode == "schedule" and self.stop_event and self.stop_event.is_set():
            self._set_status("Stopped", "The daily schedule has been stopped.", "ready")
        elif mode == "once" and self.status_var.get() == "Running now":
            self._set_status("Finished", "The one-time operation has finished. Check the activity log for the result.", "ready")

    def on_stop(self) -> None:
        if self.stop_event is not None:
            self.stop_event.set()
            self.logger.info("Stop requested. Any in-progress network request will finish before the worker exits.")
            self.stop_button.configure(state="disabled")
            self._set_status("Stopping", "Waiting for the current operation to finish safely.", "running")

    def _set_buttons(self, running: bool) -> None:
        normal = "disabled" if running else "normal"
        self.save_button.configure(state=normal)
        self.run_button.configure(state=normal)
        self.schedule_button.configure(state=normal)
        self.stop_button.configure(state="normal" if running else "disabled")

    def _set_status(self, title: str, detail: str, state: str) -> None:
        if self.closing:
            return
        self.status_var.set(title)
        self.status_detail_var.set(detail)
        self.status_heading.configure(text=title)
        self.status_detail.configure(text=detail)
        if state == "running":
            self.status_pill.configure(text="●  RUNNING", bg="#24345A", fg="#AFC1FF")
        elif state == "error":
            self.status_pill.configure(text="●  ATTENTION", bg="#492638", fg=self.RED)
        else:
            self.status_pill.configure(text="●  READY", bg="#15352F", fg=self.GREEN)

    def flush_log_queue(self) -> None:
        if self.closing:
            return
        messages = []
        while True:
            try:
                messages.append(self.log_queue.get_nowait())
            except queue.Empty:
                break
        if messages:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", "\n".join(messages) + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

    def on_close(self) -> None:
        if self.busy:
            if not messagebox.askyesno(
                "Exit application",
                "A task is still running. Stop the scheduler and close the window?",
                parent=self.root,
            ):
                return
            if self.stop_event is not None:
                self.stop_event.set()
        self.closing = True
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def main() -> int:
    root = tk.Tk()
    InternetManagerApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
