"""Manual sign-in helper. Account credentials are entered by the user in Chromium.

Run with the collector virtualenv. State stays under LOCALAPPDATA, outside Git.
This tool does not provision GPUs, submit orders, or automate sign-in forms.
"""

import argparse
import json
import os
from pathlib import Path
import queue
import threading
import time
from urllib.parse import urlsplit


PLATFORMS = {
    "autodl": ("AutoDL", "https://www.autodl.com/market/list"),
    "scnet": ("中科曙光 / SCNet", "https://www.scnet.cn/ui/mall/search/resource"),
    "gongji": ("共绩云主机", "https://console.suanli.cn/"),
}
INVENTORY_PATHS = {
    "autodl": {"/api/v1/machine/search", "/api/v1/user/machine/list"},
    "scnet": {"/ac/openapi/v2/resources/accelerators"},
    "gongji": {"/api/deployment/resource/search"},
}
INVENTORY_HOSTS = {
    "autodl": {"www.autodl.com", "api.autodl.com"},
    "scnet": {"www.scnet.cn", "api.scnet.cn"},
    "gongji": {"console.suanli.cn", "openapi.suanli.cn"},
}


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


class BrowserWorker(threading.Thread):
    def __init__(self, data_dir, commands, events, browser_channel=None):
        super().__init__(daemon=True)
        self.data_dir = data_dir
        self.commands = commands
        self.events = events
        self.contexts = {}
        self.observations = {}
        self.stopping = False
        self.browser_channel = browser_channel

    def report(self, provider, message, **extra):
        self.events.put((provider, message, extra))

    def observe(self, provider, response):
        """Keep response shape and counts only; never log headers or raw bodies."""
        parsed = urlsplit(response.url)
        if parsed.hostname not in INVENTORY_HOSTS[provider] or parsed.path not in INVENTORY_PATHS[provider]:
            return
        try:
            value = response.json()
            code = str(value.get("code", ""))
            success = code in {"0", "0000", "Success"} and response.status == 200
            data = value.get("data")
            rows = data if isinstance(data, list) else (data.get("list", data.get("results", [])) if isinstance(data, dict) else [])
            info = {
                "path": parsed.path,
                "http_status": response.status,
                "success": success,
                "row_count": len(rows) if isinstance(rows, list) else 0,
                "observed_at": int(time.time()),
            }
            if rows and isinstance(rows[0], dict):
                info["row_keys"] = sorted(rows[0].keys())
                nested = rows[0].get("machine_base_info")
                if isinstance(nested, dict):
                    info["machine_base_info_keys"] = sorted(nested.keys())
            self.observations[provider] = info
            write_json(self.data_dir / f"{provider}-observation.json", info)
            if success:
                self.report(provider, f"检测到资源查询成功（本页 {info['row_count']} 条），可保存状态。")
        except Exception:
            self.report(provider, "已看到资源请求，响应仍待核对；可以先保存登录状态。")

    def run(self):
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                while not self.stopping:
                    try:
                        action, provider = self.commands.get_nowait()
                    except queue.Empty:
                        if self.contexts:
                            try:
                                context = next(iter(self.contexts.values()))
                                if context.pages:
                                    context.pages[0].wait_for_timeout(100)
                                else:
                                    time.sleep(0.1)
                            except Exception:
                                time.sleep(0.1)
                        else:
                            time.sleep(0.1)
                        continue
                    try:
                        if action == "stop":
                            self.stopping = True
                            break
                        if action == "open":
                            if provider in self.contexts:
                                existing = self.contexts[provider]
                                try:
                                    if existing.pages:
                                        existing.pages[0].bring_to_front()
                                        self.report(provider, "专用浏览器已打开。请在其中完成登录，再点击保存状态。")
                                        continue
                                except Exception:
                                    pass
                                try:
                                    existing.close()
                                except Exception:
                                    pass
                                self.contexts.pop(provider, None)
                            profile = self.data_dir / "profiles" / provider
                            options = {"headless": False, "viewport": {"width": 1280, "height": 850}, "locale": "zh-CN"}
                            if self.browser_channel:
                                options["channel"] = self.browser_channel
                            context = playwright.chromium.launch_persistent_context(str(profile), **options)
                            self.contexts[provider] = context
                            context.on("response", lambda response, selected=provider: self.observe(selected, response))
                            page = context.pages[0] if context.pages else context.new_page()
                            self.report(provider, "请在专用浏览器里手动登录；看到库存后，回到此窗口点击保存状态。")
                            page.goto(PLATFORMS[provider][1], wait_until="domcontentloaded", timeout=45000)
                        elif action == "save":
                            context = self.contexts.get(provider)
                            if context is None:
                                self.report(provider, "请先打开专用浏览器并登录。")
                                continue
                            path = self.data_dir / f"{provider}-state.json"
                            context.storage_state(path=str(path), indexed_db=True)
                            observation = self.observations.get(provider, {})
                            status = {"saved_at": int(time.time()), "inventory_query_seen": bool(observation.get("success"))}
                            write_json(self.data_dir / f"{provider}-status.json", status)
                            self.report(provider, "登录状态已保存到本机。库存读取及线上同步仍待验证。", saved=True)
                        elif action == "close":
                            context = self.contexts.pop(provider, None)
                            if context:
                                context.close()
                            self.report(provider, "浏览器已关闭。已保存的登录文件仍保留在本机。")
                    except Exception as error:
                        self.report(provider, f"操作未完成（{type(error).__name__}）。可重试打开浏览器，或告知助手此错误类型。")
                for context in self.contexts.values():
                    try:
                        context.close()
                    except Exception:
                        pass
        except Exception as error:
            self.report("all", f"浏览器环境启动失败：{type(error).__name__}")


