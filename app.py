import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, font
import subprocess
import sys
import os
import json
import threading
import queue
import platform

# --- Get the directory where the script is located ---
SCRIPT_DIR = os.path.dirname(os.path.realpath(sys.argv[0]))
DEVICES_FILE = os.path.join(SCRIPT_DIR, "devices.json")

# --- Modern Color Palette ---
COLORS = {
    "bg_primary": "#0F172A",      # Dark slate background
    "bg_secondary": "#1E293B",    # Lighter slate
    "bg_card": "#1E293B",
    "bg_card_hover": "#334155",
    "accent": "#3B82F6",          # Blue accent
    "accent_hover": "#2563EB",
    "success": "#10B981",         # Green
    "danger": "#EF4444",          # Red
    "warning": "#F59E0B",         # Amber
    "text_primary": "#F8FAFC",    # Almost white
    "text_secondary": "#94A3B8",  # Slate gray
    "border": "#334155",
    "shadow": "#0a0f1a"           # Darker background for shadow effect
}

# --- PowerShell Script for Wake-on-LAN ---
POWERSHELL_WAKE_SCRIPT = """
function Send-WOL {
    param(
        [string]$mac,
        [string]$broadcast,
        [int]$port
    )
    $macClean = $mac -replace '[:\-\.]', ''
    if ($macClean.Length -ne 12) { throw "Invalid MAC address." }
    $macBytes = for ($i = 0; $i -lt 12; $i += 2) { [Convert]::ToByte($macClean.Substring($i, 2), 16) }
    $magicPacket = [byte[]](,0xFF * 6) + ($macBytes * 16)
    $udpClient = New-Object System.Net.Sockets.UdpClient
    $udpClient.EnableBroadcast = $true
    $endpoint = New-Object System.Net.IPEndPoint ([System.Net.IPAddress]::Parse($broadcast)), $port
    try {
        $bytesSent = $udpClient.Send($magicPacket, $magicPacket.Length, $endpoint)
        Write-Output "✅ Success! Magic packet sent to $mac."
    }
    catch {
        throw "Failed to send UDP packet: $_"
    }
    finally {
        $udpClient.Close()
    }
}
"""

