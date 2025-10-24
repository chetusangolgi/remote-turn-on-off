import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, font
import subprocess
import sys
import os
import json
import threading
import queue
import platform
from datetime import datetime, timedelta, timezone
import time

# --- Get the directory where the script is located ---
SCRIPT_DIR = os.path.dirname(os.path.realpath(sys.argv[0]))
DEVICES_FILE = os.path.join(SCRIPT_DIR, "devices.json")
SCHEDULES_FILE = os.path.join(SCRIPT_DIR, "schedules.json")
# --- MODIFIED: Replaced pytz with built-in timezone for portability ---
IST = timezone(timedelta(hours=5, minutes=30))


# --- Modern Color Palette (Unchanged) ---
COLORS = {
    "bg_primary": "#0F172A",
    "bg_secondary": "#1E293B",
    "bg_card": "#1E293B",
    "bg_card_hover": "#334155",
    "accent": "#3B82F6",
    "accent_hover": "#2563EB",
    "success": "#10B981",
    "danger": "#EF4444",
    "warning": "#F59E0B",
    "text_primary": "#F8FAFC",
    "text_secondary": "#94A3B8",
    "border": "#334155",
    "shadow": "#0a0f1a"
}

# --- PowerShell Script for Wake-on-LAN (Unchanged) ---
POWERSHELL_WAKE_SCRIPT = """
function Send-WOL {
    param([string]$mac, [string]$broadcast, [int]$port)
    $macClean = $mac -replace '[:\-\.]', ''
    if ($macClean.Length -ne 12) { throw "Invalid MAC address." }
    $macBytes = for ($i = 0; $i -lt 12; $i += 2) { [Convert]::ToByte($macClean.Substring($i, 2), 16) }
    $magicPacket = [byte[]](,0xFF * 6) + ($macBytes * 16)
    $udpClient = New-Object System.Net.Sockets.UdpClient
    $udpClient.EnableBroadcast = $true
    $endpoint = New-Object System.Net.IPEndPoint ([System.Net.IPAddress]::Parse($broadcast)), $port
    try {
        $udpClient.Send($magicPacket, $magicPacket.Length, $endpoint)
        Write-Output "✅ Success! Magic packet sent to $mac."
    } catch {
        throw "Failed to send UDP packet: $_"
    } finally {
        $udpClient.Close()
    }
}
"""

