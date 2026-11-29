"""Local browser interface for the existing Smash Tracker."""

import argparse
from collections import deque
import ctypes
import errno
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

PUBLIC_ORIGIN = "https://g-murata.github.io"
PUBLIC_PAGE = PUBLIC_ORIGIN + "/smash_tracker/"


def open_windows_app(url, data, server):
    edge_paths = (
        Path(os.environ[folder]) / "Microsoft/Edge/Application/msedge.exe"
        for folder in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
        if os.environ.get(folder)
    )
    edge = next((path for path in edge_paths if path.is_file()), None)
    if edge is None:
        raise RuntimeError("Windows版を開くには Microsoft Edge が必要です。")
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        with subprocess.Popen([
            str(edge), f"--app={url}", f"--user-data-dir={data / 'EdgeProfile'}",
            "--no-first-run", "--disable-background-mode", "--disable-features=msStartupBoost",
        ]) as window:
            window.wait()
    finally:
        server.shutdown()
        thread.join()


class Value:
    def __init__(self, value, changed=None):
        self.value = value
        self.changed = changed

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        if self.changed:
            self.changed()


class Display:
    def __init__(self, text=""):
        self.options = {"text": text}

    def config(self, **options):
        self.options.update(options)

    def cget(self, name):
        return self.options.get(name)


class Callbacks:
    @staticmethod
    def after(delay, callback):
        if delay:
            raise ValueError("Unexpected delayed UI callback")
        callback()


class MonitorThreads:
    """Scope the original delayed actions to a single monitoring session."""

    Thread = threading.Thread

    def __init__(self):
        self.timers = set()
        self.lock = threading.RLock()
        self.enabled = False

    def Timer(self, delay, callback):
        def run():
            with self.lock:
                try:
                    if self.enabled and timer in self.timers:
                        callback()
                finally:
                    self.timers.discard(timer)

        timer = threading.Timer(delay, run)
        timer.daemon = True
        with self.lock:
            if self.enabled:
                self.timers.add(timer)
            else:
                timer.cancel()
        return timer

    def stop(self):
        with self.lock:
            self.enabled = False
            for timer in self.timers:
                timer.cancel()
            self.timers.clear()


FIELDS = {
    "target": ("target_var", "16000000"),
    "current": ("current_var", ""),
    "target_name": ("target_name_var", "魔境まで"),
    "track_gsp": ("gsp_checkbox_var", False),
    "auto_replay": ("replay_checkbox_var", False),
    "game_scene": ("game_scene_var", "Game"),
    "replay_scene": ("replay_scene_var", "Replay"),
    "transition_video": ("transition_video_var", ""),
    "mode": ("mode_var", "1on1"),
    "full_replay": ("full_replay_var", False),
}