class DeviceDialog(tk.Toplevel):
    """Modern styled dialog for adding or editing a device."""
    def __init__(self, parent, title="Device Configuration", device_info=None):
        super().__init__(parent)
        self.device_info = device_info if device_info else {}
        self.result = None

        self.title(title)
        self.configure(bg=COLORS["bg_primary"])
        self.resizable(False, False)

        # Make modal
        self.transient(parent)
        self.grab_set()

        self.create_body()
        self.create_buttons()

        # Center on parent
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_y() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{x}+{y}")

        self.name_entry.focus_set()

        # Bind Escape key to cancel
        self.bind("<Escape>", lambda e: self.cancel())

        self.wait_window()

    def create_body(self):
        main_frame = tk.Frame(self, bg=COLORS["bg_primary"], padx=35, pady=25)
        main_frame.pack(fill="both", expand=True, padx=2, pady=2)

        # Configure grid columns
        main_frame.grid_columnconfigure(0, weight=0)  # Label column - fixed width
        main_frame.grid_columnconfigure(1, weight=1)  # Entry column - expandable

        def create_field(parent, label_text, row, default_value="", show=None):
            # Label on the left
            label = tk.Label(parent, text=label_text, bg=COLORS["bg_primary"],
                           fg=COLORS["text_primary"], font=("Segoe UI", 10), anchor="w", width=18)
            label.grid(row=row, column=0, sticky="w", padx=(0, 15), pady=8)

            # Entry on the right
            entry = tk.Entry(parent, bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                           insertbackground=COLORS["text_primary"], relief="flat", font=("Segoe UI", 11),
                           show=show, highlightthickness=2, highlightbackground=COLORS["border"],
                           highlightcolor=COLORS["accent"], bd=0)
            entry.grid(row=row, column=1, sticky="ew", pady=8, ipady=10)
            entry.insert(0, default_value)
            return entry

        def create_section(parent, text, row):
            separator = tk.Frame(parent, bg=COLORS["border"], height=1)
            separator.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(20, 15))

            section_label = tk.Label(parent, text=text, bg=COLORS["bg_primary"], fg=COLORS["accent"],
                                    font=("Segoe UI", 11, "bold"))
            section_label.grid(row=row+1, column=0, columnspan=2, sticky="w", pady=(0, 10))

        # Device Name
        tk.Label(main_frame, text="Device Name", bg=COLORS["bg_primary"],
                fg=COLORS["text_primary"], font=("Segoe UI", 10), anchor="w", width=18).grid(
                    row=0, column=0, sticky="w", padx=(0, 15), pady=8)
        self.name_entry = tk.Entry(main_frame, bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                                   insertbackground=COLORS["text_primary"], relief="flat", font=("Segoe UI", 11),
                                   highlightthickness=2, highlightbackground=COLORS["border"],
                                   highlightcolor=COLORS["accent"], bd=0)
        self.name_entry.grid(row=0, column=1, sticky="ew", pady=8, ipady=10)
        self.name_entry.insert(0, self.device_info.get("name", ""))

        create_section(main_frame, "⚡ Wake on LAN Settings", 1)
        self.mac_entry = create_field(main_frame, "MAC Address", 3, self.device_info.get("mac", ""))
        self.broadcast_entry = create_field(main_frame, "Broadcast IP", 4,
                                           self.device_info.get("broadcast", "192.168.1.255"))
        self.port_entry = create_field(main_frame, "Port", 5, self.device_info.get("port", "9"))

        create_section(main_frame, "🔌 Remote Shutdown Settings", 6)
        self.target_entry = create_field(main_frame, "Target IP/Host", 8, self.device_info.get("target", ""))
        self.user_entry = create_field(main_frame, "Username (PC\\User)", 9, self.device_info.get("user", ""))
        self.pass_entry = create_field(main_frame, "Password", 10, self.device_info.get("password", ""), show="●")

    def create_buttons(self):
        btn_frame = tk.Frame(self, bg=COLORS["bg_primary"])
        btn_frame.pack(fill="x", padx=37, pady=(10, 25))

        cancel_btn = tk.Button(btn_frame, text="Cancel", command=self.cancel,
                              bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                              font=("Segoe UI", 11, "bold"), relief="flat",
                              padx=40, pady=12, cursor="hand2", bd=0,
                              activebackground=COLORS["bg_card_hover"],
                              activeforeground=COLORS["text_primary"])
        cancel_btn.pack(side="right", padx=(15, 0))

        ok_btn = tk.Button(btn_frame, text="Save Device", command=self.ok,
                          bg=COLORS["accent"], fg=COLORS["text_primary"],
                          font=("Segoe UI", 11, "bold"), relief="flat",
                          padx=40, pady=12, cursor="hand2", bd=0,
                          activebackground=COLORS["accent_hover"],
                          activeforeground=COLORS["text_primary"])
        ok_btn.pack(side="right")

    def ok(self):
        self.result = {
            "name": self.name_entry.get().strip(),
            "mac": self.mac_entry.get().strip(),
            "broadcast": self.broadcast_entry.get().strip(),
            "port": self.port_entry.get().strip(),
            "target": self.target_entry.get().strip(),
            "user": self.user_entry.get().strip(),
            "password": self.pass_entry.get().strip()
        }
        if not self.result["name"] or not self.result["mac"] or not self.result["target"]:
            messagebox.showerror("Error", "Device Name, MAC Address, and Target IP are required.", parent=self)
            self.result = None
            return
        self.destroy()

    def cancel(self):
        self.result = None
        self.destroy()

