#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Minecraft Launcher Offline v3.1 - Python + Tkinter
Corregido: progreso de assets cada 10 en vez de 500, timeout mas corto.
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import urllib.request
import urllib.error
import json
import os
import sys
import subprocess
import threading
import platform
import zipfile
import shutil
import hashlib
import time
from pathlib import Path
from datetime import datetime

# ============================================================
# CONFIGURACION
# ============================================================
LAUNCHER_DIR = Path.home() / ".mc_launcher_py"
MINECRAFT_DIR = LAUNCHER_DIR / ".minecraft"
VERSIONS_DIR = MINECRAFT_DIR / "versions"
LIBS_DIR = MINECRAFT_DIR / "libraries"
ASSETS_DIR = MINECRAFT_DIR / "assets"
NATIVES_DIR = LAUNCHER_DIR / "natives"
MODS_DIR = MINECRAFT_DIR / "mods"
LOG_FILE = LAUNCHER_DIR / "launcher.log"

MOJANG_VERSIONS_URL = "https://piston-meta.mojang.com/mc/game/version_manifest.json"
MOJANG_RESOURCES = "https://resources.download.minecraft.net"
FABRIC_MAVEN = "https://meta.fabricmc.net"

# ============================================================
# UTILIDADES
# ============================================================
def ensure_dir(path: Path):
    path.mkdir(parents=True, exist_ok=True)

def download_file(url: str, dest: Path, progress_callback=None, chunk_size=8192, timeout=60):
    ensure_dir(dest.parent)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MCLauncher/3.2"})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            total = int(response.headers.get("Content-Length", 0))
            downloaded = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if progress_callback and total > 0:
                        progress_callback(downloaded, total)
        return True
    except Exception as e:
        print(f"ERROR descargando {url}: {e}")
        return False

def download_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "MCLauncher/3.2"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))

def generate_offline_uuid(username: str) -> str:
    data = ("OfflinePlayer:" + username).encode("utf-8")
    md5 = hashlib.md5(data).digest()
    md5 = bytearray(md5)
    md5[6] = (md5[6] & 0x0f) | 0x30
    md5[8] = (md5[8] & 0x3f) | 0x80
    uuid_hex = md5.hex()
    return f"{uuid_hex[:8]}-{uuid_hex[8:12]}-{uuid_hex[12:16]}-{uuid_hex[16:20]}-{uuid_hex[20:32]}"

def find_java():
    java_cmd = "java"
    if platform.system().lower() == "windows":
        common_paths = [
            r"C:\Program Files\Java",
            r"C:\Program Files\Eclipse Adoptium",
            r"C:\Program Files\BellSoft",
            r"C:\Program Files\Amazon Corretto",
            r"C:\Program Files\Microsoft",
            r"C:\Program Files (x86)\Java",
        ]
        for base in common_paths:
            if os.path.exists(base):
                for root, dirs, files in os.walk(base):
                    if "java.exe" in files:
                        return os.path.join(root, "java.exe")
    else:
        try:
            result = subprocess.run(["which", "java"], capture_output=True, text=True)
            if result.returncode == 0:
                return result.stdout.strip()
        except:
            pass
    return java_cmd

def get_java_version(java_path: str) -> str:
    try:
        result = subprocess.run([java_path, "-version"], capture_output=True, text=True)
        output = result.stderr or result.stdout
        return output.split("\n")[0]
    except Exception as e:
        return f"Error: {e}"

def open_folder(path: Path):
    if platform.system().lower() == "windows":
        os.startfile(str(path))
    elif platform.system().lower() == "darwin":
        subprocess.run(["open", str(path)])
    else:
        subprocess.run(["xdg-open", str(path)])

# ============================================================
# LOGGING
# ============================================================
class Logger:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        ensure_dir(file_path.parent)
        with open(file_path, "a", encoding="utf-8") as f:
            f.write("\n" + "="*60 + "\n")
            f.write(f"[{datetime.now()}] Launcher v3.2 iniciado\n")
            f.write("="*60 + "\n")

    def write(self, msg: str):
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
        with open(self.file_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line)

logger = Logger(LOG_FILE)

