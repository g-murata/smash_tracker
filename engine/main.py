import cv2
import numpy as np
import tkinter as tk
from tkinter import messagebox
from tkinter import simpledialog
import threading
import time
import os
import base64
import obsws_python as obs
import warnings
import webbrowser
import json

# ターミナルに出るPyTorchやEasyOCRの警告（UserWarning）を非表示にする
warnings.filterwarnings("ignore", category=UserWarning)

class SmashTrackerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("スマブラ勝敗記録アプリ")
        self.root.geometry("320x640")
        self.replay_checkbox_var = tk.BooleanVar(value=False)
        self.root.attributes("-topmost", True)

        self.wins = 0
        self.losses = 0
        self.is_running = False
        self.monitor_thread = None
        import threading
        self.obs_lock = threading.Lock()
        self.cooldown = False
        self.obs_client = None
        
        # Load score if exists
        self.load_score()

        # UI Elements (スコア表示)
        self.score_label = tk.Label(root, text=self.get_score_text(), font=("Helvetica", 24))
        self.score_label.pack(pady=10)

        # 手動修正ボタン
        manual_frame = tk.Frame(root)
        manual_frame.pack(pady=5)
        
        # 勝ち行
        tk.Button(manual_frame, text="-1", command=lambda: self.adjust_score('win', -1), width=4).grid(row=0, column=0, padx=5, pady=2)
        tk.Label(manual_frame, text="勝ち", font=("Helvetica", 10)).grid(row=0, column=1, padx=5, pady=2)
        tk.Button(manual_frame, text="+1", command=lambda: self.adjust_score('win', 1), width=4).grid(row=0, column=2, padx=5, pady=2)
        
        # 負け行
        tk.Button(manual_frame, text="-1", command=lambda: self.adjust_score('loss', -1), width=4).grid(row=1, column=0, padx=5, pady=2)
        tk.Label(manual_frame, text="負け", font=("Helvetica", 10)).grid(row=1, column=1, padx=5, pady=2)
        tk.Button(manual_frame, text="+1", command=lambda: self.adjust_score('loss', 1), width=4).grid(row=1, column=2, padx=5, pady=2)

        # --- ボタン配置 ---
        btn_frame1 = tk.Frame(root)
        btn_frame1.pack(pady=5)
        
        self.start_btn = tk.Button(btn_frame1, text="勝敗判定開始", font=("Helvetica", 10), command=self.toggle_tracking)
        self.start_btn.pack(side=tk.LEFT, padx=5)

        self.reset_btn = tk.Button(btn_frame1, text="スコアリセット", font=("Helvetica", 10), command=self.reset_score)
        self.reset_btn.pack(side=tk.LEFT, padx=5)
        
        # モード選択ラジオボタン（1on1 / チーム戦）
        self.mode_var = tk.StringVar(value="1on1")
        mode_frame = tk.Frame(root)
        mode_frame.pack(pady=2)
        tk.Radiobutton(mode_frame, text="1on1", variable=self.mode_var, value="1on1", command=self.on_mode_change).pack(side=tk.LEFT, padx=10)
        tk.Radiobutton(mode_frame, text="チーム戦 (2on2)", variable=self.mode_var, value="team", command=self.on_mode_change).pack(side=tk.LEFT, padx=10)

        self.status_label = tk.Label(root, text="停止中", font=("Helvetica", 10), fg="gray")
        self.status_label.pack(pady=5)

        # --- 目標戦闘力トラッカー (アコーディオン) ---
        self.gsp_container = tk.Frame(root)
        self.gsp_container.pack(pady=2, fill=tk.X, padx=10)
        
        self.gsp_checkbox_var = tk.BooleanVar(value=False)
        self.gsp_checkbox = tk.Checkbutton(self.gsp_container, text="戦闘力を記録・測定する", variable=self.gsp_checkbox_var, command=self.toggle_gsp, font=("Helvetica", 9))
        self.gsp_checkbox.pack(pady=2)

        self.kumamate_link = tk.Label(self.gsp_container, text="クマメイトツール様（VIPボーダー等）", fg="blue", cursor="hand2", font=("Helvetica", 8, "underline"))
        self.kumamate_link.pack(pady=0)
        self.kumamate_link.bind("<Button-1>", lambda e: webbrowser.open("https://kumamate.net/vip/"))
        
        self.gsp_frame = tk.LabelFrame(self.gsp_container, text="目標戦闘力トラッカー")
        # デフォルトは非表示なのでここではpackしない
        
        # 目標
        target_sub = tk.Frame(self.gsp_frame)
        target_sub.pack(fill=tk.X, pady=2)
        tk.Label(target_sub, text="目標:").pack(side=tk.LEFT, padx=5)
        self.target_var = tk.StringVar(value="16000000")
        self.target_entry = tk.Entry(target_sub, textvariable=self.target_var, width=12)
        self.target_entry.pack(side=tk.LEFT, padx=5)
        
        # 現在
        curr_sub = tk.Frame(self.gsp_frame)
        curr_sub.pack(fill=tk.X, pady=2)
        tk.Label(curr_sub, text="現在:").pack(side=tk.LEFT, padx=5)
        self.current_var = tk.StringVar(value="")
        self.current_entry = tk.Entry(curr_sub, textvariable=self.current_var, width=12, font=("Helvetica", 11, "bold"))
        self.current_entry.pack(side=tk.LEFT, padx=5)
        
        # 残り
        rem_sub = tk.Frame(self.gsp_frame)
        rem_sub.pack(fill=tk.X, pady=2)
        tk.Label(rem_sub, text="残り:").pack(side=tk.LEFT, padx=5)
        
        self.target_name_var = tk.StringVar(value="魔境まで")
        self.target_name_entry = tk.Entry(rem_sub, textvariable=self.target_name_var, width=10)
        self.target_name_entry.pack(side=tk.LEFT, padx=2)
        
        self.remaining_var = tk.StringVar(value="---")
        self.remaining_label = tk.Label(rem_sub, textvariable=self.remaining_var, font=("Helvetica", 12, "bold"), fg="red")
        self.remaining_label.pack(side=tk.LEFT, padx=5)
        
        # 手動変更時に自動計算を行うイベントを紐付け
        import re 
        self.target_var.trace_add("write", self.update_remaining_gsp)
        self.current_var.trace_add("write", self.update_remaining_gsp)
        self.target_name_var.trace_add("write", self.update_remaining_gsp)
        
        self.measure_btn = tk.Button(self.gsp_frame, text="画面から戦闘力を測定（手動）", bg="lightblue", command=self.measure_gsp)
        self.measure_btn.pack(pady=5, fill=tk.X, padx=10)
        
        # 自動測定についてのヒントメッセージ
        hint_text = "※勝敗判定時、自動で戦闘力を測定します。\n正確に読み取るため、リザルト画面で数秒待機してください。"
        tk.Label(self.gsp_frame, text=hint_text, font=("Helvetica", 8), fg="gray").pack(pady=(0, 5))
        
        
        # --- 自動リプレイ設定 (アコーディオン) ---
        self.replay_container = tk.Frame(root)
        self.replay_container.pack(pady=2, fill=tk.X, padx=10)
        
        self.replay_checkbox = tk.Checkbutton(self.replay_container, text="自動リプレイ（シーン切替）を有効にする", variable=self.replay_checkbox_var, command=self.toggle_replay, font=("Helvetica", 9))
        self.replay_checkbox.pack(pady=2)
        
        self.replay_frame = tk.LabelFrame(self.replay_container, text="自動リプレイ設定")
        
        self.replay_immediate_var = tk.BooleanVar(value=False)
        self.replay_immediate_checkbox = tk.Checkbutton(self.replay_frame, text="GAMESET判定直後にリプレイ開始", variable=self.replay_immediate_var, font=("Helvetica", 8))
        self.replay_immediate_checkbox.pack(pady=2, anchor=tk.W, padx=5)

        self.full_replay_var = tk.BooleanVar(value=False)
        self.full_replay_checkbox = tk.Checkbutton(self.replay_frame, text="最後まで再生する(黄金ロゴで戻らない)", variable=self.full_replay_var, font=("Helvetica", 8))
        self.full_replay_checkbox.pack(pady=2, anchor=tk.W, padx=5)
        
        scene_frame = tk.Frame(self.replay_frame)
        scene_frame.pack(fill=tk.X, pady=2, padx=5)
        tk.Label(scene_frame, text="ゲーム画面:").grid(row=0, column=0, sticky="e")
        self.game_scene_var = tk.StringVar(value="Game")
        tk.Entry(scene_frame, textvariable=self.game_scene_var, width=12).grid(row=0, column=1)
        
        tk.Label(scene_frame, text="リプレイ用:").grid(row=1, column=0, sticky="e")
        self.replay_scene_var = tk.StringVar(value="Replay")
        tk.Entry(scene_frame, textvariable=self.replay_scene_var, width=12).grid(row=1, column=1)
        
        tk.Label(scene_frame, text="繋ぎ動画:").grid(row=2, column=0, sticky="e")
        self.transition_video_var = tk.StringVar(value="")
        tk.Entry(scene_frame, textvariable=self.transition_video_var, width=12).grid(row=2, column=1)
        
        # ツールチップの代わりにテキスト配置などでもOKだが、とりあえずフルパス推奨

        self.game_scene_var.trace_add("write", lambda *args: self.save_gsp_settings())
        self.replay_scene_var.trace_add("write", lambda *args: self.save_gsp_settings())
        self.transition_video_var.trace_add("write", lambda *args: self.save_gsp_settings())

        
        btn_frame = tk.Frame(self.replay_frame)
        btn_frame.pack(fill=tk.X, pady=2)
        tk.Label(btn_frame, text="✅ 画像認識用テンプレート読込済", fg="green", font=("Helvetica", 8)).pack()

        # --- ログ表示 ---
        log_frame = tk.Frame(root)

        log_frame.pack(pady=5, fill=tk.X, padx=10)
        tk.Label(log_frame, text="直近の対戦ログ:", font=("Helvetica", 9)).pack(anchor=tk.W)
        self.log_text = tk.Text(log_frame, height=4, width=35, font=("Helvetica", 8), state=tk.DISABLED)
        self.log_text.pack(fill=tk.X)

        # --- OBS WebSocket設定 (アコーディオン) ---
        self.settings_visible = False
        
        self.connect_btn = tk.Button(root, text="OBS接続", command=self.connect_obs, font=("Helvetica", 10), bg="lightblue")
        self.connect_btn.pack(pady=2)
        
        self.toggle_settings_btn = tk.Button(root, text="▼ OBS設定を表示", command=self.toggle_settings, font=("Helvetica", 9), relief=tk.FLAT, fg="blue")
        self.toggle_settings_btn.pack(pady=2)

        self.settings_frame = tk.Frame(root)
        
        tk.Label(self.settings_frame, text="Host:").grid(row=0, column=0, sticky="e")
        self.host_entry = tk.Entry(self.settings_frame, width=15)
        self.host_entry.insert(0, "localhost")
        self.host_entry.grid(row=0, column=1, pady=2)
        
        tk.Label(self.settings_frame, text="Port:").grid(row=1, column=0, sticky="e")
        self.port_entry = tk.Entry(self.settings_frame, width=15)
        self.port_entry.insert(0, "4455")
        self.port_entry.grid(row=1, column=1, pady=2)

        tk.Label(self.settings_frame, text="Pass:").grid(row=2, column=0, sticky="e")
        self.pass_entry = tk.Entry(self.settings_frame, show="*", width=15)
        self.pass_entry.insert(0, "") # パスワードがある場合は入力してもらう
        self.pass_entry.grid(row=2, column=1, pady=2)

        # 累計検知カウンタ（瞬き等でのリセット防止用）
        self.detected_wins = 0
        self.detected_losses = 0

        # Load templates
        self.template_1 = cv2.imread('templates/1.png', 1)
        self.template_2 = cv2.imread('templates/2.png', 1)
        self.gameset_template = cv2.imread('templates/gameset.png', 1)

        self.stock_template = cv2.imread('templates/stock.png', 0) if os.path.exists('templates/stock.png') else None
        self.rematch_template = cv2.imread('templates/rematch.png', 0) if os.path.exists('templates/rematch.png') else None
        self.vs_logo_template = cv2.imread('templates/vs_logo.png', 0) if os.path.exists('templates/vs_logo.png') else None
        
        # gameset.png をグレースケールでも読む(新しい処理用)
        self.gameset_template_gray = cv2.imread('templates/gameset.png', 0) if os.path.exists('templates/gameset.png') else None

        self.last_stock_trigger = 0

        
        if self.template_1 is None or self.template_2 is None:
            messagebox.showwarning("警告", "templatesフォルダに1.pngと2.pngが見つかりません。\n先に setup_templates.py を実行してください。")
            
        self.state = "WAITING_GAMESET"
        self.result_search_end_time = 0
        
        self.load_gsp_settings()
        
        # 起動時にOBSに静かに自動接続を試みる
        self.root.after(500, lambda: self.connect_obs(quiet=True))

    def save_gsp_files(self, current_text, remaining_text):
        try:
            with open("gsp_current.txt", "w", encoding="utf-8") as f:
                f.write(current_text)
            with open("gsp_remaining.txt", "w", encoding="utf-8") as f:
                f.write(remaining_text)
        except Exception as e:
            print("GSPファイル保存失敗:", e)

    def update_remaining_gsp(self, *args):
        import re
        try:
            target_str = re.sub(r'\D', '', self.target_var.get())
            curr_str = re.sub(r'\D', '', self.current_var.get())
            target_name = self.target_name_var.get()
            
            if not target_str or not curr_str:
                self.remaining_var.set("---")
                self.save_gsp_files(self.current_var.get(), "---")
                return
            
            target_gsp = int(target_str)
            curr_gsp = int(curr_str)
            remaining = target_gsp - curr_gsp
            
            if remaining > 0:
                rem_text = f"{target_name} あと {remaining:,} !!"
                self.remaining_var.set(rem_text)
                self.remaining_label.config(fg="red")
            else:
                achieved_name = target_name[:-2] if target_name.endswith("まで") else target_name
                rem_text = f"🎉 {achieved_name} 達成 !!"
                self.remaining_var.set(rem_text)
                self.remaining_label.config(fg="green")
                
            self.save_gsp_files(f"{curr_gsp:,}", rem_text)
            self.save_gsp_settings()
            
        except:
            self.remaining_var.set("---")
            self.save_gsp_files(self.current_var.get(), "---")
            self.save_gsp_settings()

    def measure_gsp(self):
        if not self.obs_client:
            self.connect_obs()
            if not self.obs_client:
                return
            
        self.measure_btn.config(text="測定中...", state=tk.DISABLED)
        # GUIフリーズを防ぐため別スレッドで実行
        threading.Thread(target=self._measure_gsp_thread, daemon=True).start()

    def _run_ocr(self, frame):
        import easyocr
        import re
        
        # EasyOCRの初期化 (英語モデルのみ・軽量)
        if not hasattr(self, 'ocr_reader'):
            self.ocr_reader = easyocr.Reader(['en'], gpu=True)
            
        # 読み取り範囲の限定 (誤認識防止と高速化)
        roi_char_select = frame[680:780, 1300:1850]
        roi_result_1p = frame[250:500, 200:960]
        
        rois = [roi_char_select, roi_result_1p]
        found_gsp = 0
        
        for roi in rois:
            results = self.ocr_reader.readtext(roi)
            for bbox, text, conf in results:
                text_clean = re.sub(r'[^0-9]', '', text)
                if not text_clean:
                    continue
                
                try:
                    val = int(text_clean)
                    
                    # スマブラの戦闘力は現状1500万台ですが、将来的に増えることも考慮し、
                    # 1億（9桁）以上の数値が出た場合のみ、戦闘力の横にあるアイコン等を
                    # 誤認識してしまっているケース（例: 215,359,441 -> 2億超え）とみなして先頭1桁を削る。
                    if val >= 100000000:
                        val = int(str(val)[1:])
                        
                    if 1000000 <= val < 100000000:
                        found_gsp = val
                        break
                except:
                    pass
                    
            if found_gsp > 0:
                break
                
        return found_gsp

    def _measure_gsp_thread(self):
        try:
            # 1. OBSからスクリーンショット取得 (1920x1080)
            resp_scene = self.obs_client.get_current_program_scene()
            scene_name = resp_scene.current_program_scene_name
            resp_img = self.safe_obs_call(self.obs_client.get_source_screenshot, scene_name, "jpeg", 1920, 1080, 50)
            img_data_base64 = resp_img.image_data.split(",")[1]
            nparr = np.frombuffer(base64.b64decode(img_data_base64), np.uint8)
            frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

            found_gsp = self._run_ocr(frame)
                            
            # 4. GUI更新
            if found_gsp > 0:
                self.root.after(0, lambda: self.current_var.set(f"{found_gsp:,}"))
            else:
                self.root.after(0, lambda: self.current_var.set(""))
                
        except Exception as e:
            print("戦闘力読取エラー:", e)
            self.root.after(0, lambda: self.current_var.set(""))
        finally:
            self.root.after(0, lambda: self.measure_btn.config(text="画面から戦闘力を測定（手動）", state=tk.NORMAL))


    def toggle_replay(self):
        self.update_window_size()
        self.save_gsp_settings()

    def update_window_size(self):
        base_h = 420
        if getattr(self, "gsp_checkbox_var", None) and self.gsp_checkbox_var.get():
            base_h += 150
        if getattr(self, "replay_checkbox_var", None) and self.replay_checkbox_var.get():
            self.replay_frame.pack(fill=tk.X, pady=5)
            base_h += 130
        else:
            if hasattr(self, 'replay_frame'):
                self.replay_frame.pack_forget()
        if self.settings_visible:
            base_h += 100
        self.root.geometry(f"320x{base_h}")

    def toggle_settings(self):
        if self.settings_visible:
            self.settings_frame.pack_forget()
            self.toggle_settings_btn.config(text="▼ OBS設定を表示")
            self.settings_visible = False
        else:
            self.settings_frame.pack(pady=5)
            self.toggle_settings_btn.config(text="▲ OBS設定を隠す")
            self.settings_visible = True
        self.update_window_size()

    def toggle_gsp(self):
        if self.gsp_checkbox_var.get():
            self.gsp_frame.pack(fill=tk.X, pady=5)
        else:
            self.gsp_frame.pack_forget()
        self.save_gsp_settings()
        self.update_window_size()


    def load_gsp_settings(self):
        try:
            with open("gsp_settings.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                self.target_var.set(data.get("target", "16000000"))
                self.current_var.set(data.get("current", ""))
                self.target_name_var.set(data.get("target_name", "魔境まで"))
                self.gsp_checkbox_var.set(data.get("track_gsp", False))
                if self.gsp_checkbox_var.get():
                    self.gsp_frame.pack(fill=tk.X, pady=5)
                
                # Replay Settings
                self.replay_checkbox_var.set(data.get("auto_replay", False))
                self.game_scene_var.set(data.get("game_scene", "Game"))
                self.replay_scene_var.set(data.get("replay_scene", "Replay"))
                if hasattr(self, 'transition_video_var'):
                    self.transition_video_var.set(data.get("transition_video", ""))
                
                # Checkbox UI state is handled in update_window_size which might not be called here directly
                # but update_window_size will be called eventually or we can call it.
        except:
            pass
        self.update_window_size()


    def save_gsp_settings(self):
        data = {
            "target": self.target_var.get(),
            "current": self.current_var.get(),
            "target_name": self.target_name_var.get(),
            "track_gsp": self.gsp_checkbox_var.get(),
            "auto_replay": getattr(self, 'replay_checkbox_var', tk.BooleanVar()).get(),
            "game_scene": getattr(self, 'game_scene_var', tk.StringVar(value="Game")).get(),
            "replay_scene": getattr(self, 'replay_scene_var', tk.StringVar(value="Replay")).get(),
            "transition_video": getattr(self, 'transition_video_var', tk.StringVar(value="")).get()
        }
        try:
            with open("gsp_settings.json", "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception as e:
            print("設定保存失敗:", e)

    def get_score_text(self):
        return f"{self.wins}勝 {self.losses}敗"

    def load_score(self):
        if os.path.exists("score.txt"):
            try:
                with open("score.txt", "r", encoding="utf-8") as f:
                    text = f.read().strip()
                    parts = text.replace("勝", "").replace("敗", "").split()
                    if len(parts) == 2:
                        self.wins = int(parts[0])
                        self.losses = int(parts[1])
            except Exception as e:
                print("スコア読み込み失敗:", e)

    def save_score(self):
        text = self.get_score_text()
        self.score_label.config(text=text)
        try:
            with open("score.txt", "w", encoding="utf-8") as f:
                f.write(text)
        except Exception as e:
            print("スコア保存失敗:", e)

    def reset_score(self):
        self.wins = 0
        self.losses = 0
        self.save_score()
        
        # GUIログのリセット
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.config(state=tk.DISABLED)
        
        # CSVファイルのリセット（空にしてヘッダーのみ書き込む）
        try:
            with open("history.csv", "w", encoding="utf-8") as f:
                f.write("Timestamp,Result,GSP_1P,GSP_2P,Notes\n")
        except Exception as e:
            print("CSVリセット失敗:", e)

    def adjust_score(self, type, amount):
        if type == 'win':
            self.wins = max(0, self.wins + amount)
        else:
            self.losses = max(0, self.losses + amount)
        self.save_score()

    def add_log(self, text):
        """GUIのテキストエリアにログを追記する"""
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert("1.0", text + "\n")
        self.log_text.see("1.0")
        self.log_text.config(state=tk.DISABLED)

    def record_match_result(self, result_type, frame, gsp=None):
        import time
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        log_file = "history.csv"
        
        # GUIログへ表示
        res_str = "勝ち" if result_type == "win" else "負け"
        gsp_str = f" (戦闘力: {gsp:,})" if gsp else ""
        log_msg = f"[{time.strftime('%H:%M:%S')}] 対戦結果: {res_str}{gsp_str}"
        self.root.after(0, lambda: self.add_log(log_msg))
        
        try:
            is_new = not os.path.exists(log_file)
            with open(log_file, "a", encoding="utf-8") as f:
                if is_new:
                    f.write("Timestamp,Result,GSP_1P,GSP_2P,Notes\n")
                gsp_val = gsp if gsp else ""
                f.write(f"{timestamp},{result_type},{gsp_val},, \n")
        except Exception as e:
            print("履歴保存失敗:", e)
            
        try:
            os.makedirs("matches", exist_ok=True)
            img_path = f"matches/{timestamp}_{result_type}.png"
            cv2.imwrite(img_path, frame)
            print(f"リザルト画像を保存しました: {img_path}")
        except Exception as e:
            print("画像保存失敗:", e)

    def connect_obs(self, quiet=False):
        if self.obs_client:
            if not quiet:
                messagebox.showinfo("OBS", "既に接続されています。")
            return
            
        host = self.host_entry.get()
        port = int(self.port_entry.get())
        password = self.pass_entry.get()
        
        try:
            if password:
                self.obs_client = obs.ReqClient(host=host, port=port, password=password)
            else:
                self.obs_client = obs.ReqClient(host=host, port=port)
            
            # 接続テスト
            self.obs_client.get_version()
            self.connect_btn.config(bg="lightgreen", text="OBS接続済")
            self.status_label.config(text="OBSに接続しました", fg="green")
            
        except Exception as e:
            if not quiet:
                messagebox.showerror("OBS接続エラー", f"OBSに接続できませんでした。\nOBSの「ツール -> WebSocketサーバー設定」を確認してください。\n詳細: {e}")
            self.obs_client = None


    def capture_template(self, name):
        if not self.obs_client:
            messagebox.showerror("エラー", "OBSに接続されていません。")
            return
        try:
            resp_scene = self.obs_client.get_current_program_scene()
            scene_name = resp_scene.current_program_scene_name
            resp_img = self.safe_obs_call(self.obs_client.get_source_screenshot, scene_name, "jpeg", 1920, 1080, 100)
            nparr = np.frombuffer(base64.b64decode(resp_img.image_data.split(",")[1]), np.uint8)
            gray = cv2.imdecode(nparr, cv2.IMREAD_GRAYSCALE)
            h, w = gray.shape
            
            if name == "stock":
                # 3-2など数字が変わっても検知できるように、中央の「-」と黒帯だけを非常に狭く切り抜く
                crop = gray[h//2-25:h//2+25, w//2-30:w//2+30]
            elif name == "gameset":
                crop = gray[h//2-100:h//2+100, w//2-300:w//2+300]
            elif name == "rematch":
                crop = gray[h//2-100:h//2+100, w//2-200:w//2+200]
            elif name == "logo":
                crop = gray[h//2-150:h//2+150, w//2-150:w//2+150]
                
            os.makedirs("templates", exist_ok=True)
            cv2.imwrite(f"templates/{name}.png", crop)
            
            # リロード
            if name == "stock": self.stock_template = crop
            elif name == "gameset":
                self.gameset_template_gray = crop
                # オリジナルのgameset(カラー)も更新しておく
                frame_color = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                crop_color = frame_color[h//2-100:h//2+100, w//2-300:w//2+300]
                cv2.imwrite("templates/gameset.png", crop_color)
                self.gameset_template = crop_color
            elif name == "rematch": self.rematch_template = crop
            elif name == "logo": self.logo_template = crop
            
            messagebox.showinfo("成功", f"現在のOBS画面から {name} のテンプレートを撮影しました！")
        except Exception as e:
            messagebox.showerror("エラー", f"撮影失敗: {e}")

    def on_mode_change(self):
        if self.mode_var.get() == "team":
            # チーム戦のときは状態を保存してから機能OFF＆非表示
            self._saved_gsp_state = self.gsp_checkbox_var.get()
            self._saved_replay_state = self.replay_checkbox_var.get()
            self.gsp_checkbox_var.set(False)
            self.replay_checkbox_var.set(False)
            
            self.gsp_checkbox.pack_forget()
            self.kumamate_link.pack_forget()
            self.gsp_frame.pack_forget()
            
            self.replay_checkbox.pack_forget()
            self.replay_frame.pack_forget()
        else:
            # 1on1のときは保存していた状態を復元して表示復活
            if hasattr(self, '_saved_gsp_state'): self.gsp_checkbox_var.set(self._saved_gsp_state)
            if hasattr(self, '_saved_replay_state'): self.replay_checkbox_var.set(self._saved_replay_state)
            
            self.gsp_checkbox.pack(pady=2)
            self.kumamate_link.pack(pady=0)
            if getattr(self, 'gsp_checkbox_var', None) and self.gsp_checkbox_var.get():
                self.gsp_frame.pack(fill=tk.X, pady=5)
                
            self.replay_checkbox.pack(pady=2)
            if getattr(self, 'replay_checkbox_var', None) and self.replay_checkbox_var.get():
                self.replay_frame.pack(fill=tk.X, pady=5)

    def toggle_tracking(self):
        if self.is_running:
            self.is_running = False
            self.start_btn.config(text="勝敗判定開始", bg="SystemButtonFace")
            self.status_label.config(text="停止中", fg="gray")
        else:
            if self.template_1 is None or self.template_2 is None:
                messagebox.showerror("エラー", "テンプレート画像がありません。")
                return
            
            if not self.obs_client:
                self.connect_obs()
                if not self.obs_client:
                    return

            # 自動リプレイがONなら、OBS側の「リプレイバッファ開始」を自動で押す（起動し忘れ防止）
            if getattr(self, 'replay_checkbox_var', None) and self.replay_checkbox_var.get():
                try:
                    # 昨日の配信の最後の試合のゴミが残っていたらここで一掃する
                    self.clear_replays()
                    # すでに起動している場合はエラーが出るので、状態を確認してから起動する
                    status = self.safe_obs_call(self.obs_client.get_replay_buffer_status)
                    if status and not status.output_active:
                        self.safe_obs_call(self.obs_client.start_replay_buffer)
                        print("OBS側のリプレイバッファを自動起動しました")
                except:
                    pass

            self.is_running = True
            self.start_btn.config(text="判定停止", bg="pink")
            self.status_label.config(text="GAMESET 監視中...", fg="blue")
            self.state = "WAITING_GAMESET"
            self.monitor_thread = threading.Thread(target=self.tracking_loop)
            self.monitor_thread.daemon = True
            self.monitor_thread.start()


    def update_instant_replay_source(self):
        try:
            # 1. 録画フォルダを取得
            resp = self.safe_obs_call(self.obs_client.get_record_directory)
            record_dir = resp.record_directory
            
            # 2. フォルダ内の「Replay 」から始まる動画ファイルを探す
            import glob
            import os
            import time
            list_of_files = glob.glob(os.path.join(record_dir, '*'))
            replay_files = [f for f in list_of_files if os.path.basename(f).startswith("Replay") and f.endswith(('.mp4', '.mkv', '.flv', '.mov', '.ts'))]
            
            if not replay_files:
                return
                
            current_time = time.time()
            
            # 3. 前の試合の動画はロード画面（ロゴ検知時）に全削除されるため、ここにある動画はすべて「今の試合の動画」になる
                        
            # 削除後、残っているファイル（＝今の試合中の全撃墜）を古い順（発生順）に並び替え
            current_match_files = [f for f in replay_files if os.path.exists(f)]
            current_match_files.sort(key=os.path.getctime)
            
            # 4. VLCビデオソース用にプレイリストを作成
            playlist_items = []
            transition_path = getattr(self, 'transition_video_var', None)
            trans_file = transition_path.get() if transition_path else ""
            
            for i, f in enumerate(current_match_files):
                # OBSのVLCソースは {"value": "ファイルパス"} の形式を要求する
                playlist_items.append({"value": f, "hidden": False, "selected": False})
                
                # 最後の撃墜動画以外には、間にトランジション動画を挟む！
                if i < len(current_match_files) - 1 and trans_file and os.path.exists(trans_file):
                    playlist_items.append({"value": trans_file, "hidden": False, "selected": False})
            
            # 5. VLCビデオソース(InstantReplay)のプレイリストを更新
            # ※ユーザー側でメディアソースからVLCビデオソースに変更しておく必要がある
            self.safe_obs_call(self.obs_client.set_input_settings, "InstantReplay", {"playlist": playlist_items, "loop": False}, True)
            print(f"リプレイソース（ハイライト）を更新しました！現在のハイライト数: {len(current_match_files)}個")
            
        except Exception as e:
            print("リプレイソースの更新に失敗:", e)


    def verify_stock_numbers(self, gray_frame):
        # 画面中央の帯（数字が出るエリア）を切り抜いて解析する
        mid = gray_frame[420:520, 450:1470]
        # 明るい文字だけを抽出
        _, thresh = cv2.threshold(mid, 200, 255, cv2.THRESH_BINARY)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        has_left = False
        has_right = False
        has_minus = False
        
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            global_x = 450 + x
            
            # 1. マイナス記号の厳密な判定（X座標がど真ん中で、横長であること）
            if 880 <= global_x <= 930 and 90 < w < 130 and 40 < h < 70:
                has_minus = True
            
            # 2. 左右の数字の判定 (数字の「1」は細いので w > 10 に緩和)
            elif w > 10 and h > 40:
                if 450 <= global_x <= 850:
                    has_left = True
                elif 1050 <= global_x <= 1450:
                    has_right = True
                    
        return has_left and has_right and has_minus



    def clear_replays(self):
        try:
            # VLCソースのプレイリストを空にして動画ファイルを手放させる
            try:
                self.safe_obs_call(self.obs_client.set_input_settings, "InstantReplay", {"playlist": []}, True)
            except: pass
            
            # 全てのリプレイ動画を削除
            resp = self.safe_obs_call(self.obs_client.get_record_directory)
            record_dir = resp.record_directory
            import glob
            import os
            list_of_files = glob.glob(os.path.join(record_dir, '*'))
            replay_files = [f for f in list_of_files if os.path.basename(f).startswith("Replay") and f.endswith(('.mp4', '.mkv', '.flv', '.mov', '.ts'))]
            
            for f in replay_files:
                try:
                    os.remove(f)
                    print(f"前試合のリプレイをクリアしました: {f}")
                except Exception as e:
                    pass
        except Exception as e:
            print("リプレイのクリアに失敗:", e)

    def switch_to_replay_scene(self):
        if getattr(self, 'replay_checkbox_var', None) and self.replay_checkbox_var.get():
            print("GAMESETから10秒経過：リプレイ開始！")
            try:
                self.safe_obs_call(self.obs_client.set_current_program_scene, self.replay_scene_var.get())
                # VLCビデオソースを強制的に最初から再生させる
                self.safe_obs_call(self.obs_client.trigger_media_input_action, "InstantReplay", "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART")
            except: pass
            self.is_replay_playing = True
            self.replay_start_time = __import__('time').time()  # ここが超重要！開始時間を記録！
            self.root.after(0, lambda: self.status_label.config(text="リプレイ再生中 (待機中 & 再生中)", fg="purple"))


    def safe_obs_call(self, func, *args, **kwargs):
        with self.obs_lock:
            return func(*args, **kwargs)

    def tracking_loop(self):

        self.is_replay_playing = False
        while self.is_running:
            if not self.cooldown or self.is_replay_playing:
                try:
                    # 常に「ゲーム画面（ライブ）」のシーンを裏で監視し続けます
                    # これにより、OBSの表画面が「リプレイ」に切り替わっていても、裏でロード画面のロゴを検知できます
                    target_scene = self.game_scene_var.get()
                    
                    try:
                        resp_img = self.safe_obs_call(self.obs_client.get_source_screenshot, target_scene, "jpeg", 1920, 1080, 50)
                    except:
                        # 万が一指定シーンが見つからない場合は現在の画面を使う
                        resp_scene = self.obs_client.get_current_program_scene()
                        resp_img = self.safe_obs_call(self.obs_client.get_source_screenshot, resp_scene.current_program_scene_name, "jpeg", 1920, 1080, 50)
                    img_data_base64 = resp_img.image_data.split(",")[1]
                    
                    # Base64からOpenCV画像に変換
                    nparr = np.frombuffer(base64.b64decode(img_data_base64), np.uint8)
                    frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                    

                    height, width, _ = frame.shape
                    
                    # 独立したロゴ検知（リプレイ再生中なら常に探す）
                    if getattr(self, 'is_replay_playing', False):
                        # フェイルセーフ：リプレイ開始から180秒経過していたら強制的に戻す
                        if time.time() - getattr(self, 'replay_start_time', time.time()) > 180.0:
                            print("タイムアウト：強制的にゲーム画面に戻します")
                            force_return = True
                        else:
                            force_return = False
                            
                        logo_detected = False
                        if getattr(self, 'vs_logo_template', None) is not None and not (getattr(self, 'full_replay_var', None) and self.full_replay_var.get()):
                            gray_for_logo = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                            res_logo = cv2.matchTemplate(gray_for_logo, self.vs_logo_template, cv2.TM_CCOEFF_NORMED)
                            score = np.max(res_logo)
                            if score > 0.70:
                                print(f"対戦開始(黄金ロゴ)検知！VS画面を狙って1.5秒待機後に戻します (スコア: {score:.2f})")
                                __import__('time').sleep(1.5)
                                logo_detected = True
                            elif int(time.time() * 10) % 20 == 0:
                                try:
                                    st = self.safe_obs_call(self.obs_client.get_media_input_status, "InstantReplay")
                                    m_state = st.media_state if st else "UNKNOWN"
                                except: m_state = "ERROR"
                                print(f"監視中... 黄金ロゴ一致率: {score:.2f} | リプレイ再生状態: {m_state}")
                                
                        # 動画再生終了判定（再生開始から1秒以降に判定する。VLCのロード時間分だけ待つ）
                        media_ended = False
                        elapsed = time.time() - getattr(self, 'replay_start_time', time.time())
                        if elapsed > 1.0:
                            try:
                                status = self.safe_obs_call(self.obs_client.get_media_input_status, "InstantReplay")
                                if status:
                                    s_val = str(status.media_state)
                                    if s_val in ["OBS_MEDIA_STATE_ENDED", "OBS_MEDIA_STATE_STOPPED", "OBS_MEDIA_STATE_NONE"]:
                                        print(f"リプレイ動画の終了を検知しました (状態: {s_val}, 経過時間: {elapsed:.1f}秒)！ゲームに戻す")
                                        media_ended = True
                            except Exception as e:
                                print(f"終了判定エラー: {e}")

                        if logo_detected or force_return or media_ended:
                            try:
                                self.safe_obs_call(self.obs_client.set_current_program_scene, self.game_scene_var.get())
                            except: pass
                            self.is_replay_playing = False
                            
                            # 次の試合に前の試合のハイライトが混ざらないよう、ここで全削除する！
                            self.clear_replays()
                            
                            self.root.after(0, lambda: self.status_label.config(text="GAMESET 監視中...", fg="blue"))
                    
                    # クールダウン中ならここでストップ（ロゴ検知だけは通す）
                    if self.cooldown:
                        time.sleep(0.5)
                        continue



                    if self.state == "WAITING_GAMESET":
                        # Auto Replay: Stock Check
                        if self.replay_checkbox_var.get() and self.stock_template is not None:
                            if (time.time() - self.last_stock_trigger) > 15:
                                gray_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                                res_st = cv2.matchTemplate(gray_frame, self.stock_template, cv2.TM_CCOEFF_NORMED)
                                if np.max(res_st) > 0.8:
                                    if self.verify_stock_numbers(gray_frame):
                                        print("撃墜検知！（左右数字確認ヨシ）リプレイ保存")
                                        # 撃墜検知から1.5秒待ってから保存する（撃墜後の余韻を動画に含めるため）
                                        def delayed_stock_save():
                                            try: 
                                                self.safe_obs_call(self.obs_client.save_replay_buffer)
                                                # 動画ファイルが完全にHDDに書き込まれるのを待つため、5秒待ってからプレイリストを更新する
                                                threading.Timer(5.0, self.update_instant_replay_source).start()
                                            except: pass
                                        threading.Timer(1.5, delayed_stock_save).start()
                                        self.last_stock_trigger = time.time()
                                        self.root.after(0, lambda: self.status_label.config(text="撃墜検知！リプレイ保存", fg="red"))
                                        log_msg = f"[{time.strftime('%H:%M:%S')}] 自動リプレイ: 撃墜を検知し保存しました"
                                        self.root.after(0, lambda m=log_msg: self.add_log(m))
                                        threading.Timer(3.0, lambda: self.status_label.config(text="GAMESET 監視中...", fg="blue") if self.state == "WAITING_GAMESET" else None).start()


                        # GAMESETの判定を座標（ROI）を絞って行う
                        # 中央付近に出るGAMESETの文字を高速判定
                        if self.gameset_template is not None:
                            # gameset.png を作成した時の切り取り範囲に合わせて少し余裕を持たせたROI
                            search_roi = frame[300:750, 450:1450]
                            res = cv2.matchTemplate(search_roi, self.gameset_template, cv2.TM_CCOEFF_NORMED)
                            _, max_val, _, _ = cv2.minMaxLoc(res)
                            
                            if max_val >= 0.7:
                                print(f"GAMESET検出！ (スコア: {max_val:.2f}) リザルト画面への移行を待機します。")
                                self.state = "WAITING_RESULT"
                                if self.replay_checkbox_var.get():
                                    # GAMESET検知から1.5秒待ってから保存する（スローモーションの余韻を含める）
                                    def delayed_gameset_save():
                                        try: 
                                            self.safe_obs_call(self.obs_client.save_replay_buffer)
                                            # 動画ファイルが完全にHDDに書き込まれるのを待つため、5秒待ってからプレイリストを更新する
                                            threading.Timer(5.0, self.update_instant_replay_source).start()
                                        except: pass
                                    threading.Timer(1.5, delayed_gameset_save).start()
                                    
                                    log_msg = f"[{time.strftime('%H:%M:%S')}] 自動リプレイ: GAMESETを検知し保存しました"
                                    self.root.after(0, lambda m=log_msg: self.add_log(m))
                                    
                                    # 勝敗検知(GSP測定)がOFFの場合のみ、10秒タイマーでリプレイへ遷移する
                                    if getattr(self, 'replay_immediate_var', None) and self.replay_immediate_var.get():
                                        self.switch_to_replay_scene()
                                    else:
                                        if not self.gsp_checkbox_var.get():
                                            threading.Timer(10.0, self.switch_to_replay_scene).start()
                                # GAMESETからリザルト画面に切り替わるまで数秒のラグがあるため、5秒間は判定を無視する
                                self.result_search_start_time = time.time() + 5.0
                                self.result_search_end_time = self.result_search_start_time + 15.0
                                self.detected_wins = 0
                                self.detected_losses = 0
                                self.root.after(0, lambda: self.status_label.config(text="リザルト移行待機中(5秒)...", fg="orange"))
                        
                        # より確実に捉えるため、1秒間に5回(0.2秒間隔)チェックします
                        time.sleep(0.2)
                        continue






                    elif self.state == "WAITING_RESULT":
                        if getattr(self, "replay_only", False):
                            if time.time() > self.result_search_end_time:
                                self.state = "WAITING_GAMESET"
                            time.sleep(0.2)
                            continue

                        # GAMESET直後の戦闘画面での誤検知を防ぐため、最初の数秒は待機する
                        if time.time() < getattr(self, "result_search_start_time", 0):
                            time.sleep(0.2)
                            continue

                        # 待機が終わったらラベルを更新（1回だけ更新するための工夫として、少し強引に判定）
                        if self.status_label.cget("text").startswith("リザルト移行待機中"):
                            self.root.after(0, lambda: self.status_label.config(text="リザルト判定中(15秒)...", fg="orange"))

                        # 15秒経過したかチェック
                        if time.time() > self.result_search_end_time:
                            print("15秒経過したため、GAMESET待機に戻ります。")
                            self.state = "WAITING_GAMESET"
                            self.root.after(0, lambda: self.status_label.config(text="GAMESET 監視中...", fg="blue"))
                            log_msg = f"[{time.strftime('%H:%M:%S')}] 判定失敗。手動で入力してください。"
                            self.root.after(0, lambda: self.add_log(log_msg))
                            continue

                        # リザルト画面（赤と青のカードが並んでいる画面）かどうかをチェックする
                        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
                        
                        # 退出後の「READY FOR THE NEXT BATTLE」カードの帯も拾えるように、彩度(S)と明度(V)の条件を緩める
                        lower_blue = np.array([100, 100, 100])
                        upper_blue = np.array([130, 255, 255])
                        lower_red1 = np.array([0, 100, 100])
                        upper_red1 = np.array([10, 255, 255])
                        lower_red2 = np.array([170, 100, 100])
                        upper_red2 = np.array([180, 255, 255])
                        
                        blue_mask = cv2.inRange(hsv, lower_blue, upper_blue)
                        red_mask = cv2.inRange(hsv, lower_red1, upper_red1) | cv2.inRange(hsv, lower_red2, upper_red2)
                        
                        # 1P (左): x=200~800, y=300~800 の赤
                        red_left = np.sum(red_mask[300:800, 200:800] > 0)
                        # 2P (右): x=1100~1700, y=300~800 の青
                        blue_right = np.sum(blue_mask[300:800, 1100:1700] > 0)
                        
                        # 赤も青も一定数（例: 5000ピクセル）存在しなければ、正式なリザルト画面ではない（放置ポーズなど）とみなして待機を続ける
                        if red_left < 5000 or blue_right < 5000:
                            time.sleep(0.2)
                            continue

                        # 「1位」には必ず黄色の「王冠」と「数字の1」がつくため、黄色ピクセルの数で判定します
                        # キャラクターの髪の毛（金髪）や肌の色を誤検知しないように、王冠の純粋な黄色に絞る
                        lower_yellow = np.array([20, 150, 150])
                        upper_yellow = np.array([35, 255, 255])
                        
                        if self.mode_var.get() == "1on1":
                            # 王冠が出る位置だけにROIを極力絞る
                            # 1P王冠は x=650~760付近に出る
                            mask_1p = cv2.inRange(hsv[0:300, 600:820], lower_yellow, upper_yellow)
                            yellow_1p = np.sum(mask_1p > 0)
                            
                            # 2P王冠は x=1450~1570付近に出る
                            mask_2p = cv2.inRange(hsv[0:300, 1400:1620], lower_yellow, upper_yellow)
                            yellow_2p = np.sum(mask_2p > 0)
                        else:
                            # チーム戦 (2on2) の場合
                            # 左半分 (0~960) に王冠があるか (1P or 2P)
                            mask_1p = cv2.inRange(hsv[0:300, 0:960], lower_yellow, upper_yellow)
                            yellow_1p = np.sum(mask_1p > 0)
                            
                            # 右半分 (960~1920) に王冠があるか (3P or 4P)
                            mask_2p = cv2.inRange(hsv[0:300, 960:1920], lower_yellow, upper_yellow)
                            yellow_2p = np.sum(mask_2p > 0)

                        print(f"[リザルト判定] 1P(左)黄色: {yellow_1p} / 2P(右)黄色: {yellow_2p}")

                        # しきい値を下げ（2000→1500、差分1000→800）、確実に拾えるようにする
                        # 連続ではなく累計でカウントし、アニメーション等でのリセットを防ぐ
                        if yellow_1p > 1500 and yellow_1p > yellow_2p + 800:
                            self.detected_wins += 1
                        elif yellow_2p > 1500 and yellow_2p > yellow_1p + 800:
                            self.detected_losses += 1

                        # 累計3回検知したら確定とする
                        if self.detected_wins >= 3:
                            print("★勝利を検出しました！戦闘力のアニメーション終了を待機します...")
                            self.wins += 1
                            
                            # 戦闘力の数値が変動（ローリング）し終わるまで待機（2秒）
                            time.sleep(2.0)
                            
                            # 最新のフレームを再取得してOCRにかける
                            try:
                                resp_scene = self.obs_client.get_current_program_scene()
                                resp_img = self.safe_obs_call(self.obs_client.get_source_screenshot, resp_scene.current_program_scene_name, "jpeg", 1920, 1080, 50)
                                nparr = np.frombuffer(base64.b64decode(resp_img.image_data.split(",")[1]), np.uint8)
                                final_frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                                found_gsp = self._run_ocr(final_frame)
                            except:
                                final_frame = frame
                                found_gsp = 0
                                
                            if found_gsp > 0:
                                self.root.after(0, lambda g=found_gsp: self.current_var.set(f"{g:,}"))
                                gsp_log = f"[{time.strftime('%H:%M:%S')}] 戦闘力自動測定: 成功 ({found_gsp:,})"
                            else:
                                gsp_log = f"[{time.strftime('%H:%M:%S')}] 戦闘力自動測定: 失敗"
                            self.root.after(0, lambda m=gsp_log: self.add_log(m))
                                
                            self.record_match_result('win', final_frame, found_gsp if found_gsp > 0 else None)
                            self.detected_wins = 0
                            self.root.after(0, self.save_score)
                            self.root.after(0, lambda: self.status_label.config(text="★勝利検出 (1分間クールダウン中)", fg="green"))


                            # 勝敗検知(GSP測定)がONの場合は、測定完了後のこのタイミングでリプレイシーンへ遷移する
                            try:
                                with open("score.txt", "w", encoding="utf-8") as f:
                                    f.write(self.get_score_text())
                            except: pass
                            
                            if getattr(self, 'replay_checkbox_var', None) and self.replay_checkbox_var.get() and self.gsp_checkbox_var.get():
                                if not (getattr(self, 'replay_immediate_var', None) and self.replay_immediate_var.get()):
                                    self.switch_to_replay_scene()
                                
                            self.cooldown = True
                            self.state = "WAITING_GAMESET"
                            threading.Timer(60.0, self.reset_cooldown).start()


                            
                        elif self.detected_losses >= 3:
                            print("★敗北を検出しました！戦闘力のアニメーション終了を待機します...")
                            self.losses += 1
                            
                            # 戦闘力の数値が変動（ローリング）し終わるまで待機（2秒）
                            time.sleep(2.0)
                            
                            try:
                                resp_scene = self.obs_client.get_current_program_scene()
                                resp_img = self.safe_obs_call(self.obs_client.get_source_screenshot, resp_scene.current_program_scene_name, "jpeg", 1920, 1080, 50)
                                nparr = np.frombuffer(base64.b64decode(resp_img.image_data.split(",")[1]), np.uint8)
                                final_frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                                found_gsp = self._run_ocr(final_frame)
                            except:
                                final_frame = frame
                                found_gsp = 0
                                
                            if found_gsp > 0:
                                self.root.after(0, lambda g=found_gsp: self.current_var.set(f"{g:,}"))
                                gsp_log = f"[{time.strftime('%H:%M:%S')}] 戦闘力自動測定: 成功 ({found_gsp:,})"
                            else:
                                gsp_log = f"[{time.strftime('%H:%M:%S')}] 戦闘力自動測定: 失敗"
                            self.root.after(0, lambda m=gsp_log: self.add_log(m))
                                
                            self.record_match_result('loss', final_frame, found_gsp if found_gsp > 0 else None)
                            self.detected_losses = 0
                            self.root.after(0, self.save_score)
                            self.root.after(0, lambda: self.status_label.config(text="★敗北検出 (1分間クールダウン中)", fg="red"))


                            # 勝敗検知(GSP測定)がONの場合は、測定完了後のこのタイミングでリプレイシーンへ遷移する
                            try:
                                with open("score.txt", "w", encoding="utf-8") as f:
                                    f.write(self.get_score_text())
                            except: pass
                            
                            if getattr(self, 'replay_checkbox_var', None) and self.replay_checkbox_var.get() and self.gsp_checkbox_var.get():
                                if not (getattr(self, 'replay_immediate_var', None) and self.replay_immediate_var.get()):
                                    self.switch_to_replay_scene()
                                
                            self.cooldown = True
                            self.state = "WAITING_GAMESET"
                            threading.Timer(60.0, self.reset_cooldown).start()



                        # リザルト判定中も指定頻度でチェック
                        time.sleep(0.2)

                except Exception as e:
                    print("判定エラー:", e)
                    time.sleep(2) # エラー時は少し長めに待機
            else:
                # クールダウン中
                time.sleep(1)

    def reset_cooldown(self):
        print("クールダウン解除。次の判定を待機します。")
        self.cooldown = False
        self.root.after(0, lambda: self.status_label.config(text="GAMESET 監視中...", fg="blue"))

if __name__ == "__main__":
    root = tk.Tk()
    app = SmashTrackerApp(root)
    root.mainloop()