def create_rounded_rect(canvas, x, y, width, height, radius, **kwargs):
    """Helper function to create perfect rounded rectangles"""
    points = [
        x + radius, y,
        x + width - radius, y,
        x + width, y,
        x + width, y + radius,
        x + width, y + height - radius,
        x + width, y + height,
        x + width - radius, y + height,
        x + radius, y + height,
        x, y + height,
        x, y + height - radius,
        x, y + radius,
        x, y
    ]
    return canvas.create_polygon(points, **kwargs, smooth=True)

class AddDeviceCard(tk.Canvas):
    """Special card for adding new devices"""
    def __init__(self, parent, app_controller, **kwargs):
        super().__init__(parent, width=280, height=200, highlightthickness=0,
                        bg=COLORS["bg_primary"], **kwargs)
        self.app = app_controller
        self.is_hover = False

        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)
        self.bind("<Button-1>", lambda e: self.app.add_device())

        self.draw_card()

    def draw_card(self):
        self.delete("all")
        width = 280
        height = 200
        radius = 12

        # Dashed border color
        border_color = COLORS["accent"] if self.is_hover else COLORS["border"]
        bg = COLORS["bg_card_hover"] if self.is_hover else COLORS["bg_card"]

        # Background
        create_rounded_rect(self, 0, 0, width, height, radius, fill=bg, outline="")

        # Dashed border effect
        dash_length = 10
        gap_length = 5
        # Top border
        for i in range(0, width, dash_length + gap_length):
            self.create_line(i, 0, min(i + dash_length, width), 0, fill=border_color, width=2)
        # Bottom border
        for i in range(0, width, dash_length + gap_length):
            self.create_line(i, height, min(i + dash_length, width), height, fill=border_color, width=2)
        # Left border
        for i in range(0, height, dash_length + gap_length):
            self.create_line(0, i, 0, min(i + dash_length, height), fill=border_color, width=2)
        # Right border
        for i in range(0, height, dash_length + gap_length):
            self.create_line(width, i, width, min(i + dash_length, height), fill=border_color, width=2)

        # Plus icon
        icon_size = 50
        center_x, center_y = width // 2, height // 2 - 20
        icon_color = COLORS["accent"] if self.is_hover else COLORS["text_secondary"]

        # Vertical line
        self.create_rectangle(center_x - 3, center_y - icon_size // 2,
                            center_x + 3, center_y + icon_size // 2,
                            fill=icon_color, outline="")
        # Horizontal line
        self.create_rectangle(center_x - icon_size // 2, center_y - 3,
                            center_x + icon_size // 2, center_y + 3,
                            fill=icon_color, outline="")

        # Text
        text_color = COLORS["accent"] if self.is_hover else COLORS["text_secondary"]
        self.create_text(width // 2, height // 2 + 40, text="Add New Device",
                        fill=text_color, font=("Segoe UI", 12, "bold"))

    def on_enter(self, event):
        self.is_hover = True
        self.config(cursor="hand2")
        self.draw_card()

    def on_leave(self, event):
        self.is_hover = False
        self.config(cursor="")
        self.draw_card()