# ============================================================
# FORGE / FABRIC UTILS
# ============================================================
class ModloaderManager:
    def __init__(self, app):
        self.app = app

    def get_forge_versions(self, mc_version: str) -> list:
        try:
            url = "https://files.minecraftforge.net/net/minecraftforge/forge/maven-metadata.json"
            data = download_json(url)
            versions = []
            for full_version in data.get("versioning", {}).get("versions", []):
                if full_version.startswith(mc_version + "-"):
                    versions.append(full_version)
            return versions[:10]
        except Exception as e:
            logger.write(f"Error obteniendo versiones Forge: {e}")
            return []

    def get_fabric_versions(self, mc_version: str) -> list:
        try:
            url = f"{FABRIC_MAVEN}/v2/versions/loader/{mc_version}"
            data = download_json(url)
            versions = [v["loader"]["version"] for v in data[:10]]
            return versions
        except Exception as e:
            logger.write(f"Error obteniendo versiones Fabric: {e}")
            return []

    def install_forge(self, mc_version: str, forge_version: str = None) -> bool:
        if not forge_version:
            versions = self.get_forge_versions(mc_version)
            if not versions:
                raise RuntimeError(f"No se encontraron versiones de Forge para {mc_version}")
            forge_version = versions[0]

        self.app.log(f"Instalando Forge {forge_version}...")
        forge_dir = VERSIONS_DIR / forge_version

        if (forge_dir / f"{forge_version}.json").exists():
            self.app.log(f"Forge {forge_version} ya instalado")
            return True

        installer_url = f"https://maven.minecraftforge.net/net/minecraftforge/forge/{forge_version}/forge-{forge_version}-installer.jar"
        installer_path = LAUNCHER_DIR / "forge-installer.jar"

        self.app.set_status("Descargando installer de Forge...")
        if not download_file(installer_url, installer_path):
            raise RuntimeError("No se pudo descargar el installer de Forge")

        self.app.set_status("Ejecutando installer de Forge...")
        cmd = [self.app.java_path, "-jar", str(installer_path), "--installClient", str(MINECRAFT_DIR)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            logger.write(f"Forge installer error: {result.stderr}")
            raise RuntimeError(f"El installer de Forge fallo: {result.stderr[:200]}")

        installer_path.unlink(missing_ok=True)
        self.app.log(f"Forge {forge_version} instalado correctamente")
        return True

    def install_fabric(self, mc_version: str, loader_version: str = None) -> bool:
        if not loader_version:
            versions = self.get_fabric_versions(mc_version)
            if not versions:
                raise RuntimeError(f"No se encontraron versiones de Fabric para {mc_version}")
            loader_version = versions[0]

        fabric_version_id = f"fabric-loader-{loader_version}-{mc_version}"
        fabric_dir = VERSIONS_DIR / fabric_version_id

        if (fabric_dir / f"{fabric_version_id}.json").exists():
            self.app.log(f"Fabric {loader_version} ya instalado")
            return True

        self.app.log(f"Instalando Fabric {loader_version} para {mc_version}...")

        profile_url = f"{FABRIC_MAVEN}/v2/versions/loader/{mc_version}/{loader_version}/profile/json"
        profile_path = fabric_dir / f"{fabric_version_id}.json"
        ensure_dir(fabric_dir)

        self.app.set_status("Descargando perfil de Fabric...")
        if not download_file(profile_url, profile_path):
            raise RuntimeError("No se pudo descargar el perfil de Fabric")

        with open(profile_path, "r", encoding="utf-8") as f:
            profile_data = json.load(f)

        libs = profile_data.get("libraries", [])
        self.app.log(f"Descargando {len(libs)} librerias de Fabric...")
        for lib in libs:
            artifact = lib.get("downloads", {}).get("artifact")
            if artifact:
                lib_path = LIBS_DIR / artifact["path"]
                if not lib_path.exists():
                    download_file(artifact["url"], lib_path)

        self.app.log(f"Fabric {loader_version} instalado correctamente")
        return True

    def get_forge_profile_name(self, mc_version: str) -> str:
        try:
            versions = self.get_forge_versions(mc_version)
            if versions:
                return versions[0]
        except:
            pass
        return None

    def get_fabric_profile_name(self, mc_version: str) -> str:
        try:
            versions = self.get_fabric_versions(mc_version)
            if versions:
                return f"fabric-loader-{versions[0]}-{mc_version}"
        except:
            pass
        return None

# ============================================================
# CLASE PRINCIPAL
# ============================================================
class MinecraftLauncherApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Minecraft Launcher Python v3.2")
        self.root.geometry("750x640")
        self.root.configure(bg="#1e1e2e")
        self.root.resizable(False, False)

        self.versions = []
        self.latest_release = ""
        self.latest_snapshot = ""
        self.java_path = find_java()
        self.modloader_mgr = ModloaderManager(self)
        self.cancel_download = False

        self.setup_ui()
        self.check_java()
        self.load_versions()

    def setup_ui(self):
        main = tk.Frame(self.root, bg="#1e1e2e", padx=20, pady=15)
        main.pack(fill=tk.BOTH, expand=True)

        title = tk.Label(main, text="MINECRAFT LAUNCHER v3.1", font=("Consolas", 20, "bold"),
                         bg="#1e1e2e", fg="#cdd6f4")
        title.pack(pady=(0, 5))

        self.lbl_java = tk.Label(main, text="Buscando Java...", font=("Consolas", 9),
                                  bg="#1e1e2e", fg="#f38ba8")
        self.lbl_java.pack(pady=(0, 5))

        self.lbl_latest = tk.Label(main, text="Cargando versiones...", font=("Consolas", 10),
                                   bg="#1e1e2e", fg="#a6e3a1")
        self.lbl_latest.pack(pady=(0, 10))

        # Usuario
        row1 = tk.Frame(main, bg="#1e1e2e")
        row1.pack(fill=tk.X, pady=4)
        tk.Label(row1, text="Usuario:", font=("Consolas", 11), bg="#1e1e2e", fg="#cdd6f4",
                 width=14, anchor="w").pack(side=tk.LEFT)
        self.entry_user = tk.Entry(row1, font=("Consolas", 11), bg="#313244", fg="#cdd6f4",
                                   insertbackground="#cdd6f4", relief=tk.FLAT)
        self.entry_user.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 0))
        self.entry_user.insert(0, "Player")

        # Version
        row2 = tk.Frame(main, bg="#1e1e2e")
        row2.pack(fill=tk.X, pady=4)
        tk.Label(row2, text="Version:", font=("Consolas", 11), bg="#1e1e2e", fg="#cdd6f4",
                 width=14, anchor="w").pack(side=tk.LEFT)
        self.combo_version = ttk.Combobox(row2, font=("Consolas", 11), state="readonly")
        self.combo_version.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 0))
        self.combo_version.bind("<<ComboboxSelected>>", self.on_version_change)

        # Modloader
        row_mod = tk.Frame(main, bg="#1e1e2e")
        row_mod.pack(fill=tk.X, pady=4)
        tk.Label(row_mod, text="Modloader:", font=("Consolas", 11), bg="#1e1e2e", fg="#cdd6f4",
                 width=14, anchor="w").pack(side=tk.LEFT)
        self.combo_modloader = ttk.Combobox(row_mod, font=("Consolas", 11), state="readonly",
                                             values=["Vanilla", "Forge", "Fabric"], width=12)
        self.combo_modloader.set("Vanilla")
        self.combo_modloader.pack(side=tk.LEFT, padx=(5, 0))
        self.combo_modloader.bind("<<ComboboxSelected>>", self.on_modloader_change)

        self.lbl_modloader_status = tk.Label(row_mod, text="", font=("Consolas", 9),
                                              bg="#1e1e2e", fg="#89b4fa")
        self.lbl_modloader_status.pack(side=tk.LEFT, padx=(10, 0))

        # RAM
        row_ram = tk.Frame(main, bg="#1e1e2e")
        row_ram.pack(fill=tk.X, pady=4)
        tk.Label(row_ram, text="RAM (GB):", font=("Consolas", 11), bg="#1e1e2e", fg="#cdd6f4",
                 width=14, anchor="w").pack(side=tk.LEFT)
        self.combo_ram = ttk.Combobox(row_ram, font=("Consolas", 11), state="readonly",
                                       values=["1", "2", "3", "4", "6", "8"], width=5)
        self.combo_ram.set("2")
        self.combo_ram.pack(side=tk.LEFT, padx=(5, 0))

        # Checkbox version personalizada
        row3 = tk.Frame(main, bg="#1e1e2e")
        row3.pack(fill=tk.X, pady=2)
        self.chk_custom_var = tk.BooleanVar(value=False)
        self.chk_custom = tk.Checkbutton(row3, text="Usar version personalizada", font=("Consolas", 10),
                                          bg="#1e1e2e", fg="#cdd6f4", selectcolor="#313244",
                                          activebackground="#1e1e2e", activeforeground="#cdd6f4",
                                          variable=self.chk_custom_var, command=self.toggle_custom)
        self.chk_custom.pack(side=tk.LEFT)

        row4 = tk.Frame(main, bg="#1e1e2e")
        row4.pack(fill=tk.X, pady=2)
        tk.Label(row4, text="Personalizada:", font=("Consolas", 11), bg="#1e1e2e", fg="#cdd6f4",
                 width=14, anchor="w").pack(side=tk.LEFT)
        self.entry_custom = tk.Entry(row4, font=("Consolas", 11), bg="#313244", fg="#cdd6f4",
                                      insertbackground="#cdd6f4", relief=tk.FLAT, state=tk.DISABLED)
        self.entry_custom.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 0))

        # Botones
        btn_row = tk.Frame(main, bg="#1e1e2e")
        btn_row.pack(fill=tk.X, pady=8)

        self.btn_play = tk.Button(btn_row, text="JUGAR", font=("Consolas", 14, "bold"),
                                   bg="#a6e3a1", fg="#1e1e2e", activebackground="#89d489",
                                   relief=tk.FLAT, cursor="hand2", command=self.on_play)
        self.btn_play.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5, padx=(0, 5))

        self.btn_mods = tk.Button(btn_row, text="Abrir carpeta de mods", font=("Consolas", 11),
                                   bg="#89b4fa", fg="#1e1e2e", activebackground="#74c0fc",
                                   relief=tk.FLAT, cursor="hand2", command=self.open_mods_folder)
        self.btn_mods.pack(side=tk.LEFT, ipady=5, padx=(5, 0))

        self.progress = ttk.Progressbar(main, orient=tk.HORIZONTAL, mode="determinate")
        self.progress.pack(fill=tk.X, pady=(0, 5))

        self.lbl_status = tk.Label(main, text="Listo", font=("Consolas", 9),
                                    bg="#1e1e2e", fg="#89b4fa")
        self.lbl_status.pack(anchor="w")

        tk.Label(main, text="Consola:", font=("Consolas", 10), bg="#1e1e2e", fg="#cdd6f4").pack(anchor="w", pady=(8, 0))
        self.console = scrolledtext.ScrolledText(main, height=12, font=("Consolas", 9),
                                                  bg="#181825", fg="#cdd6f4", insertbackground="#cdd6f4",
                                                  relief=tk.FLAT, state=tk.DISABLED)
        self.console.pack(fill=tk.BOTH, expand=True, pady=(5, 0))

    def toggle_custom(self):
        if self.chk_custom_var.get():
            self.entry_custom.config(state=tk.NORMAL)
            self.combo_version.config(state=tk.DISABLED)
        else:
            self.entry_custom.config(state=tk.DISABLED)
            self.combo_version.config(state="readonly")

    def on_version_change(self, event=None):
        self.check_modloader_status()

    def on_modloader_change(self, event=None):
        self.check_modloader_status()

    def check_modloader_status(self):
        mc_version = self.get_version_id()
        modloader = self.combo_modloader.get()
        if not mc_version or modloader == "Vanilla":
            self.lbl_modloader_status.config(text="")
            return

        def task():
            try:
                if modloader == "Forge":
                    profile = self.modloader_mgr.get_forge_profile_name(mc_version)
                    if profile:
                        installed = (VERSIONS_DIR / profile / f"{profile}.json").exists()
                        status = f"Forge: {profile} {'(instalado)' if installed else '(no instalado)'}"
                        color = "#a6e3a1" if installed else "#f38ba8"
                    else:
                        status = "Forge: No disponible"
                        color = "#f38ba8"
                elif modloader == "Fabric":
                    profile = self.modloader_mgr.get_fabric_profile_name(mc_version)
                    if profile:
                        installed = (VERSIONS_DIR / profile / f"{profile}.json").exists()
                        status = f"Fabric: {profile} {'(instalado)' if installed else '(no instalado)'}"
                        color = "#a6e3a1" if installed else "#f38ba8"
                    else:
                        status = "Fabric: No disponible"
                        color = "#f38ba8"
                else:
                    status = ""
                    color = "#89b4fa"
                self.root.after(0, lambda: self.lbl_modloader_status.config(text=status, fg=color))
            except Exception as e:
                self.root.after(0, lambda: self.lbl_modloader_status.config(text=f"Error: {e}", fg="#f38ba8"))
        threading.Thread(target=task, daemon=True).start()

    def open_mods_folder(self):
        ensure_dir(MODS_DIR)
        open_folder(MODS_DIR)
        self.log(f"Carpeta de mods abierta: {MODS_DIR}")

    def log(self, msg: str):
        self.console.config(state=tk.NORMAL)
        self.console.insert(tk.END, msg + "\n")
        self.console.see(tk.END)
        self.console.config(state=tk.DISABLED)
        logger.write(msg)

    def set_status(self, text: str):
        self.lbl_status.config(text=text)
        self.root.update_idletasks()

    def set_progress(self, value: int, maximum: int = 100):
        self.progress["maximum"] = maximum
        self.progress["value"] = value
        self.root.update_idletasks()

    def check_java(self):
        version = get_java_version(self.java_path)
        logger.write(f"Java detectado: {self.java_path}")
        logger.write(f"Version: {version}")
        if "Error" in version or "not found" in version.lower():
            self.lbl_java.config(text="Java NO encontrado! Instala Java 17+", fg="#f38ba8")
            self.log("ERROR: Java no encontrado. Instala Java 17 o superior.")
            self.log("Descarga desde: https://adoptium.net/")
        else:
            self.lbl_java.config(text=f"Java OK: {version[:60]}", fg="#a6e3a1")
            self.log(f"Java detectado: {version}")

    def load_versions(self):
        def task():
            self.set_status("Descargando lista de versiones...")
            try:
                req = urllib.request.Request(MOJANG_VERSIONS_URL, headers={"User-Agent": "MCLauncher/3.2"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                self.latest_release = data.get("latest", {}).get("release", "")
                self.latest_snapshot = data.get("latest", {}).get("snapshot", "")
                self.versions = [v["id"] for v in data.get("versions", [])]
                self.root.after(0, self.populate_versions)
            except Exception as e:
                logger.write(f"Error cargando versiones: {e}")
                self.root.after(0, lambda: self.handle_load_error(str(e)))
        threading.Thread(target=task, daemon=True).start()

    def populate_versions(self):
        self.combo_version["values"] = self.versions
        if self.latest_release in self.versions:
            self.combo_version.set(self.latest_release)
        elif self.versions:
            self.combo_version.set(self.versions[0])
        self.lbl_latest.config(text=f"Ultima: {self.latest_release}  |  Snapshot: {self.latest_snapshot}")
        self.set_status(f"{len(self.versions)} versiones cargadas")
        self.log(f"Versiones cargadas. Ultima release: {self.latest_release}")
        self.check_modloader_status()

    def handle_load_error(self, error: str):
        self.log(f"ERROR al cargar versiones: {error}")
        fallback = ["1.21", "1.20.4", "1.20.1", "1.19.4", "1.18.2", "1.16.5", "1.12.2", "1.8.9"]
        self.combo_version["values"] = fallback
        self.combo_version.set(fallback[0])
        self.lbl_latest.config(text="Modo offline (sin internet)")
        self.set_status("Fallback cargado")

    def get_version_id(self) -> str:
        if self.chk_custom_var.get():
            return self.entry_custom.get().strip()
        return self.combo_version.get()

    def download_version_json(self, version_id: str) -> dict:
        version_dir = VERSIONS_DIR / version_id
        ensure_dir(version_dir)
        json_path = version_dir / f"{version_id}.json"
        if json_path.exists():
            self.log(f"JSON de {version_id} ya existe")
            with open(json_path, "r", encoding="utf-8") as f:
                return json.load(f)
        self.set_status("Descargando version manifest...")
        req = urllib.request.Request(MOJANG_VERSIONS_URL, headers={"User-Agent": "MCLauncher/3.2"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            manifest = json.loads(resp.read().decode("utf-8"))
        version_url = None
        for v in manifest.get("versions", []):
            if v["id"] == version_id:
                version_url = v["url"]
                break
        if not version_url:
            raise ValueError(f"Version {version_id} no encontrada en el manifest de Mojang")
        self.log(f"Descargando JSON de version desde Mojang...")
        req2 = urllib.request.Request(version_url, headers={"User-Agent": "MCLauncher/3.2"})
        with urllib.request.urlopen(req2, timeout=30) as resp:
            version_data = json.loads(resp.read().decode("utf-8"))
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(version_data, f, indent=2)
        return version_data

    def download_client_jar(self, version_id: str, version_data: dict):
        client_url = version_data["downloads"]["client"]["url"]
        client_path = VERSIONS_DIR / version_id / f"{version_id}.jar"
        if client_path.exists():
            self.log("Client.jar ya descargado")
            return client_path
        self.set_status("Descargando client.jar...")
        self.log("Descargando client.jar (esto puede tardar)...")
        success = download_file(client_url, client_path, lambda d, t: self.set_progress(d, t))
        if not success:
            raise RuntimeError("No se pudo descargar client.jar")
        self.set_progress(0)
        self.log("Client.jar descargado")
        return client_path

    def download_libraries(self, version_data: dict):
        libs = version_data.get("libraries", [])
        total = len(libs)
        self.log(f"Procesando {total} librerias...")
        classpath_entries = []
        natives_to_extract = []
        system = platform.system().lower()
        arch = "64" if platform.machine().endswith("64") else "32"

        for i, lib in enumerate(libs):
            self.set_status(f"Libreria {i+1}/{total}")
            self.set_progress(i, total)

            rules = lib.get("rules", [])
            if rules:
                allowed = False
                for rule in rules:
                    action = rule.get("action", "allow")
                    os_info = rule.get("os", {})
                    if os_info:
                        os_name = os_info.get("name", "")
                        arch_name = os_info.get("arch", "")
                        if os_name == "windows" and system == "windows":
                            allowed = (action == "allow")
                        elif os_name == "linux" and system == "linux":
                            allowed = (action == "allow")
                        elif os_name == "osx" and system == "darwin":
                            allowed = (action == "allow")
                        else:
                            allowed = (action == "disallow")
                        if arch_name and arch_name != ("x64" if arch == "64" else "x86"):
                            allowed = False
                    else:
                        allowed = (action == "allow")
                if not allowed:
                    continue

            downloads = lib.get("downloads", {})
            artifact = downloads.get("artifact")
            classifiers = downloads.get("classifiers", {})

            native_key = None
            if system == "windows":
                native_key = classifiers.get("natives-windows")
                if not native_key and arch == "64" and "natives-windows-64" in classifiers:
                    native_key = classifiers["natives-windows-64"]
            elif system == "linux":
                native_key = classifiers.get("natives-linux")
            elif system == "darwin":
                native_key = classifiers.get("natives-osx")
                if not native_key and "natives-osx-arm64" in classifiers:
                    native_key = classifiers["natives-osx-arm64"]

            if native_key:
                native_path = LIBS_DIR / native_key["path"]
                if not native_path.exists():
                    download_file(native_key["url"], native_path)
                natives_to_extract.append(native_path)

            if artifact:
                lib_path = LIBS_DIR / artifact["path"]
                if not lib_path.exists():
                    download_file(artifact["url"], lib_path)
                classpath_entries.append(str(lib_path))

        self.set_progress(0)
        self.set_status("Extrayendo nativas...")
        self.extract_natives(natives_to_extract)
        return classpath_entries

    def extract_natives(self, native_jars):
        ensure_dir(NATIVES_DIR)
        for f in NATIVES_DIR.iterdir():
            if f.is_file():
                try:
                    f.unlink()
                except:
                    pass
        extracted_count = 0
        for jar_path in native_jars:
            try:
                with zipfile.ZipFile(jar_path, "r") as zf:
                    for member in zf.namelist():
                        if member.endswith("/"):
                            continue
                        if member.endswith(".dll") or member.endswith(".so") or member.endswith(".dylib") or member.endswith(".jnilib"):
                            zf.extract(member, NATIVES_DIR)
                            extracted = NATIVES_DIR / member
                            if "/" in member:
                                target = NATIVES_DIR / Path(member).name
                                if target.exists():
                                    target.unlink()
                                shutil.move(str(extracted), str(target))
                            extracted_count += 1
            except Exception as e:
                self.log(f"Advertencia extrayendo nativa {jar_path.name}: {e}")
        self.log(f"Nativas extraidas: {extracted_count}")

    def download_assets(self, version_data: dict):
        asset_index = version_data.get("assetIndex")
        if not asset_index:
            return
        index_url = asset_index["url"]
        index_id = asset_index["id"]
        index_dir = ASSETS_DIR / "indexes"
        ensure_dir(index_dir)
        index_path = index_dir / f"{index_id}.json"
        if not index_path.exists():
            self.set_status("Descargando indice de assets...")
            download_file(index_url, index_path)
        with open(index_path, "r", encoding="utf-8") as f:
            index_data = json.load(f)
        objects_dir = ASSETS_DIR / "objects"
        ensure_dir(objects_dir)
        objects = index_data.get("objects", {})
        total = len(objects)
        self.log(f"Verificando {total} assets...")
        missing = 0
        downloaded = 0
        for i, (name, info) in enumerate(objects.items()):
            # Actualizar barra cada 10 assets (antes era 500)
            if i % 10 == 0:
                self.set_progress(i, total)
                self.set_status(f"Asset {i}/{total} ({missing} descargados)")
                self.root.update_idletasks()

            hash_val = info["hash"]
            prefix = hash_val[:2]
            dest = objects_dir / prefix / hash_val
            if dest.exists():
                continue
            missing += 1
            downloaded += 1
            ensure_dir(dest.parent)
            url = f"{MOJANG_RESOURCES}/{prefix}/{hash_val}"
            # Timeout de 10 segundos para assets individuales (antes era 60-120)
            if not download_file(url, dest, timeout=10):
                self.log(f"  Fallo asset: {name} ({hash_val})")
            # Log cada 100 assets descargados
            if downloaded % 100 == 0:
                self.log(f"  Descargados {downloaded}/{missing} assets nuevos...")
        self.set_progress(0)
        self.log(f"Assets listos. Total descargados: {missing}")

    def build_classpath(self, client_jar: Path, lib_entries: list) -> str:
        entries = [str(client_jar)] + lib_entries
        if platform.system().lower() == "windows":
            return ";".join(entries)
        else:
            return ":".join(entries)

    def get_jvm_args(self, ram_gb: int, natives_dir: Path) -> list:
        args = [
            f"-Xmx{ram_gb}G",
            f"-Xms{ram_gb//2}G",
            "-XX:+UseG1GC",
            "-XX:+ParallelRefProcEnabled",
            "-XX:MaxGCPauseMillis=200",
            "-XX:+UnlockExperimentalVMOptions",
            "-XX:+DisableExplicitGC",
            "-XX:G1NewSizePercent=30",
            "-XX:G1MaxNewSizePercent=40",
            "-XX:G1HeapRegionSize=8M",
            "-XX:G1ReservePercent=20",
            "-Djava.library.path=" + str(natives_dir),
        ]
        return args

    def launch_game(self, version_id: str, username: str):
        try:
            self.btn_play.config(state=tk.DISABLED)
            self.set_status("Descargando metadatos...")
            self.log("=" * 50)
            self.log(f"Iniciando preparacion para {version_id}")
            logger.write(f"Version seleccionada: {version_id}, Usuario: {username}")

            java_test = get_java_version(self.java_path)
            if "Error" in java_test:
                raise RuntimeError("Java no encontrado. Instala Java 17+ desde https://adoptium.net/")

            modloader = self.combo_modloader.get()
            profile_name = version_id
            is_modded = False

            if modloader == "Forge":
                self.log("Modloader seleccionado: Forge")
                self.modloader_mgr.install_forge(version_id)
                profile_name = self.modloader_mgr.get_forge_profile_name(version_id)
                if not profile_name:
                    raise RuntimeError("No se pudo determinar el perfil de Forge")
                is_modded = True
                self.log(f"Usando perfil Forge: {profile_name}")
            elif modloader == "Fabric":
                self.log("Modloader seleccionado: Fabric")
                self.modloader_mgr.install_fabric(version_id)
                profile_name = self.modloader_mgr.get_fabric_profile_name(version_id)
                if not profile_name:
                    raise RuntimeError("No se pudo determinar el perfil de Fabric")
                is_modded = True
                self.log(f"Usando perfil Fabric: {profile_name}")

            version_data = self.download_version_json(profile_name)
            client_jar = self.download_client_jar(profile_name, version_data)
            lib_entries = self.download_libraries(version_data)
            self.download_assets(version_data)

            ram = int(self.combo_ram.get())
            jvm_args = self.get_jvm_args(ram, NATIVES_DIR)

            main_class = version_data.get("mainClass", "net.minecraft.client.main.Main")
            uuid_val = generate_offline_uuid(username)
            game_dir = str(MINECRAFT_DIR)
            assets_dir = str(ASSETS_DIR)
            asset_index = version_data.get("assetIndex", {}).get("id", version_id)

            classpath = self.build_classpath(client_jar, lib_entries)

            version_parts = version_id.split(".")
            is_legacy = False
            try:
                if len(version_parts) >= 2:
                    major = int(version_parts[0])
                    minor = int(version_parts[1])
                    if major == 1 and minor <= 12:
                        is_legacy = True
                    if major == 1 and minor == 8:
                        is_legacy = True
            except:
                pass

            if is_modded and not is_legacy:
                is_legacy = False

            if is_legacy:
                game_args = [
                    main_class,
                    username,
                    uuid_val,
                    "--version", profile_name,
                    "--gameDir", game_dir,
                    "--assetsDir", assets_dir,
                    "--assetIndex", asset_index,
                    "--accessToken", "0",
                    "--userType", "legacy",
                ]
            else:
                game_args = [
                    main_class,
                    "--username", username,
                    "--version", profile_name,
                    "--gameDir", game_dir,
                    "--assetsDir", assets_dir,
                    "--assetIndex", asset_index,
                    "--uuid", uuid_val,
                    "--accessToken", "0",
                    "--userType", "legacy",
                    "--versionType", "release",
                ]

            cmd = [self.java_path] + jvm_args + ["-cp", classpath] + game_args

            self.log(f"Java: {self.java_path}")
            self.log(f"RAM: {ram}GB")
            self.log(f"Main class: {main_class}")
            self.log(f"Classpath entries: {len(lib_entries) + 1}")
            self.log(f"Comando: java ... {main_class} --username {username} ...")
            self.set_status("Lanzando Minecraft...")
            logger.write(f"Comando completo: {' '.join(cmd)}")

            if platform.system().lower() == "windows":
                bat_path = LAUNCHER_DIR / "run_debug.bat"
                with open(bat_path, "w", encoding="utf-8") as f:
                    f.write("@echo off\n")
                    f.write(f'cd /d "{LAUNCHER_DIR}"\n')
                    f.write(" ".join(cmd) + "\n")
                    f.write("pause\n")
                self.log(f"Archivo de debug creado: {bat_path}")

            creationflags = subprocess.CREATE_NO_WINDOW if platform.system().lower() == "windows" else 0
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=creationflags,
                cwd=str(LAUNCHER_DIR)
            )

            self.log("Minecraft lanzado! Mostrando salida...")
            self.set_status("Minecraft corriendo")

            def read_output():
                game_started = False
                for line in process.stdout:
                    self.log(line.rstrip())
                    if "LWJGL Version:" in line or "Setting user:" in line or "Backend library:" in line or "ModLauncher" in line:
                        game_started = True
                        self.root.after(0, lambda: self.set_status("Minecraft iniciado correctamente"))
                process.wait()
                exit_code = process.returncode
                self.root.after(0, lambda: self.btn_play.config(state=tk.NORMAL))
                if exit_code != 0 and not game_started:
                    self.root.after(0, lambda: self.set_status(f"Minecraft fallo (codigo {exit_code})"))
                    self.log(f"ERROR: Minecraft termino con codigo {exit_code}")
                    self.log("Revisa el log completo en: " + str(LOG_FILE))
                else:
                    self.root.after(0, lambda: self.set_status("Minecraft cerrado"))
                self.log("Proceso terminado.")

            threading.Thread(target=read_output, daemon=True).start()

        except Exception as e:
            self.log(f"ERROR CRITICO: {e}")
            self.set_status(f"Error: {e}")
            logger.write(f"ERROR CRITICO: {e}")
            import traceback
            logger.write(traceback.format_exc())
            self.btn_play.config(state=tk.NORMAL)

    def on_play(self):
        username = self.entry_user.get().strip()
        if not username:
            messagebox.showerror("Error", "El nombre de usuario no puede estar vacio")
            return
        version_id = self.get_version_id()
        if not version_id:
            messagebox.showerror("Error", "Selecciona o escribe una version")
            return
        threading.Thread(target=self.launch_game, args=(version_id, username), daemon=True).start()

if __name__ == "__main__":
    root = tk.Tk()
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except:
        pass
    app = MinecraftLauncherApp(root)
    root.mainloop()
