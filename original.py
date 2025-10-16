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

class DeviceDialog(simpledialog.Dialog):
    # This class remains identical
    def __init__(self, parent, title="Device Configuration", device_info=None):
        self.device_info = device_info if device_info else {}
        super().__init__(parent, title)
    def body(self, master):
        self.resizable(False, False)
        tk.Label(master, text="Device Name:").grid(row=0, sticky="w", padx=5, pady=2)
        self.name_entry = tk.Entry(master, width=40)
        self.name_entry.grid(row=0, column=1, padx=5, pady=2)
        self.name_entry.insert(0, self.device_info.get("name", ""))
        tk.Label(master, text="--- Wake on LAN Settings ---").grid(row=1, columnspan=2, pady=(10, 2))
        tk.Label(master, text="MAC Address:").grid(row=2, sticky="w", padx=5, pady=2)
        self.mac_entry = tk.Entry(master, width=40)
        self.mac_entry.grid(row=2, column=1, padx=5, pady=2)
        self.mac_entry.insert(0, self.device_info.get("mac", ""))
        tk.Label(master, text="Broadcast IP:").grid(row=3, sticky="w", padx=5, pady=2)
        self.broadcast_entry = tk.Entry(master, width=40)
        self.broadcast_entry.grid(row=3, column=1, padx=5, pady=2)
        self.broadcast_entry.insert(0, self.device_info.get("broadcast", "192.168.1.255"))
        tk.Label(master, text="Port:").grid(row=4, sticky="w", padx=5, pady=2)
        self.port_entry = tk.Entry(master, width=40)
        self.port_entry.grid(row=4, column=1, padx=5, pady=2)
        self.port_entry.insert(0, self.device_info.get("port", "9"))
        tk.Label(master, text="--- Remote Shutdown Settings ---").grid(row=5, columnspan=2, pady=(10, 2))
        tk.Label(master, text="Target IP/Host:").grid(row=6, sticky="w", padx=5, pady=2)
        self.target_entry = tk.Entry(master, width=40)
        self.target_entry.grid(row=6, column=1, padx=5, pady=2)
        self.target_entry.insert(0, self.device_info.get("target", ""))
        tk.Label(master, text="Username (PC\\User):").grid(row=7, sticky="w", padx=5, pady=2)
        self.user_entry = tk.Entry(master, width=40)
        self.user_entry.grid(row=7, column=1, padx=5, pady=2)
        self.user_entry.insert(0, self.device_info.get("user", ""))
        tk.Label(master, text="Password:").grid(row=8, sticky="w", padx=5, pady=2)
        self.pass_entry = tk.Entry(master, width=40, show="*")
        self.pass_entry.grid(row=8, column=1, padx=5, pady=2)
        self.pass_entry.insert(0, self.device_info.get("password", ""))
        return self.name_entry
    def apply(self):
        self.result = {"name": self.name_entry.get().strip(), "mac": self.mac_entry.get().strip(), "broadcast": self.broadcast_entry.get().strip(), "port": self.port_entry.get().strip(), "target": self.target_entry.get().strip(), "user": self.user_entry.get().strip(), "password": self.pass_entry.get().strip()}
        if not self.result["name"] or not self.result["mac"] or not self.result["target"]:
             messagebox.showerror("Error", "Device Name, MAC Address, and Target IP are required.", parent=self)
             self.result = None