# --- MODIFIED: Dialog now handles separate Wake and Shutdown schedules ---
class ScheduleDialog(tk.Toplevel):
    def __init__(self, parent, title="Set Daily Schedules", current_schedules={}):
        super().__init__(parent)
        self.result = None
        self.current_schedules = current_schedules

        self.title(title)
        self.configure(bg=COLORS["bg_primary"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.create_body()
        self.create_buttons()

        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_y() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{x}+{y}")
        self.bind("<Escape>", lambda e: self.cancel())
        self.wait_window()

    def create_body(self):
        main_frame = tk.Frame(self, bg=COLORS["bg_primary"], padx=35, pady=25)
        main_frame.pack(fill="both", expand=True, padx=2, pady=2)
        main_frame.grid_columnconfigure(1, weight=1)

        style = ttk.Style()
        style.configure("TCheckbutton", background=COLORS["bg_primary"], foreground=COLORS["text_secondary"], font=("Segoe UI", 10))
        style.map("TCheckbutton", background=[('active', COLORS["bg_primary"])])

        # --- Wake Schedule Row ---
        self.wake_enabled_var = tk.BooleanVar()
        ttk.Checkbutton(main_frame, text="Daily Wake Time", variable=self.wake_enabled_var, style="TCheckbutton", command=self._toggle_wake_spinners).grid(row=0, column=0, sticky="w", pady=8, padx=(0,15))
        self.wake_time_frame = tk.Frame(main_frame, bg=COLORS["bg_primary"])
        self.wake_time_frame.grid(row=0, column=1, sticky="ew")
        self.wake_hour_spinbox, self.wake_minute_spinbox = self._create_time_spinners(self.wake_time_frame)

        # --- Shutdown Schedule Row ---
        self.shutdown_enabled_var = tk.BooleanVar()
        ttk.Checkbutton(main_frame, text="Daily Shutdown Time", variable=self.shutdown_enabled_var, style="TCheckbutton", command=self._toggle_shutdown_spinners).grid(row=1, column=0, sticky="w", pady=8, padx=(0,15))
        self.shutdown_time_frame = tk.Frame(main_frame, bg=COLORS["bg_primary"])
        self.shutdown_time_frame.grid(row=1, column=1, sticky="ew")
        self.shutdown_hour_spinbox, self.shutdown_minute_spinbox = self._create_time_spinners(self.shutdown_time_frame)

        self._populate_initial_values()

    def _create_time_spinners(self, parent):
        now = datetime.now(IST)
        spinbox_args = { "from_": 0, "to": 23, "width": 5, "font": ("Segoe UI", 11), "justify": 'center', "bg": COLORS["bg_secondary"], "fg": COLORS["text_primary"], "buttonbackground": COLORS["bg_secondary"], "relief": "flat", "highlightthickness": 1, "highlightbackground": COLORS["border"], }
        hour_spinbox = tk.Spinbox(parent, **spinbox_args); hour_spinbox.pack(side="left", ipady=5, padx=(0, 5))
        tk.Label(parent, text=":", bg=COLORS["bg_primary"], fg=COLORS["text_primary"], font=("Segoe UI", 14, "bold")).pack(side="left", padx=5)
        spinbox_args["to"] = 59
        minute_spinbox = tk.Spinbox(parent, **spinbox_args); minute_spinbox.pack(side="left", ipady=5, padx=(5, 0))
        return hour_spinbox, minute_spinbox

    def _populate_initial_values(self):
        # Wake
        wake_schedule = self.current_schedules.get("Wake")
        if wake_schedule:
            self.wake_enabled_var.set(True)
            hour, minute = wake_schedule['time_str'].split(':')
            self.wake_hour_spinbox.delete(0, "end"); self.wake_hour_spinbox.insert(0, hour)
            self.wake_minute_spinbox.delete(0, "end"); self.wake_minute_spinbox.insert(0, minute)
        else:
            self.wake_enabled_var.set(False)
        self._toggle_wake_spinners()

        # Shutdown
        shutdown_schedule = self.current_schedules.get("Shutdown")
        if shutdown_schedule:
            self.shutdown_enabled_var.set(True)
            hour, minute = shutdown_schedule['time_str'].split(':')
            self.shutdown_hour_spinbox.delete(0, "end"); self.shutdown_hour_spinbox.insert(0, hour)
            self.shutdown_minute_spinbox.delete(0, "end"); self.shutdown_minute_spinbox.insert(0, minute)
        else:
            self.shutdown_enabled_var.set(False)
        self._toggle_shutdown_spinners()

    def _toggle_wake_spinners(self):
        state = "normal" if self.wake_enabled_var.get() else "disabled"
        self.wake_hour_spinbox.config(state=state)
        self.wake_minute_spinbox.config(state=state)

    def _toggle_shutdown_spinners(self):
        state = "normal" if self.shutdown_enabled_var.get() else "disabled"
        self.shutdown_hour_spinbox.config(state=state)
        self.shutdown_minute_spinbox.config(state=state)

    def create_buttons(self):
        btn_frame = tk.Frame(self, bg=COLORS["bg_primary"]); btn_frame.pack(fill="x", padx=37, pady=(10, 25))
        cancel_btn = tk.Button(btn_frame, text="Cancel", command=self.cancel, bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=("Segoe UI", 11, "bold"), relief="flat", padx=40, pady=12, cursor="hand2", bd=0, activebackground=COLORS["bg_card_hover"], activeforeground=COLORS["text_primary"]); cancel_btn.pack(side="right", padx=(15, 0))
        ok_btn = tk.Button(btn_frame, text="Save Schedules", command=self.ok, bg=COLORS["accent"], fg=COLORS["text_primary"], font=("Segoe UI", 11, "bold"), relief="flat", padx=40, pady=12, cursor="hand2", bd=0, activebackground=COLORS["accent_hover"], activeforeground=COLORS["text_primary"]); ok_btn.pack(side="right")

    def ok(self):
        self.result = {}
        try:
            if self.wake_enabled_var.get():
                hour = int(self.wake_hour_spinbox.get())
                minute = int(self.wake_minute_spinbox.get())
                self.result["Wake"] = f"{hour:02}:{minute:02}"
            else:
                self.result["Wake"] = None

            if self.shutdown_enabled_var.get():
                hour = int(self.shutdown_hour_spinbox.get())
                minute = int(self.shutdown_minute_spinbox.get())
                self.result["Shutdown"] = f"{hour:02}:{minute:02}"
            else:
                self.result["Shutdown"] = None
            self.destroy()
        except ValueError: messagebox.showerror("Error", "Invalid time format.", parent=self)
            
    def cancel(self): self.result = None; self.destroy()

# --- DeviceDialog class is unchanged ---
class DeviceDialog(tk.Toplevel):
    def __init__(self, parent, title="Device Configuration", device_info=None):
        super().__init__(parent)
        self.device_info = device_info if device_info else {}
        self.result = None
        self.title(title)
        self.configure(bg=COLORS["bg_primary"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.create_body()
        self.create_buttons()
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_y() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{x}+{y}")
        self.name_entry.focus_set()
        self.bind("<Escape>", lambda e: self.cancel())
        self.wait_window()
    def create_body(self):
        main_frame = tk.Frame(self, bg=COLORS["bg_primary"], padx=35, pady=25)
        main_frame.pack(fill="both", expand=True, padx=2, pady=2)
        main_frame.grid_columnconfigure(0, weight=0)
        main_frame.grid_columnconfigure(1, weight=1)
        def create_field(parent, label_text, row, default_value="", show=None):
            label = tk.Label(parent, text=label_text, bg=COLORS["bg_primary"], fg=COLORS["text_primary"], font=("Segoe UI", 10), anchor="w", width=18)
            label.grid(row=row, column=0, sticky="w", padx=(0, 15), pady=8)
            entry = tk.Entry(parent, bg=COLORS["bg_card"], fg=COLORS["text_primary"], insertbackground=COLORS["text_primary"], relief="flat", font=("Segoe UI", 11), show=show, highlightthickness=2, highlightbackground=COLORS["border"], highlightcolor=COLORS["accent"], bd=0)
            entry.grid(row=row, column=1, sticky="ew", pady=8, ipady=10)
            entry.insert(0, default_value)
            return entry
        def create_section(parent, text, row):
            separator = tk.Frame(parent, bg=COLORS["border"], height=1)
            separator.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(20, 15))
            section_label = tk.Label(parent, text=text, bg=COLORS["bg_primary"], fg=COLORS["accent"], font=("Segoe UI", 11, "bold"))
            section_label.grid(row=row+1, column=0, columnspan=2, sticky="w", pady=(0, 10))
        tk.Label(main_frame, text="Device Name", bg=COLORS["bg_primary"], fg=COLORS["text_primary"], font=("Segoe UI", 10), anchor="w", width=18).grid(row=0, column=0, sticky="w", padx=(0, 15), pady=8)
        self.name_entry = tk.Entry(main_frame, bg=COLORS["bg_card"], fg=COLORS["text_primary"], insertbackground=COLORS["text_primary"], relief="flat", font=("Segoe UI", 11), highlightthickness=2, highlightbackground=COLORS["border"], highlightcolor=COLORS["accent"], bd=0)
        self.name_entry.grid(row=0, column=1, sticky="ew", pady=8, ipady=10)
        self.name_entry.insert(0, self.device_info.get("name", ""))
        create_section(main_frame, "⚡ Wake on LAN Settings", 1)
        self.mac_entry = create_field(main_frame, "MAC Address", 3, self.device_info.get("mac", ""))
        self.broadcast_entry = create_field(main_frame, "Broadcast IP", 4, self.device_info.get("broadcast", "192.168.1.255"))
        self.port_entry = create_field(main_frame, "Port", 5, self.device_info.get("port", "9"))
        create_section(main_frame, "🔌 Remote Shutdown Settings", 6)
        self.target_entry = create_field(main_frame, "Target IP/Host", 8, self.device_info.get("target", ""))
        self.user_entry = create_field(main_frame, "Username (PC\\User)", 9, self.device_info.get("user", ""))
        self.pass_entry = create_field(main_frame, "Password", 10, self.device_info.get("password", ""), show="●")
    def create_buttons(self):
        btn_frame = tk.Frame(self, bg=COLORS["bg_primary"])
        btn_frame.pack(fill="x", padx=37, pady=(10, 25))
        cancel_btn = tk.Button(btn_frame, text="Cancel", command=self.cancel, bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=("Segoe UI", 11, "bold"), relief="flat", padx=40, pady=12, cursor="hand2", bd=0, activebackground=COLORS["bg_card_hover"], activeforeground=COLORS["text_primary"])
        cancel_btn.pack(side="right", padx=(15, 0))
        ok_btn = tk.Button(btn_frame, text="Save Device", command=self.ok, bg=COLORS["accent"], fg=COLORS["text_primary"], font=("Segoe UI", 11, "bold"), relief="flat", padx=40, pady=12, cursor="hand2", bd=0, activebackground=COLORS["accent_hover"], activeforeground=COLORS["text_primary"])
        ok_btn.pack(side="right")
    def ok(self):
        self.result = {"name": self.name_entry.get().strip(), "mac": self.mac_entry.get().strip(), "broadcast": self.broadcast_entry.get().strip(), "port": self.port_entry.get().strip(), "target": self.target_entry.get().strip(), "user": self.user_entry.get().strip(), "password": self.pass_entry.get().strip()}
        if not self.result["name"] or not self.result["mac"] or not self.result["target"]:
            messagebox.showerror("Error", "Device Name, MAC Address, and Target IP are required.", parent=self)
            self.result = None; return
        self.destroy()
    def cancel(self):
        self.result = None; self.destroy()

def create_rounded_rect(canvas, x, y, rect_width, rect_height, radius, **kwargs):
    points = [x + radius, y, x + rect_width - radius, y, x + rect_width, y, x + rect_width, y + radius, x + rect_width, y + rect_height - radius, x + rect_width, y + rect_height, x + rect_width - radius, y + rect_height, x + radius, y + rect_height, x, y + rect_height, x, y + rect_height - radius, x, y + radius, x, y]
    return canvas.create_polygon(points, **kwargs, smooth=True)

class AddDeviceCard(tk.Canvas):
    def __init__(self, parent, app_controller, **kwargs):
        # --- MODIFIED: Removed fixed width ---
        super().__init__(parent, height=255, highlightthickness=0, bg=COLORS["bg_primary"], **kwargs)
        self.app = app_controller; self.is_hover = False
        self.bind("<Enter>", self.on_enter); self.bind("<Leave>", self.on_leave); self.bind("<Button-1>", lambda e: self.app.add_device())
        self.bind("<Configure>", self.on_resize)

    def on_resize(self, event=None):
        self.draw_card()

    def draw_card(self):
        self.delete("all")
        width = self.winfo_width()
        if width < 2: return
        height = 255; radius = 12
        border_color = COLORS["accent"] if self.is_hover else COLORS["border"]; bg = COLORS["bg_card_hover"] if self.is_hover else COLORS["bg_card"]
        create_rounded_rect(self, 0, 0, width, height, radius, fill=bg, outline="")
        dash_length = 10; gap_length = 5
        for i in range(0, width, dash_length + gap_length): self.create_line(i, 0, min(i + dash_length, width), 0, fill=border_color, width=2)
        for i in range(0, width, dash_length + gap_length): self.create_line(i, height, min(i + dash_length, width), height, fill=border_color, width=2)
        for i in range(0, height, dash_length + gap_length): self.create_line(0, i, 0, min(i + dash_length, height), fill=border_color, width=2)
        for i in range(0, height, dash_length + gap_length): self.create_line(width, i, width, min(i + dash_length, height), fill=border_color, width=2)
        icon_size = 50; center_x, center_y = width // 2, height // 2 - 20; icon_color = COLORS["accent"] if self.is_hover else COLORS["text_secondary"]
        self.create_rectangle(center_x - 3, center_y - icon_size // 2, center_x + 3, center_y + icon_size // 2, fill=icon_color, outline="")
        self.create_rectangle(center_x - icon_size // 2, center_y - 3, center_x + icon_size // 2, center_y + 3, fill=icon_color, outline="")
        text_color = COLORS["accent"] if self.is_hover else COLORS["text_secondary"]
        self.create_text(width // 2, height // 2 + 40, text="Add New Device", fill=text_color, font=("Segoe UI", 12, "bold"))
    def on_enter(self, event): self.is_hover = True; self.config(cursor="hand2"); self.draw_card()
    def on_leave(self, event): self.is_hover = False; self.config(cursor=""); self.draw_card()

class DeviceCard(tk.Canvas):
    def __init__(self, parent, device_info, app_controller, **kwargs):
        # --- MODIFIED: Removed fixed width ---
        super().__init__(parent, height=255, highlightthickness=0, bg=COLORS["bg_primary"], **kwargs)
        self.device_info = device_info
        self.app = app_controller
        self.is_hover = False
        self.is_selected = False
        
        self.status_text = self.device_info.get("last_status", "Unknown")
        self.status_color = {
            "Online": COLORS["success"],
            "Offline": COLORS["danger"],
        }.get(self.status_text, COLORS["text_secondary"])

        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)
        self.bind("<Button-1>", lambda e: self.app.select_card(self.device_info["name"]))
        self.bind("<Configure>", self.on_resize)
    
    def on_resize(self, event=None):
        self.draw_card()

    def _draw_svg_icon(self, x, y, icon_name, tag_name, size=16):
        icons = { "edit": [ (0.1*size, 0.7*size), (0.1*size, 0.9*size), (0.3*size, 0.9*size), (0.9*size, 0.3*size), (0.7*size, 0.1*size), 'poly', (0.1*size, 0.7*size), (0.3*size, 0.9*size), 'line'], "delete": [ (0.2*size, 0.2*size), (0.8*size, 0.2*size), (0.75*size, 0.9*size), (0.25*size, 0.9*size), 'poly', (0.1*size, 0.2*size), (0.9*size, 0.2*size), 'line', (0.4*size, 0.1*size), (0.6*size, 0.1*size), (0.6*size, 0.0*size), (0.4*size, 0.0*size), 'poly'], "schedule": [ (0.1*size, 0.2*size), (0.9*size, 0.2*size), (0.9*size, 0.9*size), (0.1*size, 0.9*size), 'poly', (0.1*size, 0.35*size), (0.9*size, 0.35*size), 'line', (0.3*size, 0.2*size), (0.3*size, 0.1*size), 'line', (0.7*size, 0.2*size), (0.7*size, 0.1*size), 'line', (0.5*size, 0.5*size), (0.5*size, 0.7*size), 'line', (0.5*size, 0.5*size), (0.7*size, 0.5*size), 'line'] }
        path = icons.get(icon_name);
        if not path: return
        self.create_rectangle(x, y, x+size, y+size, fill="", outline="", tags=tag_name)
        current_poly = []
        for item in path:
            if isinstance(item, str):
                points = [(p[0]+x, p[1]+y) for p in current_poly]
                if item == 'poly' and current_poly: self.create_polygon(points, fill="", outline=COLORS["text_secondary"], width=1.5, tags=tag_name, joinstyle="round")
                elif item == 'line' and len(current_poly) == 2: self.create_line(points[0], points[1], fill=COLORS["text_secondary"], width=1.5, tags=tag_name, capstyle="round")
                current_poly = []
            else: current_poly.append(item)

    def create_icon_button(self, x, y, icon_name, command, tag_name):
        size = 20
        self._draw_svg_icon(x, y, icon_name, tag_name, size=size)
        def button_click(e): command(); return "break"
        def on_enter(e):
            for item in self.find_withtag(tag_name):
                if self.type(item) == 'polygon': self.itemconfig(item, outline=COLORS["accent"])
                elif self.type(item) == 'line': self.itemconfig(item, fill=COLORS["accent"])
            self.config(cursor="hand2")
        def on_leave(e):
            for item in self.find_withtag(tag_name):
                if self.type(item) == 'polygon': self.itemconfig(item, outline=COLORS["text_secondary"])
                elif self.type(item) == 'line': self.itemconfig(item, fill=COLORS["text_secondary"])
            self.config(cursor="")
        self.tag_bind(tag_name, "<Button-1>", button_click); self.tag_bind(tag_name, "<Enter>", on_enter); self.tag_bind(tag_name, "<Leave>", on_leave)

    def create_button(self, x, y, width, text, color, command):
        btn_height = 42; radius = 8
        tag = f"button_{text.replace(' ', '_')}_{self.device_info['name']}"
        r, g, b = self.winfo_rgb(color)
        hover_color = f'#{int(r/256*0.85):02x}{int(g/256*0.85):02x}{int(b/256*0.85):02x}'
        create_rounded_rect(self, x, y, width, btn_height, radius, fill=color, outline="", tags=(tag, f"{tag}_bg"))
        self.create_text(x+width/2, y+btn_height/2, text=text, fill="white", font=("Segoe UI", 10, "bold"), tags=tag)
        def button_click(e): command(); return "break"
        def on_enter(e): self.itemconfig(f"{tag}_bg", fill=hover_color); self.config(cursor="hand2")
        def on_leave(e): self.itemconfig(f"{tag}_bg", fill=color); self.config(cursor="")
        self.tag_bind(tag, "<Button-1>", button_click); self.tag_bind(tag, "<Enter>", on_enter); self.tag_bind(tag, "<Leave>", on_leave)

    def draw_card(self):
        self.delete("all")
        width = self.winfo_width()
        if width < 2: return
        height = 255; radius = 16
        bg = COLORS["bg_card_hover"] if self.is_selected or self.is_hover else COLORS["bg_card"]
        create_rounded_rect(self, 4, 4, width-4, height-4, radius, fill=COLORS["shadow"], outline="")
        create_rounded_rect(self, 1, 1, width-2, height-2, radius, fill=bg, outline=COLORS["border"], width=1)
        if self.is_selected:
            create_rounded_rect(self, 1, 1, width-2, height-2, radius, fill="", outline=COLORS["accent"], width=2)
        status_y = 35
        self.create_oval(20, status_y - 6, 32, status_y + 6, fill=self.status_color, outline="")
        self.create_text(42, status_y, text=self.device_info["name"], fill=COLORS["text_primary"], font=("Segoe UI", 16, "bold"), anchor="w")
        self.create_icon_button(width - 95, 25, "edit", self.edit_device, "edit_btn")
        self.create_icon_button(width - 65, 25, "delete", self.delete_device, "delete_btn")
        self.create_icon_button(width - 35, 25, "schedule", self.schedule_task, "schedule_btn")
        self.create_line(20, 70, width-20, 70, fill=COLORS["border"])
        self.create_text(20, 95, text="IP Address", fill=COLORS["text_secondary"], font=("Segoe UI", 9), anchor="w")
        self.create_text(width-20, 95, text=self.device_info['target'], fill=COLORS["text_primary"], font=("Segoe UI", 10), anchor="e")
        self.create_text(20, 120, text="Status", fill=COLORS["text_secondary"], font=("Segoe UI", 9), anchor="w")
        self.create_text(width-20, 120, text=self.status_text, fill=self.status_color, font=("Segoe UI", 10, "bold"), anchor="e")
        
        schedules = self.app.get_schedules_for_device(self.device_info["name"])
        y_offset = 145
        if schedules.get("Wake"):
             self.create_text(20, y_offset, text="Daily Wake", fill=COLORS["text_secondary"], font=("Segoe UI", 9), anchor="w")
             self.create_text(width-20, y_offset, text=schedules["Wake"]['time_str'], fill=COLORS["warning"], font=("Segoe UI", 10, "bold"), anchor="e")
             y_offset += 25
        if schedules.get("Shutdown"):
             self.create_text(20, y_offset, text="Daily Shutdown", fill=COLORS["text_secondary"], font=("Segoe UI", 9), anchor="w")
             self.create_text(width-20, y_offset, text=schedules["Shutdown"]['time_str'], fill=COLORS["warning"], font=("Segoe UI", 10, "bold"), anchor="e")
        
        button_width = (width - 40 - 10) / 2
        self.create_button(20, height - 62, button_width, "🔌 Shutdown", COLORS["danger"], lambda: self.app.shutdown_device(self.device_info))
        self.create_button(20 + button_width + 10, height - 62, button_width, "⚡ Wake", COLORS["success"], lambda: self.app.wake_device(self.device_info))

    def edit_device(self): self.app.select_card(self.device_info["name"]); self.app.edit_device()
    def delete_device(self): self.app.select_card(self.device_info["name"]); self.app.delete_device()
    def schedule_task(self): self.app.schedule_task(self.device_info)
    def set_status(self, status): self.status_text = status; self.status_color = {"Online": COLORS["success"], "Offline": COLORS["danger"], "Pinging...": COLORS["warning"]}.get(status, COLORS["text_secondary"]); self.draw_card()
    def set_selected(self, selected): self.is_selected = selected; self.draw_card()
    def on_enter(self, event): self.is_hover = True; self.config(cursor="hand2"); self.draw_card()
    def on_leave(self, event): self.is_hover = False; self.config(cursor=""); self.draw_card()

class FleetManagerApp:
    def __init__(self, root):
        self.root = root; self.root.title("PC Fleet Manager")
        self.root.state('zoomed'); self.root.minsize(800, 600)
        self.root.configure(bg=COLORS["bg_primary"])
        try:
            import ctypes; DWMWA_USE_IMMERSIVE_DARK_MODE = 20; hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()); value = ctypes.c_int(1); ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(value), ctypes.sizeof(value))
        except: pass
        self.devices = self.load_devices()
        # --- MODIFIED: Schedules are now a dictionary ---
        self.schedules = self.load_schedules()
        self.active_timers = {}
        self.device_cards = {}
        self.status_queue = queue.Queue()
        self.selected_device_name = None
        self._rebuild_job = None
        self.create_widgets()
        self.root.bind("<Configure>", self.on_resize)
        self.rebuild_device_grid()
        self.process_status_queue()
        self.initialize_schedules()
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def on_resize(self, event):
        if self._rebuild_job:
            self.root.after_cancel(self._rebuild_job)
        self._rebuild_job = self.root.after(200, self.rebuild_device_grid)

    def load_devices(self):
        try:
            if os.path.exists(DEVICES_FILE):
                with open(DEVICES_FILE, 'r') as f: return json.load(f)
        except (IOError, json.JSONDecodeError) as e: messagebox.showerror("Error", f"Could not read devices.json.\n{e}")
        return []

    def save_devices(self):
        try:
            with open(DEVICES_FILE, 'w') as f: json.dump(self.devices, f, indent=4)
        except IOError as e: self.update_status_bar(f"Error saving devices: {e}", True)

    # --- MODIFIED: Load schedules as a dictionary ---
    def load_schedules(self):
        try:
            if os.path.exists(SCHEDULES_FILE):
                with open(SCHEDULES_FILE, 'r') as f: 
                    data = json.load(f)
                    return data if isinstance(data, dict) else {} # Ensure it's a dict
        except (IOError, json.JSONDecodeError): pass
        return {}
        
    def save_schedules(self):
        try:
            with open(SCHEDULES_FILE, 'w') as f: json.dump(self.schedules, f, indent=4)
        except IOError as e: self.update_status_bar(f"Error saving schedules: {e}", True)
            
    def create_widgets(self):
        header = tk.Frame(self.root, bg=COLORS["bg_card"], height=80); header.pack(fill="x"); header.pack_propagate(False)
        tk.Label(header, text="🖥️ PC Fleet Manager", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=("Segoe UI", 20, "bold")).pack(side="left", padx=30, pady=20)
        self.subtitle = tk.Label(header, text="", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=("Segoe UI", 10)); self.subtitle.pack(side="left", padx=(0, 20), pady=20)
        btn_frame = tk.Frame(header, bg=COLORS["bg_card"]); btn_frame.pack(side="right", padx=30, pady=20)
        tk.Frame(self.root, bg=COLORS["border"], height=1).pack(fill="x")
        tk.Button(btn_frame, text="🔄 Refresh Statuses", command=self.check_all_statuses, bg=COLORS["accent"], fg=COLORS["text_primary"], font=("Segoe UI", 10, "bold"), relief="flat", padx=20, pady=8, cursor="hand2", activebackground=COLORS["accent_hover"], activeforeground=COLORS["text_primary"]).pack(side="right", padx=(10, 0))
        content_frame = tk.Frame(self.root, bg=COLORS["bg_primary"]); content_frame.pack(expand=True, fill="both", padx=20, pady=20)
        self.canvas = tk.Canvas(content_frame, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = tk.Scrollbar(content_frame, orient="vertical", command=self.canvas.yview, bg=COLORS["bg_secondary"], troughcolor=COLORS["bg_primary"])
        self.grid_frame = tk.Frame(self.canvas, bg=COLORS["bg_primary"])
        
        # --- MODIFIED: Ensure the grid frame resizes horizontally with the canvas ---
        self.grid_frame_window = self.canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")

        def on_canvas_configure(event):
            # Update the width of the grid_frame inside the canvas to match the canvas width
            self.canvas.itemconfig(self.grid_frame_window, width=event.width)

        self.canvas.bind("<Configure>", on_canvas_configure)
        # --- END MODIFICATION ---

        self.grid_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True); scrollbar.pack(side="right", fill="y")
        status_frame = tk.Frame(self.root, bg=COLORS["bg_secondary"], height=40); status_frame.pack(side="bottom", fill="x"); status_frame.pack_propagate(False)
        self.status_bar = tk.Label(status_frame, text="✓ Ready", bg=COLORS["bg_secondary"], fg=COLORS["text_secondary"], anchor="w", padx=30, font=("Segoe UI", 9)); self.status_bar.pack(fill="both", expand=True)

    def rebuild_device_grid(self):
        if self._rebuild_job: self.root.after_cancel(self._rebuild_job); self._rebuild_job = None
        for widget in self.grid_frame.winfo_children(): widget.destroy()
        self.device_cards.clear()
        self.root.update_idletasks()
        cols = max(1, self.grid_frame.winfo_width() // 320)
        for i, device in enumerate(self.devices):
            row, col = divmod(i, cols)
            card = DeviceCard(self.grid_frame, device, self)
            card.grid(row=row, column=col, padx=10, pady=10, sticky="nsew")
            self.device_cards[device["name"]] = card
        row, col = divmod(len(self.devices), cols)
        AddDeviceCard(self.grid_frame, self).grid(row=row, column=col, padx=10, pady=10, sticky="nsew")
        for i in range(cols): self.grid_frame.grid_columnconfigure(i, weight=1)
        self.select_card(None); self.update_subtitle()

    def update_subtitle(self):
        count = sum(len(v) for v in self.schedules.values())
        self.subtitle.config(text=f"{len(self.devices)} devices | {count} scheduled tasks")

    def select_card(self, device_name): self.selected_device_name = device_name; [card.set_selected(name == self.selected_device_name) for name, card in self.device_cards.items()]

    def add_device(self):
        dialog = DeviceDialog(self.root, "Add New Device")
        if dialog.result:
            if any(d['name'] == dialog.result['name'] for d in self.devices): messagebox.showerror("Error", "A device with this name already exists."); return
            self.devices.append(dialog.result); self.save_devices(); self.rebuild_device_grid(); self.update_status_bar(f"✓ Device '{dialog.result['name']}' added successfully")

    def edit_device(self):
        if not self.selected_device_name: messagebox.showinfo("Info", "Please select a device to edit."); return
        device_to_edit = next((d for d in self.devices if d["name"] == self.selected_device_name), None)
        if device_to_edit:
            dialog = DeviceDialog(self.root, "Edit Device", device_info=device_to_edit)
            if dialog.result:
                if dialog.result['name'] != self.selected_device_name and any(d['name'] == dialog.result['name'] for d in self.devices): messagebox.showerror("Error", "A device with this name already exists."); return
                device_to_edit.update(dialog.result); self.save_devices(); self.rebuild_device_grid(); self.update_status_bar(f"✓ Device '{dialog.result['name']}' updated")

    def delete_device(self):
        if not self.selected_device_name: messagebox.showinfo("Info", "Please select a device to delete."); return
        if messagebox.askyesno("Confirm Delete", f"Delete '{self.selected_device_name}'? This will also cancel all its daily schedules."):
            self.remove_all_schedules_for_device(self.selected_device_name)
            self.devices = [d for d in self.devices if d["name"] != self.selected_device_name]
            self.save_devices(); self.rebuild_device_grid(); self.update_status_bar(f"✓ Device deleted")

    def check_all_statuses(self):
        for device in self.devices:
            if card := self.device_cards.get(device["name"]): card.set_status("Pinging...")
            threading.Thread(target=self.ping_thread, args=(device,), daemon=True).start()

    def ping_thread(self, device):
        param = '-n' if platform.system().lower() == 'windows' else '-c'; command = ['ping', param, '1', '-w', '1000', device['target']]
        try:
            startupinfo = subprocess.STARTUPINFO(); startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            result = subprocess.run(command, capture_output=True, text=True, check=False, startupinfo=startupinfo)
            self.status_queue.put((device['name'], "Online" if result.returncode == 0 else "Offline"))
        except Exception: self.status_queue.put((device['name'], "Offline"))

    def process_status_queue(self):
        try:
            while not self.status_queue.empty():
                device_name, status = self.status_queue.get_nowait()
                
                # --- MODIFIED: Find device and save its new status ---
                device_to_update = next((d for d in self.devices if d["name"] == device_name), None)
                if device_to_update and device_to_update.get("last_status") != status:
                    device_to_update["last_status"] = status
                    self.save_devices()

                if card := self.device_cards.get(device_name):
                    card.set_status(status)
        finally:
            self.root.after(200, self.process_status_queue)

    def wake_device(self, device): self.run_command(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"{POWERSHELL_WAKE_SCRIPT}\nSend-WOL -mac '{device['mac']}' -broadcast '{device['broadcast']}' -port {device['port']}"], f"⚡ Waking up {device['name']}...")
    def shutdown_device(self, device):
        psshutdown = os.path.join(SCRIPT_DIR, "psshutdown.exe")
        if not os.path.exists(psshutdown): self.update_status_bar("❌ Error: psshutdown.exe not found.", True); return
        self.run_command(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f'& "{psshutdown}" \\\\{device["target"]} -u "{device["user"]}" -p "{device["password"]}" -k -f -accepteula'], f"🔌 Shutting down {device['name']}...")

    # --- MODIFIED: Logic updated for new data structure ---
    def get_schedules_for_device(self, device_name): return self.schedules.get(device_name, {})

    def schedule_task(self, device):
        current_schedules = self.get_schedules_for_device(device['name'])
        dialog = ScheduleDialog(self.root, f"Schedule for {device['name']}", current_schedules)
        if dialog.result:
            wake_time = dialog.result.get("Wake")
            if wake_time: self.add_schedule(device['name'], "Wake", wake_time)
            else: self.remove_schedule(device['name'], "Wake")
            
            shutdown_time = dialog.result.get("Shutdown")
            if shutdown_time: self.add_schedule(device['name'], "Shutdown", shutdown_time)
            else: self.remove_schedule(device['name'], "Shutdown")
            
            self.save_schedules()
            self.rebuild_device_grid()

    def add_schedule(self, device_name, action, time_str):
        if device_name not in self.schedules: self.schedules[device_name] = {}
        self.schedules[device_name][action] = {"time_str": time_str}
        
        hour, minute = map(int, time_str.split(':'))
        now = datetime.now(IST)
        next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if next_run <= now: next_run += timedelta(days=1)
        delay = (next_run - now).total_seconds()

        if device_name not in self.active_timers: self.active_timers[device_name] = {}
        timer = threading.Timer(delay, self.run_scheduled_task, args=[device_name, action])
        self.active_timers[device_name][action] = timer
        timer.start()
        self.update_status_bar(f"✓ {action} task for {device_name} next runs at {next_run.strftime('%H:%M')}")

    def remove_schedule(self, device_name, action):
        if device_name in self.active_timers and action in self.active_timers[device_name]:
            self.active_timers[device_name][action].cancel()
            del self.active_timers[device_name][action]
        if device_name in self.schedules and action in self.schedules[device_name]:
            del self.schedules[device_name][action]
            if not self.schedules[device_name]: del self.schedules[device_name]

    def remove_all_schedules_for_device(self, device_name):
        if device_name in self.schedules:
            for action in list(self.schedules[device_name].keys()):
                self.remove_schedule(device_name, action)
        self.save_schedules()
        self.rebuild_device_grid()

    def run_scheduled_task(self, device_name, action):
        device = next((d for d in self.devices if d["name"] == device_name), None)
        if device:
            if action == "Wake": self.wake_device(device)
            elif action == "Shutdown": self.shutdown_device(device)
        
        schedule_info = self.schedules.get(device_name, {}).get(action)
        if schedule_info:
            self.root.after(0, self.add_schedule, device_name, action, schedule_info['time_str'])

    def initialize_schedules(self):
        for device_name, actions in list(self.schedules.items()):
            for action, schedule_info in list(actions.items()):
                self.add_schedule(device_name, action, schedule_info['time_str'])

    def run_command(self, command, initial_status):
        self.update_status_bar(initial_status)
        threading.Thread(target=self._execute_command_thread, args=(command,), daemon=True).start()

    def _execute_command_thread(self, command):
        try:
            startupinfo = subprocess.STARTUPINFO(); startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            result = subprocess.run(command, capture_output=True, text=True, check=False, encoding='utf-8', startupinfo=startupinfo)
            output = (result.stdout or result.stderr).strip(); is_error = result.returncode != 0
            self.root.after(0, lambda: self.update_status_bar(output or "✓ Command sent.", is_error))
        except Exception as e: self.root.after(0, lambda: self.update_status_bar(f"❌ Execution failed: {e}", True))

    def update_status_bar(self, message, is_error=False):
        clean_msg = message.replace('PsShutdown v2.6 - Shutdown, logoff and power manage local and remote systems\nCopyright (C) 1999-2023 Mark Russinovich\nSysinternals - www.sysinternals.com', '').strip()
        self.status_bar.config(text=clean_msg, fg=COLORS["danger"] if is_error else COLORS["text_secondary"])

    def on_closing(self):
        for device_timers in self.active_timers.values():
            for timer in device_timers.values(): timer.cancel()
        self.root.destroy()
        
if __name__ == "__main__":
    root = tk.Tk()
    app = FleetManagerApp(root)
    root.mainloop()

