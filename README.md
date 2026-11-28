# スマブラ対戦トラッカー Web

[公開ページ](https://g-murata.github.io/smash_tracker/)では、現在の戦闘力と目標値を入力して差分を計算できます。

OBSの映像から勝敗や戦闘力を自動で読み取る機能、リプレイの自動保存、配信オーバーレイはWindows版で使えます。

## Windows版の使い方

[Windows版をダウンロード](https://github.com/g-murata/smash_tracker/releases/latest/download/SmashTracker-Windows-x64.zip)し、ZIPをすべて展開して `SmashTracker.exe` を開きます。Pythonとライブラリは同梱されています。OBSを起動してWebSocketサーバーを有効にし、操作画面からOBSに接続してください。

Windows版の操作画面は `http://127.0.0.1:18766/`、OBSブラウザソースは `http://127.0.0.1:18766/overlay` です。別のポートが必要な場合は、同梱の `Start on port 18765.cmd` で18765を指定できます。

## ソースからセットアップ

Python 3.14（64ビット、Tkinter付き）とOBS Studioを用意します。展開したフォルダでPowerShellを開き、初回だけ以下を実行します。

```powershell
py -3.14 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

1. OBSの「ツール」→「WebSocketサーバー設定」でサーバーを有効にします。
2. `Start Smash Tracker Web.cmd` を開きます。ブラウザが開かない場合は `http://127.0.0.1:8765/` を開きます。
3. OBSと同じPCではホストに `127.0.0.1` を使い、ポートとパスワードはOBSの設定に合わせます。OBSの認証がオフならパスワードは空欄です。
4. 「監視・リプレイ設定」でゲームシーン名を合わせ、「OBSに接続」→「監視開始」を押します。

戦闘力の初回測定時に、EasyOCRがモデルをダウンロードする場合があります。終了するには起動ウィンドウを閉じます。

## OBSへのオーバーレイ表示

OBSの配信用シーンに「ブラウザ」ソースを追加し、ゲーム映像より上に置きます。URLはWindows版なら `http://127.0.0.1:18766/overlay`、ソースから起動した場合は `http://127.0.0.1:8765/overlay` です。幅は640、高さは120に設定します。操作画面と同じ戦闘力、目標までの差分、勝敗、勝率が表示されます。

8765で応答しない場合は、起動中のトラッカーを終了して `Start Overlay Preview.cmd` を開きます。こちらはポート18765で起動します。OBSのURLも `http://127.0.0.1:18765/overlay` に変更します。操作画面は `http://127.0.0.1:18765/` です。

## 自動リプレイ

OBSでリプレイバッファを有効にし、リプレイ用シーンに `InstantReplay` という名前のVLCビデオソースを用意します。Web画面でリプレイ用シーン名を指定し、自動リプレイを有効にします。クリップの間に黒画面を挟みたい場合は、同梱の `black_transition.mp4`（ソース版では `engine/black_transition.mp4`）の絶対パスを設定してください。

スコア、設定、対戦履歴、結果画像は `data/` に保存します。リプレイ動画はOBSの録画先に保存されます。