class DeviceCard(ttk.Frame):
    # This class remains identical
    def __init__(self, parent, device_info, app_controller, **kwargs):
        super().__init__(parent, relief="solid", borderwidth=1, padding=10, **kwargs)
        self.device_info = device_info
        self.app = app_controller
        self.name_label = ttk.Label(self, text=self.device_info["name"], font=("Segoe UI", 12, "bold"))
        self.name_label.pack(pady=(0, 5))
        status_frame = ttk.Frame(self); status_frame.pack(pady=5, fill="x")
        self.status_canvas = tk.Canvas(status_frame, width=12, height=12, highlightthickness=0)
        self.status_led = self.status_canvas.create_oval(2, 2, 12, 12, fill="grey", outline="grey")
        self.status_canvas.pack(side="left", padx=(0, 5))
        self.status_label = ttk.Label(status_frame, text="Checking...", font=("Segoe UI", 9))
        self.status_label.pack(side="left")
        btn_frame = ttk.Frame(self); btn_frame.pack(pady=(10, 0), fill="x")
        ttk.Button(btn_frame, text="Wake Up", command=self.wake_device).pack(side="left", expand=True, fill="x", padx=(0, 2))
        ttk.Button(btn_frame, text="Shutdown", command=self.shutdown_device).pack(side="left", expand=True, fill="x", padx=(2, 0))
    def set_status(self, status):
        color = {"Online": "#4CAF50", "Offline": "#F44336", "Pinging...": "#FFC107"}.get(status, "grey")
        self.status_canvas.itemconfig(self.status_led, fill=color, outline=color)
        self.status_label.config(text=status)
    def wake_device(self): self.app.wake_device(self.device_info)
    def shutdown_device(self): self.app.shutdown_device(self.device_info)

class FleetManagerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PC Status Dashboard")
        self.root.geometry("700x550"); self.root.minsize(400, 300)
        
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
                with open(DEVICES_FILE, 'r') as f: return json.load(f)
        except (IOError, json.JSONDecodeError) as e:
            messagebox.showerror("Error Loading Devices", f"Could not read devices.json.\nError: {e}")
        return []

    def save_devices(self):
        try:
            with open(DEVICES_FILE, 'w') as f: json.dump(self.devices, f, indent=4)
        except IOError as e: self.update_status_bar(f"Error saving devices: {e}", is_error=True)
    
    # UI and other methods remain the same as the optimized version
    def create_widgets(self):
        control_frame = ttk.Frame(self.root, padding=(10, 10, 10, 0)); control_frame.pack(fill="x")
        ttk.Button(control_frame, text="Add Device", command=self.add_device).pack(side="left")
        ttk.Button(control_frame, text="Edit Selected", command=self.edit_device).pack(side="left", padx=5)
        ttk.Button(control_frame, text="Delete Selected", command=self.delete_device).pack(side="left")
        ttk.Button(control_frame, text="Refresh All", command=self.check_all_statuses).pack(side="right")
        canvas_frame = ttk.Frame(self.root, padding=10); canvas_frame.pack(expand=True, fill="both")
        canvas = tk.Canvas(canvas_frame); scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical", command=canvas.yview)
        self.grid_frame = ttk.Frame(canvas)
        self.grid_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True); scrollbar.pack(side="right", fill="y")
        self.status_bar = tk.Label(self.root, text="Ready.", bd=1, relief="sunken", anchor="w", padx=10)
        self.status_bar.pack(side="bottom", fill="x")
    def rebuild_device_grid(self):
        for widget in self.grid_frame.winfo_children(): widget.destroy()
        self.device_cards.clear()
        cols = 3
        for i, device in enumerate(self.devices):
            row, col = divmod(i, cols)
            card = DeviceCard(self.grid_frame, device, self)
            card.grid(row=row, column=col, padx=5, pady=5, sticky="nsew")
            self.grid_frame.grid_columnconfigure(col, weight=1)
            self.device_cards[device["target"]] = card
            for child in card.winfo_children():
                child.bind("<Button-1>", lambda e, name=device["name"]: self.select_card(name))
            card.bind("<Button-1>", lambda e, name=device["name"]: self.select_card(name))
        self.check_all_statuses(); self.select_card(None)
    def select_card(self, device_name):
        self.selected_device_name = device_name
        for device in self.devices:
            card = self.device_cards.get(device["target"])
            if card: card.config(style="Selected.TFrame" if device["name"] == self.selected_device_name else "TFrame")
    def add_device(self):
        dialog = DeviceDialog(self.root, "Add New Device")
        if dialog.result: self.devices.append(dialog.result); self.save_devices(); self.rebuild_device_grid()
    def edit_device(self):
        if not self.selected_device_name: messagebox.showinfo("Info", "Please select a device to edit."); return
        device_to_edit = next((d for d in self.devices if d["name"] == self.selected_device_name), None)
        if device_to_edit:
            dialog = DeviceDialog(self.root, "Edit Device", device_info=device_to_edit)
            if dialog.result: device_to_edit.update(dialog.result); self.save_devices(); self.rebuild_device_grid()
    def delete_device(self):
        if not self.selected_device_name: messagebox.showinfo("Info", "Please select a device to delete."); return
        if messagebox.askyesno("Confirm", f"Are you sure you want to delete '{self.selected_device_name}'?"):
            self.devices = [d for d in self.devices if d["name"] != self.selected_device_name]
            self.save_devices(); self.rebuild_device_grid()

    def check_all_statuses(self):
        for device in self.devices:
            card = self.device_cards.get(device["target"]); 
            if card: card.set_status("Pinging...")
            threading.Thread(target=self.ping_thread, args=(device["target"],), daemon=True).start()

    def ping_thread(self, target_ip):
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        command = ['ping', param, '1', '-w', '1000', target_ip]
        try:
            startupinfo = subprocess.STARTUPINFO(); startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            result = subprocess.run(command, capture_output=True, text=True, check=False, startupinfo=startupinfo)
            status = "Online" if result.returncode == 0 else "Offline"
            self.status_queue.put((target_ip, status))
        except Exception: self.status_queue.put((target_ip, "Offline"))

    def process_status_queue(self):
        try:
            while not self.status_queue.empty():
                target_ip, status = self.status_queue.get_nowait()
                if card := self.device_cards.get(target_ip): card.set_status(status)
        finally: self.root.after(200, self.process_status_queue)

    def schedule_status_checks(self):
        self.check_all_statuses(); self.root.after(30000, self.schedule_status_checks)

    def wake_device(self, device):
        script = f"{POWERSHELL_WAKE_SCRIPT}\nSend-WOL -mac '{device['mac']}' -broadcast '{device['broadcast']}' -port {device['port']}"
        command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script]
        self.run_command(command, f"Waking up {device['name']}...")

    def shutdown_device(self, device):
        # --- This now looks for psshutdown.exe in the same folder as the script ---
        psshutdown = os.path.join(SCRIPT_DIR, "psshutdown.exe")
        if not os.path.exists(psshutdown): self.update_status_bar("Error: psshutdown.exe not found.", True); return
        ps_cmd = f'& "{psshutdown}" \\\\{device["target"]} -u "{device["user"]}" -p "{device["password"]}" -k -f -accepteula'
        command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd]
        self.run_command(command, f"Shutting down {device['name']}...")

    def run_command(self, command, initial_status):
        self.update_status_bar(initial_status)
        threading.Thread(target=self._execute_command_thread, args=(command,), daemon=True).start()

    def _execute_command_thread(self, command):
        try:
            startupinfo = subprocess.STARTUPINFO(); startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            result = subprocess.run(command, capture_output=True, text=True, check=False, encoding='utf-8', startupinfo=startupinfo)
            output = (result.stdout or result.stderr).strip(); is_error = result.returncode != 0
            self.root.after(0, lambda: self.update_status_bar(output or "Command sent.", is_error))
        except Exception as e:
            self.root.after(0, lambda: self.update_status_bar(f"Execution failed: {e}", is_error=True))

    def update_status_bar(self, message, is_error=False):
        clean_msg = message.replace('PsShutdown v2.6 - Shutdown, logoff and power manage local and remote systems\nCopyright (C) 1999-2023 Mark Russinovich\nSysinternals - www.sysinternals.com', '').strip()
        self.status_bar.config(text=clean_msg, fg="#C70039" if is_error else "black")

if __name__ == "__main__":
    root = tk.Tk()
    style = ttk.Style(root); style.configure("Selected.TFrame", background="#007ACC")
    app = FleetManagerApp(root)
    root.mainloop()