def create_tracker(legacy, project, bundled_transition=None, old_transition=None):
    class WebTracker(legacy.SmashTrackerApp):
        def __init__(self):
            self.root = Callbacks()
            self.wins = self.losses = self.detected_wins = self.detected_losses = 0
            self.is_running = self.cooldown = self.is_replay_playing = False
            self.obs_client = self.monitor_thread = None
            self.obs_lock = threading.Lock()
            self.ocr_lock = threading.Lock()
            self.action_lock = threading.Lock()
            self.state = "WAITING_GAMESET"
            self.result_search_end_time = self.last_stock_trigger = 0
            self.status_label = Display("停止中")
            self.score_label = Display()
            self.start_btn = Display()
            self.measure_btn = Display()
            self.logs = deque(maxlen=80)
            self.replay_epoch = 0
            self.replay_only = False
            self.replay_immediate_var = Value(False)
            try:
                saved = json.loads(Path("gsp_settings.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                saved = {}
            for key, (name, default) in FIELDS.items():
                value = saved.get(key, default)
                if key == "transition_video" and bundled_transition:
                    if not value or Path(value) == old_transition:
                        value = str(bundled_transition)
                if key == "current":
                    setattr(self, name, Value(value, self.update_remaining_gsp))
                else:
                    setattr(self, name, Value(value))
            self.remaining_var = Value("—")
            self.remaining_label = Display()
            for name, filename, color in (
                ("template_1", "1.png", 1), ("template_2", "2.png", 1),
                ("gameset_template", "gameset.png", 1),
                ("gameset_template_gray", "gameset.png", 0),
                ("stock_template", "stock.png", 0),
                ("rematch_template", "rematch.png", 0),
                ("vs_logo_template", "vs_logo.png", 0),
            ):
                path = project / "templates" / filename
                image = legacy.cv2.imdecode(legacy.np.fromfile(path, dtype=legacy.np.uint8), color) if path.is_file() else None
                setattr(self, name, image)
            self.load_score()
            self.update_remaining_gsp()

        def options(self):
            return {key: getattr(self, name).get() for key, (name, _) in FIELDS.items()}

        def save_gsp_settings(self):
            Path("gsp_settings.json").write_text(
                json.dumps(self.options(), ensure_ascii=False), encoding="utf-8"
            )

        def add_log(self, message):
            self.logs.appendleft(message)

        def _run_ocr(self, frame):
            if threading.current_thread() is self.monitor_thread and not self.gsp_checkbox_var.get():
                return 0
            with self.ocr_lock:
                return super()._run_ocr(frame)

        def clear_replays(self):
            self.replay_epoch = time.time()
            self.safe_obs_call(self.obs_client.set_input_settings,
                               "InstantReplay", {"playlist": []}, True)

        def update_instant_replay_source(self):
            try:
                directory = Path(self.safe_obs_call(self.obs_client.get_record_directory).record_directory)
                clips = []
                for path in directory.glob("Replay*"):
                    if path.is_file() and path.suffix.lower() in {".mp4", ".mkv", ".flv", ".mov", ".ts"}:
                        created = path.stat().st_ctime
                        if created >= self.replay_epoch:
                            clips.append((created, path))
                transition = self.transition_video_var.get()
                playlist = []
                for _, path in sorted(clips):
                    if playlist and transition and Path(transition).is_file():
                        playlist.append({"value": transition, "hidden": False, "selected": False})
                    playlist.append({"value": str(path), "hidden": False, "selected": False})
                if playlist:
                    self.safe_obs_call(self.obs_client.set_input_settings,
                                       "InstantReplay", {"playlist": playlist, "loop": False}, True)
            except OSError as error:
                self.add_log(f"リプレイファイルの読み込みに失敗しました（{error}）")
            except Exception as error:
                self.add_log(f"リプレイの更新に失敗しました（{error}）")

        def connect(self, payload):
            port = int(payload.get("port", 4455))
            if not 1 <= port <= 65535:
                raise ValueError("ポートは1から65535の範囲で入力してください。")
            if self.is_running or self.measure_btn.cget("state") == "disabled":
                raise ValueError("監視または測定が終わってから接続してください。")
            host = str(payload.get("host", "")).strip() or "127.0.0.1"
            password = str(payload.get("password", ""))
            try:
                client = legacy.obs.ReqClient(host=host, port=port, password=password, timeout=3)
                client.get_version()
            except Exception as error:
                detail = type(error).__name__
                if isinstance(error, (ConnectionRefusedError, TimeoutError)):
                    detail = "接続拒否またはタイムアウト"
                raise ValueError(
                    f"OBS {host}:{port} に接続できませんでした（{detail}）。"
                    "OBSのWebSocketサーバー設定でポートと認証用パスワードを確認してください。"
                ) from error
            self.obs_client = client
            self.status_label.config(text="OBS接続済み")

        def action(self, payload):
            action = payload.get("action")
            if action == "connect":
                self.connect(payload)
            elif action == "start":
                if self.is_running:
                    return
                if self.monitor_thread and self.monitor_thread.is_alive():
                    raise ValueError("停止処理が完了してから開始してください。")
                if not self.obs_client:
                    self.connect(payload)
                if self.gameset_template is None or (not self.replay_only and
                        (self.template_1 is None or self.template_2 is None)):
                    raise ValueError("templates に必要な認識画像がありません。")
                if self.replay_checkbox_var.get():
                    self.clear_replays()
                    if not self.safe_obs_call(self.obs_client.get_replay_buffer_status).output_active:
                        self.safe_obs_call(self.obs_client.start_replay_buffer)
                self.cooldown = False
                self.last_stock_trigger = 0
                legacy.threading.enabled = True
                self.state = "WAITING_GAMESET"
                self.is_running = True
                self.status_label.config(text="GAMESET 監視中")
                self.monitor_thread = threading.Thread(target=self.tracking_loop, daemon=True)
                self.monitor_thread.start()
            elif action == "stop":
                self.is_running = False
                legacy.threading.stop()
                self.status_label.config(text="停止中")
            elif action == "measure":
                if self.measure_btn.cget("state") != "disabled":
                    if not self.obs_client:
                        self.connect(payload)
                    self.measure_gsp()
            elif action == "settings":
                if self.is_running and any(key not in {"action", "host", "port", "password",
                                                       "current", "target", "target_name"}
                                           for key in payload):
                    raise ValueError("監視を停止してから監視設定を変更してください。")
                for key, (name, default) in FIELDS.items():
                    if key not in payload:
                        continue
                    value = payload[key]
                    if type(value) is not type(default):
                        raise ValueError("設定値の形式が正しくありません。")
                    if key == "mode" and value not in ("1on1", "team"):
                        raise ValueError("対戦モードが正しくありません。")
                    getattr(self, name).set(value)
                if self.mode_var.get() == "team":
                    self.replay_checkbox_var.set(False)
                    self.gsp_checkbox_var.set(False)
                self.update_remaining_gsp()
                self.save_gsp_settings()
            elif action in ("win+", "win-", "loss+", "loss-"):
                self.adjust_score(action[:-1], 1 if action.endswith("+") else -1)
            else:
                raise ValueError("不明な操作です。")

        def replay_action(self, payload):
            action = payload.get("action")
            if action == "status":
                return {"running": self.is_running and self.replay_only}
            if action == "stop":
                if self.replay_only:
                    self.action({"action": "stop"})
                    if self.is_replay_playing:
                        self.safe_obs_call(self.obs_client.set_current_program_scene, self.game_scene_var.get())
                        self.is_replay_playing = False
                return {"running": False}
            if action != "start":
                raise ValueError("不明なリプレイ操作です。")
            if self.is_running or (self.monitor_thread and self.monitor_thread.is_alive()):
                raise ValueError("既存の監視を停止してからリプレイを開始してください。")
            game = payload.get("gameScene")
            replay = payload.get("replayScene")
            if not isinstance(game, str) or not isinstance(replay, str) or not game or not replay or game == replay:
                raise ValueError("ゲームとリプレイには別々のシーンを選んでください。")
            password = payload.get("password", "")
            if not isinstance(password, str):
                raise ValueError("OBSパスワードの形式が正しくありません。")
            self.connect({"port": payload.get("port", 4455), "password": password})
            scenes = self.safe_obs_call(self.obs_client.get_scene_list).scenes
            names = {scene["sceneName"] for scene in scenes}
            if not {game, replay} <= names:
                raise ValueError("OBSにゲームまたはリプレイのシーンが見つかりません。")
            sources = self.safe_obs_call(self.obs_client.get_scene_item_list, replay).scene_items
            if not any(item.get("sourceName") == "InstantReplay" and item.get("inputKind") == "vlc_source"
                       for item in sources):
                raise ValueError("リプレイ用シーンにInstantReplayという名前のVLCビデオソースを追加してください。")
            self.replay_only = True
            self.game_scene_var.set(game)
            self.replay_scene_var.set(replay)
            self.gsp_checkbox_var.set(False)
            self.replay_checkbox_var.set(True)
            self.full_replay_var.set(payload.get("fullReplay") is True)
            self.action({"action": "start"})
            return {"running": self.is_running}

        def snapshot(self):
            return {
                "settings": self.options(), "wins": self.wins, "losses": self.losses,
                "status": self.status_label.cget("text") if self.is_running else
                          ("停止中" if self.obs_client else "OBS未接続"),
                "connected": self.obs_client is not None, "running": self.is_running,
                "measuring": self.measure_btn.cget("state") == "disabled",
                "remaining": self.remaining_var.get(), "logs": self.logs.copy(),
            }

    legacy.threading = MonitorThreads()
    return WebTracker()


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def __init__(self, *args, app, page, overlay, bridge_token=None, **kwargs):
        self.app = app
        self.page = page
        self.overlay = overlay
        self.bridge_token = bridge_token
        super().__init__(*args, **kwargs)

    @property
    def local_host(self):
        return f"127.0.0.1:{self.server.server_port}"

    def respond(self, status, content, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        if self.replay_origin:
            self.send_header("Access-Control-Allow-Origin", PUBLIC_ORIGIN)
            self.send_header("Vary", "Origin")
            if status == 204:
                self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                if self.headers.get("Access-Control-Request-Private-Network") == "true":
                    self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()
        self.wfile.write(content)

    def json_response(self, status, value):
        self.respond(status, json.dumps(value, ensure_ascii=False, default=list).encode("utf-8"))

    @property
    def replay_origin(self):
        return (self.path == "/api/replay" and self.bridge_token is not None
                and self.headers.get("Host") == self.local_host
                and self.headers.get("Origin") == PUBLIC_ORIGIN)

    def do_OPTIONS(self):
        if self.replay_origin:
            self.respond(204, b"")
        else:
            self.send_error(403)

    def do_GET(self):
        if self.headers.get("Host") != self.local_host:
            self.send_error(403)
        elif self.path == "/":
            self.respond(200, self.page, "text/html; charset=utf-8")
        elif self.path == "/overlay":
            self.respond(200, self.overlay, "text/html; charset=utf-8")
        elif self.path == "/api/state":
            self.json_response(200, self.app.snapshot())
        else:
            self.send_error(404)

    def do_POST(self):
        replay = self.replay_origin
        if not replay and (self.headers.get("Host") != self.local_host
                           or self.headers.get("Origin") != f"http://{self.local_host}"):
            self.send_error(403)
            return
        if self.path != "/api/action" and not replay:
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16384 or self.headers.get_content_type() != "application/json":
                raise ValueError("リクエストの形式が正しくありません。")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("リクエストの形式が正しくありません。")
            if replay:
                token = payload.get("token")
                if not isinstance(token, str) or not token.isascii() or not secrets.compare_digest(token, self.bridge_token):
                    self.json_response(403, {"error": "Windows版の起動ウィンドウからページを開き直してください。"})
                    return
            with self.app.action_lock:
                if replay:
                    state = self.app.replay_action(payload)
                else:
                    if not self.app.is_running:
                        self.app.replay_only = False
                    self.app.action(payload)
                    state = self.app.snapshot()
            self.json_response(200, state)
        except ValueError as error:
            self.json_response(400, {"error": str(error)})
        except Exception as error:
            self.json_response(500, {"error": f"操作に失敗しました（{type(error).__name__}）。"})

    def log_message(self, *_args):
        pass


def main():
    here = Path(__file__).resolve().parent
    bundled = getattr(sys, "frozen", False)
    install_dir = Path(sys.executable).resolve().parent if bundled else here
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=here / "engine")
    parser.add_argument("--data", type=Path)
    parser.add_argument("--port", type=int)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--open-overlay", action="store_true")
    parser.add_argument("--local-ui", action="store_true")
    args = parser.parse_args()
    desktop = bundled and not (args.no_browser or args.open_overlay or args.local_ui)
    if desktop:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        mutex = kernel.CreateMutexW(None, False, "Local\\SmashTracker.Desktop")
        if not mutex:
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() == 183:
            return
    project = args.project.resolve()
    if not bundled and not (project / "main.py").is_file():
        parser.error(f"main.py が見つかりません: {project}")
    legacy_data = install_dir / "data"
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    default_data = local_app_data / "SmashTracker" if bundled else legacy_data
    data = (args.data or default_data).resolve()
    if data == project:
        parser.error("Web版のデータには別フォルダを指定してください。")
    page = (here / "tracker.html").read_bytes()
    overlay = (here / "overlay.html").read_bytes()
    if bundled and args.data is None and legacy_data.is_dir() and not data.exists():
        try:
            data.mkdir(parents=True)
        except FileExistsError:
            pass
        else:
            for name in ("gsp_settings.json", "score.txt"):
                if (legacy_data / name).is_file():
                    shutil.copyfile(legacy_data / name, data / name)
    data.mkdir(parents=True, exist_ok=True)
    first_run = not (data / "gsp_settings.json").exists()
    for name in ("gsp_settings.json", "score.txt"):
        if first_run and (project / name).is_file() and not (data / name).exists():
            shutil.copyfile(project / name, data / name)
    os.chdir(data)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(project))
    import main as legacy

    app = create_tracker(
        legacy, project,
        bundled_transition=project / "black_transition.mp4" if bundled else None,
        old_transition=install_dir / "black_transition.mp4" if bundled else None,
    )
    app.replay_checkbox_var.set(False)
    bridge_token = secrets.token_hex(32) if bundled and not args.local_ui else None
    handler = partial(Handler, app=app, page=page, overlay=overlay, bridge_token=bridge_token)
    port = args.port if args.port is not None else (18766 if bundled else 8765)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError as error:
        if not bundled or args.port is not None or error.errno not in {errno.EADDRINUSE, errno.EACCES, 10013, 10048}:
            raise
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Smash Tracker Web: {url}", flush=True)
        if desktop:
            try:
                open_windows_app(f"{PUBLIC_PAGE}#windows={server.server_port}.{bridge_token}", data, server)
            finally:
                if app.replay_only:
                    app.replay_action({"action": "stop"})
            return
        if not args.no_browser:
            if args.open_overlay:
                webbrowser.open(f"{url}overlay")
            elif bridge_token:
                webbrowser.open(f"{PUBLIC_PAGE}#windows={server.server_port}.{bridge_token}")
            else:
                webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            if app.replay_only:
                app.replay_action({"action": "stop"})
            else:
                app.is_running = False
                legacy.threading.stop()


if __name__ == "__main__":
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    try:
        main()
    except Exception as error:
        if getattr(sys, "frozen", False):
            ctypes.windll.user32.MessageBoxW(None, str(error), "Smash Tracker", 0x10)
        raise