def main():
    import tkinter as tk
    from tkinter import ttk

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=PLATFORMS, default="autodl")
    parser.add_argument("--browser-channel", choices=("msedge", "chrome", "chromium"), default="msedge" if os.name == "nt" else "chromium")
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ["LOCALAPPDATA"]) / "GPU-Stock-Collector")
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    commands, events = queue.Queue(), queue.Queue()
    worker = BrowserWorker(args.data_dir, commands, events, None if args.browser_channel == "chromium" else args.browser_channel)
    worker.start()

    root = tk.Tk()
    root.title("GPU Stock · 采集登录")
    root.geometry("820x590")
    root.minsize(740, 540)
    root.configure(background="#f7f7f7")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TFrame", background="#f7f7f7")
    style.configure("TLabel", background="#f7f7f7", font=("Microsoft YaHei UI", 10))
    style.configure("Title.TLabel", font=("Microsoft YaHei UI", 18, "bold"))
    style.configure("TButton", font=("Microsoft YaHei UI", 10), padding=(12, 8))
    body = ttk.Frame(root, padding=24)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text="登录库存采集", style="Title.TLabel").pack(anchor="w")
    ttk.Label(body, text="在专用浏览器中手动登录；看到资源列表后，点击对应的「保存状态」。", wraplength=740).pack(anchor="w", pady=(8, 16))
    labels = {}
    for provider, (name, _) in PLATFORMS.items():
        frame = ttk.Frame(body, padding=(0, 10))
        frame.pack(fill="x")
        ttk.Label(frame, text=name, font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(6, 4))
        for title, action in (("打开登录", "open"), ("保存状态", "save"), ("关闭浏览器", "close")):
            ttk.Button(row, text=title, command=lambda a=action, p=provider: commands.put((a, p))).pack(side="left", padx=(0, 8))
        labels[provider] = tk.StringVar(value="等待登录。共绩已有 API 接入，只有补充云主机库存时才需要此项。" if provider == "gongji" else "等待登录。")
        ttk.Label(frame, textvariable=labels[provider], wraplength=740).pack(anchor="w")
    ttk.Separator(body).pack(fill="x", pady=12)
    ttk.Label(body, text="登录文件仅保存在本机，不会上传 GitHub 或网页。此窗口只准备授权，尚未开始自动同步。", wraplength=740).pack(anchor="w")
    ttk.Label(body, text=f"保存位置：{args.data_dir}", wraplength=740).pack(anchor="w", pady=(8, 0))

    def poll():
        while True:
            try:
                provider, message, _ = events.get_nowait()
            except queue.Empty:
                break
            if provider == "all":
                for label in labels.values():
                    label.set(message)
            elif provider in labels:
                labels[provider].set(message)
        root.after(150, poll)

    def stop():
        commands.put(("stop", "all"))
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", stop)
    root.after(150, poll)
    root.after(500, lambda: commands.put(("open", args.provider)))
    root.mainloop()
    worker.join(timeout=6)


if __name__ == "__main__":
    main()
