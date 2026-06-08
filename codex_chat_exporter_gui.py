#!/usr/bin/env python3
"""Tkinter GUI for Codex chat exporter."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import codex_chat_exporter as core


class App:
    def __init__(self, args: argparse.Namespace) -> None:
        self.root = tk.Tk()
        self.root.title("Codex Chat Exporter")
        self.root.geometry("980x640")
        self.root.minsize(900, 560)

        self.config_path = args.config.expanduser().resolve()
        self.config_data = core.load_config(self.config_path)

        resolved_codex_home = core.resolve_codex_home(self.config_path, args.codex_home)
        self.codex_home_var = tk.StringVar(value=str(resolved_codex_home))
        self.project_dir_var = tk.StringVar(
            value=str(Path(self.config_data.get("last_project_dir", Path.cwd())).expanduser())
        )
        self.thread_limit_var = tk.StringVar(
            value=str(self.config_data.get("thread_limit", 10))
        )
        self.load_all_var = tk.BooleanVar(
            value=bool(self.config_data.get("thread_load_all", False))
        )
        self.title_var = tk.StringVar()
        self.copy_jsonl_var = tk.BooleanVar(
            value=bool(self.config_data.get("copy_jsonl", True))
        )
        self.status_var = tk.StringVar(value="先选择 Codex 数据目录，然后点“刷新线程列表”。")

        self.entries: list[core.ThreadIndexEntry] = []
        self.total_entries_count = 0

        self.build_ui()
        self.refresh_threads()

    def build_ui(self) -> None:
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        top = ttk.Frame(root, padding=12)
        top.grid(row=0, column=0, sticky="nsew")
        top.columnconfigure(1, weight=1)

        ttk.Label(top, text="Codex 数据目录").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(top, textvariable=self.codex_home_var).grid(
            row=0, column=1, sticky="ew", padx=8, pady=4
        )
        ttk.Button(top, text="选择目录", command=self.pick_codex_home).grid(
            row=0, column=2, padx=4, pady=4
        )
        ttk.Button(top, text="保存配置", command=self.save_current_config).grid(
            row=0, column=3, padx=4, pady=4
        )

        ttk.Label(top, text="项目导出目录").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(top, textvariable=self.project_dir_var).grid(
            row=1, column=1, sticky="ew", padx=8, pady=4
        )
        ttk.Button(top, text="选择目录", command=self.pick_project_dir).grid(
            row=1, column=2, padx=4, pady=4
        )
        ttk.Button(top, text="打开目录", command=self.open_project_dir).grid(
            row=1, column=3, padx=4, pady=4
        )

        main = ttk.Panedwindow(root, orient=tk.VERTICAL)
        main.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        threads_frame = ttk.Frame(main, padding=8)
        threads_frame.columnconfigure(0, weight=1)
        threads_frame.rowconfigure(1, weight=1)
        main.add(threads_frame, weight=4)

        thread_toolbar = ttk.Frame(threads_frame)
        thread_toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Button(thread_toolbar, text="刷新线程列表", command=self.refresh_threads).pack(
            side=tk.LEFT
        )
        ttk.Label(thread_toolbar, text="加载条数").pack(side=tk.LEFT, padx=(12, 4))
        self.limit_entry = ttk.Entry(thread_toolbar, textvariable=self.thread_limit_var, width=8)
        self.limit_entry.pack(side=tk.LEFT)
        self.limit_entry.bind("<Return>", lambda _event: self.refresh_threads())
        ttk.Checkbutton(
            thread_toolbar,
            text="全部",
            variable=self.load_all_var,
            command=self.on_toggle_load_all,
        ).pack(side=tk.LEFT, padx=(6, 8))
        ttk.Label(
            thread_toolbar,
            text="默认 10，可改成任意数字；勾选“全部”时加载全部线程。",
        ).pack(side=tk.LEFT, padx=12)

        columns = ("updated_at", "thread_name", "thread_id")
        self.tree = ttk.Treeview(
            threads_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self.tree.heading("updated_at", text="更新时间")
        self.tree.heading("thread_name", text="标题")
        self.tree.heading("thread_id", text="线程 ID")
        self.tree.column("updated_at", width=180, anchor="w")
        self.tree.column("thread_name", width=280, anchor="w")
        self.tree.column("thread_id", width=420, anchor="w")
        self.tree.grid(row=1, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.on_thread_selected)
        self.tree.bind("<Double-1>", self.on_export_double_click)

        scroll = ttk.Scrollbar(threads_frame, orient="vertical", command=self.tree.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)

        export_frame = ttk.Frame(main, padding=8)
        export_frame.columnconfigure(1, weight=1)
        main.add(export_frame, weight=2)

        ttk.Label(export_frame, text="标题覆盖").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(export_frame, textvariable=self.title_var).grid(
            row=0, column=1, sticky="ew", padx=8, pady=4
        )

        ttk.Checkbutton(
            export_frame,
            text="同时复制原始 jsonl 到 source-jsonl",
            variable=self.copy_jsonl_var,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=8)

        actions = ttk.Frame(export_frame)
        actions.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Button(actions, text="导出当前选中线程", command=self.export_selected).pack(
            side=tk.LEFT
        )
        ttk.Button(actions, text="导出最新线程", command=self.export_latest).pack(
            side=tk.LEFT, padx=8
        )

        status = ttk.Label(
            root,
            textvariable=self.status_var,
            relief=tk.SUNKEN,
            anchor="w",
            padding=(10, 6),
        )
        status.grid(row=2, column=0, sticky="ew")

    def pick_codex_home(self) -> None:
        selected = filedialog.askdirectory(
            title="选择 Codex 数据目录",
            initialdir=self.codex_home_var.get() or str(Path.home()),
        )
        if selected:
            self.codex_home_var.set(selected)

    def pick_project_dir(self) -> None:
        selected = filedialog.askdirectory(
            title="选择项目导出目录",
            initialdir=self.project_dir_var.get() or str(Path.cwd()),
        )
        if selected:
            self.project_dir_var.set(selected)

    def open_project_dir(self) -> None:
        project_dir = Path(self.project_dir_var.get()).expanduser()
        if not project_dir.exists():
            messagebox.showerror("目录不存在", "当前项目导出目录不存在。")
            return
        os.startfile(str(project_dir))

    def save_current_config(self) -> None:
        config = dict(self.config_data)
        config["codex_home"] = self.codex_home_var.get().strip()
        config["last_project_dir"] = self.project_dir_var.get().strip()
        config["thread_limit"] = self.thread_limit_var.get().strip() or "10"
        config["thread_load_all"] = bool(self.load_all_var.get())
        config["copy_jsonl"] = bool(self.copy_jsonl_var.get())
        core.save_config(self.config_path, config)
        self.config_data = config
        self.status_var.set(f"配置已保存到 {self.config_path}")

    def on_toggle_load_all(self) -> None:
        if self.load_all_var.get():
            self.limit_entry.state(["disabled"])
        else:
            self.limit_entry.state(["!disabled"])
        self.refresh_threads()

    def current_thread_limit(self) -> int | None:
        if self.load_all_var.get():
            return None
        return core.parse_limit_value(self.thread_limit_var.get().strip() or "10")

    def refresh_threads(self) -> None:
        try:
            codex_home = Path(self.codex_home_var.get()).expanduser()
            all_entries = core.load_thread_catalog(codex_home)
            self.total_entries_count = len(all_entries)
            limit = self.current_thread_limit()
            self.entries = all_entries if limit is None else all_entries[:limit]
        except Exception as exc:
            self.entries = []
            self.total_entries_count = 0
            self.tree.delete(*self.tree.get_children())
            self.status_var.set(f"读取线程失败: {exc}")
            return

        self.tree.delete(*self.tree.get_children())
        for entry in self.entries:
            self.tree.insert("", tk.END, iid=entry.thread_id, values=(
                entry.updated_at,
                entry.thread_name,
                entry.thread_id,
            ))

        if self.entries:
            first_id = self.entries[0].thread_id
            self.tree.selection_set(first_id)
            self.tree.focus(first_id)
            self.tree.see(first_id)
            self.apply_selected_thread_defaults(first_id)

        loaded_limit = self.current_thread_limit()
        limit_text = "全部" if loaded_limit is None else str(loaded_limit)
        self.status_var.set(
            f"已加载 {len(self.entries)} / {self.total_entries_count} 条线程。当前加载条数设置: {limit_text}"
        )

    def get_selected_thread_id(self) -> str | None:
        selection = self.tree.selection()
        if not selection:
            return None
        return selection[0]

    def apply_selected_thread_defaults(self, thread_id: str) -> None:
        for entry in self.entries:
            if entry.thread_id == thread_id:
                self.title_var.set(entry.thread_name)
                return

    def on_thread_selected(self, _event: object | None = None) -> None:
        thread_id = self.get_selected_thread_id()
        if thread_id:
            self.apply_selected_thread_defaults(thread_id)

    def on_export_double_click(self, _event: object | None = None) -> None:
        self.export_selected()

    def export_latest(self) -> None:
        self.run_export(thread_id=None)

    def export_selected(self) -> None:
        thread_id = self.get_selected_thread_id()
        if not thread_id:
            messagebox.showerror("未选择线程", "请先在上面的列表里选中一条线程。")
            return
        self.run_export(thread_id=thread_id)

    def run_export(self, thread_id: str | None) -> None:
        project_dir_text = self.project_dir_var.get().strip()
        if not project_dir_text:
            messagebox.showerror("缺少目录", "请先选择项目导出目录。")
            return

        try:
            result = core.export_thread_to_directory(
                codex_home=Path(self.codex_home_var.get()).expanduser(),
                project_dir=Path(project_dir_text),
                thread_id=thread_id,
                title=self.title_var.get().strip() or None,
                copy_jsonl=bool(self.copy_jsonl_var.get()),
            )
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))
            self.status_var.set(f"导出失败: {exc}")
            return

        self.save_current_config()
        copied_count = len(result.copied_jsonl_paths)
        self.status_var.set(
            f"导出完成: {result.markdown_path}  消息 {result.message_count} 条，jsonl {copied_count} 个。"
        )
        messagebox.showinfo(
            "导出完成",
            f"Markdown:\n{result.markdown_path}\n\n"
            f"消息数: {result.message_count}\n"
            f"原始 jsonl 复制数: {copied_count}",
        )

    def run(self) -> int:
        self.on_toggle_load_all()
        self.root.mainloop()
        return 0


def launch_gui(args: argparse.Namespace) -> int:
    return App(args).run()