class DeviceCard(tk.Canvas):
    """Modern device card with gradient, shadows and hover effects"""
    def __init__(self, parent, device_info, app_controller, **kwargs):
        super().__init__(parent, width=280, height=200, highlightthickness=0,
                        bg=COLORS["bg_primary"], **kwargs)
        self.device_info = device_info
        self.app = app_controller
        self.is_hover = False
        self.is_selected = False
        self.status_color = COLORS["text_secondary"]
        self.status_text = "Checking..."

        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)
        self.bind("<Button-1>", lambda e: self.app.select_card(self.device_info["name"]))

        self.draw_card()

    def draw_card(self):
        self.delete("all")
        width = 280
        height = 200
        radius = 12

        # Selected cards get a special background
        if self.is_selected:
            bg = COLORS["bg_card_hover"]
        elif self.is_hover:
            bg = COLORS["bg_card_hover"]
        else:
            bg = COLORS["bg_card"]

        # Shadow effect
        shadow_offset = 3
        create_rounded_rect(self, shadow_offset, shadow_offset, width, height, radius,
                          fill=COLORS["shadow"], outline="")

        # Main card background
        create_rounded_rect(self, 0, 0, width, height, radius, fill=bg, outline="")

        # Accent border for selected - thick and bright
        if self.is_selected:
            # Draw border lines instead of using create_rounded_rect with outline
            border_width = 4
            # Top
            self.create_line(radius, 0, width-radius, 0, fill=COLORS["accent"], width=border_width)
            # Bottom
            self.create_line(radius, height, width-radius, height, fill=COLORS["accent"], width=border_width)
            # Left
            self.create_line(0, radius, 0, height-radius, fill=COLORS["accent"], width=border_width)
            # Right
            self.create_line(width, radius, width, height-radius, fill=COLORS["accent"], width=border_width)

            # Corners
            self.create_arc(0, 0, radius*2, radius*2, start=90, extent=90,
                          outline=COLORS["accent"], width=border_width, style="arc")
            self.create_arc(width-radius*2, 0, width, radius*2, start=0, extent=90,
                          outline=COLORS["accent"], width=border_width, style="arc")
            self.create_arc(0, height-radius*2, radius*2, height, start=180, extent=90,
                          outline=COLORS["accent"], width=border_width, style="arc")
            self.create_arc(width-radius*2, height-radius*2, width, height, start=270, extent=90,
                          outline=COLORS["accent"], width=border_width, style="arc")

        # Device name
        self.create_text(20, 25, text=self.device_info["name"], fill=COLORS["text_primary"],
                        font=("Segoe UI", 14, "bold"), anchor="w")

        # Edit and Delete buttons in top-right corner
        self.create_icon_button(width - 70, 15, "✏️", self.edit_device, "edit_btn")
        self.create_icon_button(width - 35, 15, "🗑️", self.delete_device, "delete_btn")

        # IP address
        self.create_text(20, 50, text=f"📍 {self.device_info['target']}",
                        fill=COLORS["text_secondary"], font=("Segoe UI", 9), anchor="w")

        # Status indicator
        status_y = 80
        # Glowing status dot effect (using darker shades instead of alpha)
        glow_colors = {
            COLORS["success"]: ["#0a5f47", "#0d7559"],
            COLORS["danger"]: ["#7a1f1f", "#a02929"],
            COLORS["warning"]: ["#7a4e05", "#a36607"],
        }
        if self.status_color in glow_colors:
            for i, glow_color in enumerate(glow_colors[self.status_color], start=1):
                offset = (3-i)
                self.create_oval(18-offset, status_y-offset, 30+offset, status_y+12+offset,
                               fill=glow_color, outline="")
        self.create_oval(18, status_y, 30, status_y+12, fill=self.status_color, outline="")

        self.create_text(40, status_y+6, text=self.status_text, fill=COLORS["text_secondary"],
                        font=("Segoe UI", 9), anchor="w")

        # Buttons - Shutdown on left, Wake on right
        self.create_button(20, 120, 110, "🔌 Shutdown", COLORS["danger"],
                          lambda: self.app.shutdown_device(self.device_info))
        self.create_button(150, 120, 110, "⚡ Wake", COLORS["success"],
                          lambda: self.app.wake_device(self.device_info))

    def create_icon_button(self, x, y, icon, command, tag_name):
        """Create a small icon button without background"""
        size = 24

        # Icon text only, no background
        self.create_text(x + size/2, y + size/2, text=icon,
                        font=("Segoe UI", 14), tags=tag_name,
                        fill=COLORS["text_primary"])

        def button_click(e):
            command()
            return "break"  # Stop event propagation

        def on_enter(e):
            # Change to accent color on hover
            for item in self.find_withtag(tag_name):
                if self.type(item) == "text":
                    self.itemconfig(item, fill=COLORS["accent"])
            self.config(cursor="hand2")

        def on_leave(e):
            # Return to white
            for item in self.find_withtag(tag_name):
                if self.type(item) == "text":
                    self.itemconfig(item, fill=COLORS["text_primary"])
            self.config(cursor="")

        self.tag_bind(tag_name, "<Button-1>", button_click)
        self.tag_bind(tag_name, "<Enter>", on_enter)
        self.tag_bind(tag_name, "<Leave>", on_leave)

    def create_button(self, x, y, width, text, color, command):
        btn_height = 38
        radius = 8

        # Create unique tag using text to ensure uniqueness
        tag = f"button_{text.replace(' ', '_')}"

        # Rounded rectangle button using helper
        points = [
            x + radius, y,
            x + width - radius, y,
            x + width, y,
            x + width, y + radius,
            x + width, y + btn_height - radius,
            x + width, y + btn_height,
            x + width - radius, y + btn_height,
            x + radius, y + btn_height,
            x, y + btn_height,
            x, y + btn_height - radius,
            x, y + radius,
            x, y
        ]
        self.create_polygon(points, fill=color, outline="", smooth=True, tags=tag)

        self.create_text(x+width/2, y+btn_height/2, text=text, fill="white",
                        font=("Segoe UI", 9, "bold"), tags=tag)

        def button_click(e):
            command()
            return "break"  # Stop event propagation

        self.tag_bind(tag, "<Button-1>", button_click)
        self.tag_bind(tag, "<Enter>", lambda e: self.config(cursor="hand2"))
        self.tag_bind(tag, "<Leave>", lambda e: self.config(cursor=""))

    def edit_device(self):
        """Edit this specific device"""
        self.app.select_card(self.device_info["name"])
        self.app.edit_device()

    def delete_device(self):
        """Delete this specific device"""
        self.app.select_card(self.device_info["name"])
        self.app.delete_device()

    def set_status(self, status):
        self.status_text = status
        color_map = {
            "Online": COLORS["success"],
            "Offline": COLORS["danger"],
            "Pinging...": COLORS["warning"]
        }
        self.status_color = color_map.get(status, COLORS["text_secondary"])
        self.draw_card()

    def set_selected(self, selected):
        self.is_selected = selected
        self.draw_card()

    def on_enter(self, event):
        self.is_hover = True
        self.config(cursor="hand2")
        self.draw_card()

    def on_leave(self, event):
        self.is_hover = False
        self.config(cursor="")
        self.draw_card()

class FleetManagerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PC Fleet Manager")

        # Set fullscreen mode
        self.root.state('zoomed')  # Windows fullscreen (maximized)
        # Alternative: self.root.attributes('-fullscreen', True)  # True fullscreen

        self.root.minsize(800, 600)
        self.root.configure(bg=COLORS["bg_primary"])

        # Enable dark title bar on Windows 10/11
        try:
            import ctypes
            DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(value), ctypes.sizeof(value))
        except:
            pass  # Dark mode not available

        self.devices = self.load_devices()
        self.device_cards = {}
        self.status_queue = queue.Queue()
        self.selected_device_name = None

        self.create_widgets()
        self.rebuild_device_grid()
        self.process_status_queue()
        self.schedule_status_checks()

    def load_devices(self):
        try:
            if os.path.exists(DEVICES_FILE):
                with open(DEVICES_FILE, 'r') as f:
                    return json.load(f)
        except (IOError, json.JSONDecodeError) as e:
            messagebox.showerror("Error Loading Devices", f"Could not read devices.json.\nError: {e}")
        return []

    def save_devices(self):
        try:
            with open(DEVICES_FILE, 'w') as f:
                json.dump(self.devices, f, indent=4)
        except IOError as e:
            self.update_status_bar(f"Error saving devices: {e}", is_error=True)

    def create_widgets(self):
        # Header with matching background
        header = tk.Frame(self.root, bg=COLORS["bg_card"], height=80)
        header.pack(fill="x", pady=(0, 0))
        header.pack_propagate(False)

        title_label = tk.Label(header, text="🖥️ PC Fleet Manager",
                              bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                              font=("Segoe UI", 20, "bold"))
        title_label.pack(side="left", padx=30, pady=20)

        subtitle = tk.Label(header, text=f"{len(self.devices)} devices connected",
                           bg=COLORS["bg_card"], fg=COLORS["text_secondary"],
                           font=("Segoe UI", 10))
        subtitle.pack(side="left", padx=(0, 20), pady=20)

        # Control buttons in header
        btn_frame = tk.Frame(header, bg=COLORS["bg_card"])
        btn_frame.pack(side="right", padx=30, pady=20)

        # Subtle separator line
        separator = tk.Frame(self.root, bg=COLORS["border"], height=1)
        separator.pack(fill="x")

        refresh_btn = tk.Button(btn_frame, text="🔄 Refresh", command=self.check_all_statuses,
                               bg=COLORS["accent"], fg=COLORS["text_primary"],
                               font=("Segoe UI", 10, "bold"), relief="flat",
                               padx=20, pady=8, cursor="hand2",
                               activebackground=COLORS["accent_hover"],
                               activeforeground=COLORS["text_primary"])
        refresh_btn.pack(side="right", padx=(10, 0))

        # Main content area with scrollbar
        content_frame = tk.Frame(self.root, bg=COLORS["bg_primary"])
        content_frame.pack(expand=True, fill="both", padx=20, pady=20)

        canvas = tk.Canvas(content_frame, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = tk.Scrollbar(content_frame, orient="vertical", command=canvas.yview,
                                bg=COLORS["bg_secondary"], troughcolor=COLORS["bg_primary"])

        self.grid_frame = tk.Frame(canvas, bg=COLORS["bg_primary"])
        self.grid_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))

        canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Modern status bar
        status_frame = tk.Frame(self.root, bg=COLORS["bg_secondary"], height=40)
        status_frame.pack(side="bottom", fill="x")
        status_frame.pack_propagate(False)

        self.status_bar = tk.Label(status_frame, text="✓ Ready",
                                   bg=COLORS["bg_secondary"], fg=COLORS["text_secondary"],
                                   anchor="w", padx=30, font=("Segoe UI", 9))
        self.status_bar.pack(fill="both", expand=True)

    def rebuild_device_grid(self):
        for widget in self.grid_frame.winfo_children():
            widget.destroy()
        self.device_cards.clear()

        cols = 3
        # Add existing device cards
        for i, device in enumerate(self.devices):
            row, col = divmod(i, cols)
            card = DeviceCard(self.grid_frame, device, self)
            card.grid(row=row, column=col, padx=10, pady=10, sticky="nsew")
            self.device_cards[device["target"]] = card

        # Add "Add Device" card at the end
        total_items = len(self.devices)
        row, col = divmod(total_items, cols)
        add_card = AddDeviceCard(self.grid_frame, self)
        add_card.grid(row=row, column=col, padx=10, pady=10, sticky="nsew")

        # Configure grid weights
        for i in range(cols):
            self.grid_frame.grid_columnconfigure(i, weight=1)

        self.check_all_statuses()
        self.select_card(None)

    def select_card(self, device_name):
        self.selected_device_name = device_name
        for device in self.devices:
            card = self.device_cards.get(device["target"])
            if card:
                card.set_selected(device["name"] == self.selected_device_name)

    def add_device(self):
        dialog = DeviceDialog(self.root, "Add New Device")
        if dialog.result:
            self.devices.append(dialog.result)
            self.save_devices()
            self.rebuild_device_grid()
            self.update_status_bar(f"✓ Device '{dialog.result['name']}' added successfully")

    def edit_device(self):
        if not self.selected_device_name:
            messagebox.showinfo("Info", "Please select a device to edit.")
            return
        device_to_edit = next((d for d in self.devices if d["name"] == self.selected_device_name), None)
        if device_to_edit:
            dialog = DeviceDialog(self.root, "Edit Device", device_info=device_to_edit)
            if dialog.result:
                device_to_edit.update(dialog.result)
                self.save_devices()
                self.rebuild_device_grid()
                self.update_status_bar(f"✓ Device '{dialog.result['name']}' updated")

    def delete_device(self):
        if not self.selected_device_name:
            messagebox.showinfo("Info", "Please select a device to delete.")
            return
        if messagebox.askyesno("Confirm Delete",
                              f"Are you sure you want to delete '{self.selected_device_name}'?"):
            self.devices = [d for d in self.devices if d["name"] != self.selected_device_name]
            self.save_devices()
            self.rebuild_device_grid()
            self.update_status_bar(f"✓ Device deleted")

    def check_all_statuses(self):
        for device in self.devices:
            card = self.device_cards.get(device["target"])
            if card:
                card.set_status("Pinging...")
            threading.Thread(target=self.ping_thread, args=(device["target"],), daemon=True).start()

    def ping_thread(self, target_ip):
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        command = ['ping', param, '1', '-w', '1000', target_ip]
        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            result = subprocess.run(command, capture_output=True, text=True, check=False, startupinfo=startupinfo)
            status = "Online" if result.returncode == 0 else "Offline"
            self.status_queue.put((target_ip, status))
        except Exception:
            self.status_queue.put((target_ip, "Offline"))

    def process_status_queue(self):
        try:
            while not self.status_queue.empty():
                target_ip, status = self.status_queue.get_nowait()
                if card := self.device_cards.get(target_ip):
                    card.set_status(status)
        finally:
            self.root.after(200, self.process_status_queue)

    def schedule_status_checks(self):
        self.check_all_statuses()
        self.root.after(30000, self.schedule_status_checks)

    def wake_device(self, device):
        script = f"{POWERSHELL_WAKE_SCRIPT}\nSend-WOL -mac '{device['mac']}' -broadcast '{device['broadcast']}' -port {device['port']}"
        command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script]
        self.run_command(command, f"⚡ Waking up {device['name']}...")

    def shutdown_device(self, device):
        psshutdown = os.path.join(SCRIPT_DIR, "psshutdown.exe")
        if not os.path.exists(psshutdown):
            self.update_status_bar("❌ Error: psshutdown.exe not found.", True)
            return
        ps_cmd = f'& "{psshutdown}" \\\\{device["target"]} -u "{device["user"]}" -p "{device["password"]}" -k -f -accepteula'
        command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd]
        self.run_command(command, f"🔌 Shutting down {device['name']}...")

    def run_command(self, command, initial_status):
        self.update_status_bar(initial_status)
        threading.Thread(target=self._execute_command_thread, args=(command,), daemon=True).start()

    def _execute_command_thread(self, command):
        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            result = subprocess.run(command, capture_output=True, text=True, check=False,
                                  encoding='utf-8', startupinfo=startupinfo)
            output = (result.stdout or result.stderr).strip()
            is_error = result.returncode != 0
            self.root.after(0, lambda: self.update_status_bar(output or "✓ Command sent.", is_error))
        except Exception as e:
            self.root.after(0, lambda: self.update_status_bar(f"❌ Execution failed: {e}", is_error=True))

    def update_status_bar(self, message, is_error=False):
        clean_msg = message.replace('PsShutdown v2.6 - Shutdown, logoff and power manage local and remote systems\nCopyright (C) 1999-2023 Mark Russinovich\nSysinternals - www.sysinternals.com', '').strip()
        self.status_bar.config(text=clean_msg, fg=COLORS["danger"] if is_error else COLORS["text_secondary"])

if __name__ == "__main__":
    root = tk.Tk()
    app = FleetManagerApp(root)
    root.mainloop()
