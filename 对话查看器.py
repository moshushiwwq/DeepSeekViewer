#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DeepSeek 对话查看器

主要修复：打开文件入口、超长对话 RecursionError、加载失败后界面锁死、
API 会话索引错位、流式中文乱码、模型名失效、HTML 注入、时区显示等。
"""

import sys
import os
import re
import json
import uuid
import zipfile
import time
from datetime import datetime, timezone

# WebEngine（Chromium）在本机默认 GPU 上下文创建失败，会导致正文区一片空白
# （loadFinished=False）。必须在导入 QtWebEngine 之前设置：改用软件渲染 + 关闭 sandbox。
# 若用户已显式设置过该变量则尊重用户设置，不覆盖。
os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "--no-sandbox --disable-gpu --disable-gpu-compositing",
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTreeView, QPushButton, QFileDialog, QSplitter, QLineEdit,
    QMessageBox, QStatusBar, QTextEdit, QStackedWidget, QLabel,
    QInputDialog
)
from PyQt6.QtCore import (
    Qt, QThread, pyqtSignal, QTimer, QSettings, QStandardPaths
)
from PyQt6.QtGui import (
    QStandardItemModel, QStandardItem, QFont, QColor, QBrush,
    QShortcut, QKeySequence
)

try:
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    WEBENGINE_AVAILABLE = True
except ModuleNotFoundError:
    WEBENGINE_AVAILABLE = False

try:
    import markdown
    MD_AVAILABLE = True
except ImportError:
    MD_AVAILABLE = False

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

try:
    import keyring
    KEYRING_AVAILABLE = True
except ImportError:
    KEYRING_AVAILABLE = False

# ==================== DeepSeek 品牌色 ====================
BRAND = "#4d6bfe"
BRAND_HOVER = "#3d5af0"
BG_SIDEBAR = "#f9f9f9"
BG_MAIN = "#ffffff"
BORDER = "#f0f0f0"
TEXT_PRIMARY = "#1f1f1f"
TEXT_SECONDARY = "#6b6b6b"
USER_BUBBLE = "#eff6ff"
CODE_BG = "#f6f7f9"

# DeepSeek 官方现行模型 ID：
#   - deepseek-chat / deepseek-reasoner 已于 2026-07-24 停用；
#   - deepseek-v4-flash 自 2026-09-10 起退役，仅被临时路由，官方推荐改用 deepseek-flash。
DEFAULT_MODEL = "deepseek-flash"

# 设置里可能残留的旧模型名 → 自动迁移到现行名，避免继续调用已退役的别名
LEGACY_MODELS = {
    "deepseek-chat": "deepseek-flash",
    "deepseek-reasoner": "deepseek-flash",
    "deepseek-v4-flash": "deepseek-flash",
    "deepseek-v4-flash-vision-exp": "deepseek-flash",
}

# API Key 存储位置（系统钥匙串）
KEYRING_SERVICE = "DeepSeekViewer"
KEYRING_USER = "deepseek_api_key"

# ==================== 全局样式 ====================
STYLESHEET = f"""
QMainWindow {{ background-color: {BG_MAIN}; }}
QWidget {{
    font-family: -apple-system, "PingFang SC", "Microsoft YaHei", "Segoe UI", "Helvetica Neue", sans-serif;
    font-size: 10.5pt; color: {TEXT_PRIMARY};
}}
QWidget#leftPanel {{
    background-color: {BG_SIDEBAR};
    border: none; border-right: 1px solid {BORDER};
}}
QWidget#rightPanel {{ background-color: {BG_MAIN}; }}
QLabel#logoLabel {{
    color: {BRAND}; font-size: 17pt; font-weight: 700;
    letter-spacing: 0.3px; padding: 0;
}}
QLabel#logoSub {{ color: #9b9b9b; font-size: 9pt; font-weight: 400; }}
QPushButton {{
    background-color: {BRAND}; color: #ffffff; border: none;
    padding: 9px 18px; border-radius: 20px;
    font-size: 10.5pt; font-weight: 500;
}}
QPushButton:hover {{ background-color: {BRAND_HOVER}; }}
QPushButton:pressed {{ background-color: #2d47d8; }}
QPushButton#newChatBtn {{
    background-color: {BRAND}; color: #ffffff; border: none;
    border-radius: 16px; min-width: 32px; max-width: 32px;
    min-height: 32px; max-height: 32px;
    font-size: 16pt; font-weight: 300; padding: 0;
}}
QPushButton#newChatBtn:hover {{ background-color: {BRAND_HOVER}; }}
QPushButton#openBtn {{
    background-color: #ececf1; color: #4b4b4b; border: none;
    border-radius: 16px; min-width: 32px; max-width: 32px;
    min-height: 32px; max-height: 32px;
    font-size: 13pt; font-weight: 400; padding: 0;
}}
QPushButton#openBtn:hover {{ background-color: #e0e0e8; }}
QPushButton#backBtn {{
    background-color: transparent; color: {TEXT_SECONDARY};
    border: none; padding: 6px 10px; border-radius: 8px;
    font-size: 10pt; font-weight: 400; text-align: left;
}}
QPushButton#backBtn:hover {{ background-color: #ececec; color: {TEXT_PRIMARY}; }}
QPushButton#collapseBtn {{
    background-color: transparent; color: #9b9b9b;
    border: none; padding: 6px 10px; border-radius: 8px;
    font-size: 10pt; font-weight: 400;
}}
QPushButton#collapseBtn:hover {{ background-color: #f5f5f5; color: {TEXT_PRIMARY}; }}
QPushButton#minBtn {{
    background-color: transparent; color: #6b6b6b; border: none;
    border-radius: 6px; padding: 0;
    font-size: 14pt; font-weight: bold;
    min-width: 30px; max-width: 30px;
    min-height: 26px; max-height: 26px;
}}
QPushButton#minBtn:hover {{ background: #f0f0f0; color: #1f1f1f; }}
QPushButton#sendBtn {{
    background-color: {BRAND}; color: #ffffff; border: none;
    border-radius: 18px; min-width: 36px; max-width: 36px;
    min-height: 36px; max-height: 36px;
    font-size: 14pt; font-weight: 600; padding: 0;
}}
QPushButton#sendBtn:hover {{ background-color: {BRAND_HOVER}; }}
QPushButton#sendBtn:disabled {{ background-color: #d0d3d9; }}
QWidget#inputBar {{ background-color: {BG_MAIN}; border-top: 1px solid {BORDER}; }}
QLineEdit#chatInput {{
    background-color: #f5f5f5; border: 1px solid #e5e5e5;
    border-radius: 20px; padding: 10px 18px;
    font-size: 10.5pt; color: {TEXT_PRIMARY};
    selection-background-color: {BRAND};
}}
QLineEdit#chatInput:focus {{ border-color: {BRAND}; background-color: #ffffff; }}
QTreeView {{
    background-color: transparent; border: none; outline: none;
    font-size: 10.5pt; padding: 2px; color: {TEXT_PRIMARY};
}}
QTreeView::item {{ padding: 8px 10px; border-radius: 8px; margin: 1px 0; }}
QTreeView::item:hover {{ background-color: #ececec; }}
QTreeView::item:selected {{ background-color: #e6e8ec; color: {TEXT_PRIMARY}; }}
QTreeView::branch {{ background: transparent; }}
QStatusBar {{
    background-color: {BG_MAIN}; color: #9b9b9b;
    font-size: 9.5pt; padding: 6px 16px; border-top: 1px solid {BORDER};
}}
QTextEdit {{ background-color: {BG_MAIN}; border: none; padding: 20px 28px; font-size: 11pt; }}
QSplitter::handle {{ background-color: {BORDER}; width: 1px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #d9d9d9; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #bdbdbd; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
"""

# ==================== DeepSeek 鲸鱼 logo SVG ====================
DEEPSEEK_WHALE_SVG = """<svg viewBox="0 0 27 24" xmlns="http://www.w3.org/2000/svg" fill="currentColor">
<path d="M26.5542 4.34393C26.2719 4.20592 26.1506 4.46928 25.9856 4.60268C25.9292 4.64581 25.8815 4.70216 25.8338 4.75391C25.4215 5.19438 24.9396 5.48361 24.3105 5.44911C23.3905 5.39736 22.605 5.68659 21.9104 6.39041C21.7626 5.52271 21.2721 5.00462 20.5258 4.67226C20.1353 4.49976 19.7403 4.32668 19.4666 3.95119C19.2757 3.68381 19.2234 3.38595 19.1279 3.09211C19.0669 2.91501 19.0066 2.73388 18.8024 2.7034C18.5811 2.6689 18.4942 2.85463 18.4074 3.00989C18.0601 3.6447 17.9255 4.34393 17.9388 5.05235C17.9692 6.64572 18.642 7.91478 19.9789 8.81756C20.1307 8.92106 20.1698 9.02457 20.1221 9.1758C20.0307 9.48688 19.9226 9.78876 19.8271 10.0998C19.7662 10.2982 19.6753 10.3419 19.4626 10.2551C18.7288 9.94862 18.0952 9.49493 17.5351 8.94694C16.5846 8.02749 15.7249 7.01258 14.6531 6.21791C14.4013 6.03218 14.1494 5.85967 13.8889 5.69522C12.7952 4.63316 14.0321 3.76086 14.3185 3.65736C14.618 3.54925 14.4225 3.17779 13.4548 3.18239C12.487 3.18642 11.6015 3.51073 10.4727 3.94256C10.3077 4.00754 10.1341 4.05469 9.95637 4.09379C8.93227 3.89944 7.86849 3.85631 6.75755 3.98167C4.66564 4.21455 2.99464 5.20358 1.7664 6.89183C0.290908 8.92106 -0.0564026 11.2269 0.368535 13.6316C0.815324 16.1663 2.10911 18.2645 4.09695 19.905C6.15838 21.6059 8.53263 22.4397 11.2415 22.2799C12.8867 22.185 14.7181 21.9648 16.7841 20.2161C17.3051 20.4755 17.8519 20.579 18.7587 20.6566C19.4574 20.7216 20.1302 20.6221 20.6511 20.514C21.4671 20.3415 21.4107 19.5859 21.1157 19.4473C18.7242 18.3335 19.2492 18.7866 18.772 18.4198C19.987 16.9822 21.8431 14.4269 22.4158 10.9474C22.4722 10.5633 22.5441 10.0222 22.5355 9.71114C22.5309 9.52138 22.5746 9.44778 22.7913 9.42593C23.3905 9.35693 23.9718 9.19305 24.506 8.89921C26.0557 8.05279 26.6808 6.6624 26.828 4.996C26.8498 4.74126 26.8234 4.47791 26.5542 4.34393Z"/>
</svg>"""

# ==================== HTML 清洗（防止导出文件里的脚本被执行） ====================
_RE_DANGEROUS_TAG = re.compile(
    r"<\s*(script|iframe|frame|object|embed|style|link|meta|form|base)\b[^>]*>.*?<\s*/\s*\1\s*>"
    r"|<\s*(script|iframe|frame|object|embed|style|link|meta|form|base)\b[^>]*?/?>",
    re.IGNORECASE | re.DOTALL,
)
_RE_EVENT_ATTR = re.compile(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
_RE_JS_URL = re.compile(r"(href|src)\s*=\s*(\"|')\s*javascript:[^\"']*(\"|')", re.IGNORECASE)


def sanitize_html(html: str) -> str:
    html = _RE_DANGEROUS_TAG.sub("", html)
    html = _RE_EVENT_ATTR.sub("", html)
    html = _RE_JS_URL.sub(r'\1="#"', html)
    return html


def parse_iso(ts):
    """把导出文件里的 ISO 时间串解析为带时区的 datetime，失败返回 None。"""
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except Exception:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def to_local(dt):
    if dt is None:
        return None
    return dt.astimezone()


def estimate_tokens(text):
    """粗略估算 token 数：CJK 约 1.3 token/字，其余约 4 字符/token。

    只用于本地裁剪上下文的预算控制，不追求与官方 tokenizer 完全一致。
    """
    if not text:
        return 0
    cjk = sum(
        1 for ch in text
        if '\u4e00' <= ch <= '\u9fff' or '\u3400' <= ch <= '\u4dbf'
        or '\u3040' <= ch <= '\u30ff' or '\uac00' <= ch <= '\ud7af'
    )
    other = len(text) - cjk
    return int(cjk * 1.3 + other / 4) + 4   # 每条消息预留少量结构开销


# 单次请求发给 API 的上下文 token 预算（可在设置里用 max_context_tokens 覆盖）
DEFAULT_MAX_CONTEXT_TOKENS = 60000


# ==================== 对话数据模型 ====================
def fragments_to_messages(fragments, ts=None):
    """把新版/旧版通用的 fragments 列表解析成 (role, content, ts) 三元组。

    DeepSeek v2 的 mapping 节点与 v3 的 chat_sessions 消息用的都是同一种
    fragments 结构（THINK / REQUEST / RESPONSE / 工具调用等），这里统一处理，
    两种导出格式共用，避免重复逻辑。
    """
    think, resp, req = [], [], []
    for frag in fragments or []:
        if isinstance(frag, dict):
            ft, fc = frag.get('type'), frag.get('content', '')
            fc = fc if isinstance(fc, str) else (json.dumps(fc, ensure_ascii=False)
                                                 if isinstance(fc, (dict, list)) else str(fc))
            if ft == 'THINK':
                think.append(fc)
            elif ft == 'REQUEST':
                req.append(fc)
            elif ft == 'RESPONSE':
                resp.append(fc)
            elif ft in ('TOOL_SEARCH', 'TOOL_OPEN', 'TOOL_FIND', 'READ_LINK',
                        'CONTENT_RISK', 'FILE', 'PARTIAL_FILE_READ'):
                # 工具/搜索/文件类片段不属于对话正文，查看器里跳过。
                continue
            else:
                resp.append(fc)
        elif isinstance(frag, str):
            resp.append(frag)
    result = []
    if think:
        result.append(('THINK', '\n'.join(think).strip(), ts))
    if req:
        result.append(('REQUEST', '\n'.join(req).strip(), ts))
    if resp:
        result.append(('RESPONSE', '\n'.join(resp).strip(), ts))
    return result


class ConversationModel:
    def __init__(self, data):
        self.id = data.get('id')
        self.title = data.get('title', '无标题')
        self.inserted_at = data.get('inserted_at')
        self.updated_at = data.get('updated_at')
        self.mapping = data.get('mapping') or {}
        self.messages = []

    @classmethod
    def from_v3_session(cls, data):
        """从 DeepSeek v3 导出格式（chat_sessions/*.json）构造会话。

        v3 的每条消息自带 role + fragments，不再需要 mapping 树遍历：
        按 messages 数组顺序把 fragments 解析成三元组即可。
        """
        conv = cls(data)
        for msg in data.get('messages') or []:
            if not isinstance(msg, dict):
                continue
            ts = msg.get('inserted_at')
            conv.messages.extend(fragments_to_messages(msg.get('fragments') or [], ts))
        # 若整条会话没有任何可显示正文，保留一个空标题占位，避免被当作无效会话丢弃。
        if not conv.messages:
            conv.messages = []
        return conv

    def parse_messages(self):
        if self.messages:
            return self.messages
        if not isinstance(self.mapping, dict) or not self.mapping:
            return []

        # 起点：优先 'root'；导出的 mapping 没有 root 时，用「父节点不在表里」的节点兜底
        starts = []
        root = self.mapping.get('root')
        if isinstance(root, dict):
            starts.append('root')
        else:
            for nid, node in self.mapping.items():
                if not isinstance(node, dict):
                    continue
                parent = node.get('parent')
                if not parent or parent not in self.mapping:
                    starts.append(nid)
            starts.sort()

        # 迭代式遍历：原实现用递归，长对话会 RecursionError 导致整个文件加载失败
        visited = set()
        stack = [(nid, 0) for nid in reversed(starts)]
        while stack:
            nid, depth = stack.pop()
            if nid in visited or depth > 10000:
                continue
            visited.add(nid)
            node = self.mapping.get(nid)
            if not isinstance(node, dict):
                continue

            msg = node.get('message')
            if isinstance(msg, dict):
                ts = msg.get('inserted_at', None)
                self.messages.extend(
                    fragments_to_messages(msg.get('fragments') or [], ts)
                )

            children = node.get('children') or []
            for cid in reversed(children):
                if cid in self.mapping and cid not in visited:
                    stack.append((cid, depth + 1))
        return self.messages


# ==================== 后台加载线程 ====================
class LoaderThread(QThread):
    # 不能命名为 finished，否则会覆盖 QThread 自带的 finished 信号
    loaded = pyqtSignal(list, dict, str)
    failed = pyqtSignal(str)
    progress = pyqtSignal(str)

    def __init__(self, filename):
        super().__init__()
        self.filename = filename

    def run(self):
        try:
            items = []       # 待构造成 ConversationModel 的原始数据
            is_v3 = False    # DeepSeek v3 导出格式：manifest.json + chat_sessions/*.json

            if self.filename.lower().endswith('.zip'):
                self.progress.emit(f"正在从压缩包读取 {os.path.basename(self.filename)} ...")
                with zipfile.ZipFile(self.filename, 'r') as zf:
                    names = zf.namelist()
                    # 旧格式：单个 conversations.json（数组 + mapping 树）
                    target = next(
                        (n for n in names if os.path.basename(n) == 'conversations.json'),
                        None,
                    )
                    if target:
                        data = json.loads(zf.read(target).decode('utf-8'))
                        if not isinstance(data, list):
                            raise ValueError("conversations.json 根元素应为数组")
                        items = data
                    else:
                        # 新格式 v3：chat_sessions/*.json，每个文件是一段会话
                        sessions = sorted(
                            n for n in names
                            if n.startswith('chat_sessions/') and n.lower().endswith('.json')
                        )
                        if not sessions:
                            raise ValueError(
                                "压缩包中未找到 conversations.json 或 chat_sessions/*.json"
                            )
                        is_v3 = True
                        self.progress.emit(f"检测到新版导出格式，共 {len(sessions)} 段对话...")
                        for sn in sessions:
                            try:
                                obj = json.loads(zf.read(sn).decode('utf-8'))
                                if isinstance(obj, dict):
                                    items.append(obj)
                            except Exception:
                                continue
            else:
                self.progress.emit(f"正在读取 {os.path.basename(self.filename)} ...")
                with open(self.filename, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if isinstance(data, list):
                    items = data
                elif isinstance(data, dict) and isinstance(data.get('messages'), list):
                    # 单个 v3 会话文件
                    is_v3 = True
                    items = [data]
                else:
                    raise ValueError("无法识别的对话文件格式（应为数组或含 messages 的对象）")

            self.progress.emit("正在解析对话...")
            convs, cdict = [], {}
            total = len(items)
            for idx, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                try:
                    c = ConversationModel.from_v3_session(item) if is_v3 else ConversationModel(item)
                    if not is_v3:
                        c.parse_messages()
                except Exception:
                    c = ConversationModel(item)
                    c.messages = []
                convs.append(c)
                if c.id is not None:
                    cdict[c.id] = c
                if idx % 20 == 0:
                    self.progress.emit(f"解析中... {idx + 1}/{total}")

            convs.sort(key=self._sort_key, reverse=True)
            self.loaded.emit(convs, cdict, self.filename)
        except Exception as e:
            self.failed.emit(f"加载失败: {e}")

    @staticmethod
    def _sort_key(conv):
        dt = parse_iso(conv.inserted_at)
        return to_local(dt) if dt else datetime.min.replace(tzinfo=timezone.utc)


# ==================== API 流式对话线程 ====================
class ChatThread(QThread):
    chunk = pyqtSignal(str, str)
    done = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, api_key, messages, model=DEFAULT_MODEL):
        super().__init__()
        self.api_key = api_key
        self.messages = messages
        self.model = model or DEFAULT_MODEL
        self._stop = False
        self._response = None   # 持有响应对象，stop() 时用它真正打断阻塞的 iter_lines()

    def stop(self):
        """请求停止。仅置标志位不足以打断阻塞中的 iter_lines()，必须同时关闭底层连接。"""
        self._stop = True
        resp = self._response
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass

    def run(self):
        if not REQUESTS_AVAILABLE:
            self.error.emit("缺少 requests 库，请执行：pip install requests")
            return
        url = "https://api.deepseek.com/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        payload = {
            "model": self.model,
            "messages": self.messages,
            "stream": True,
            "thinking": {"type": "enabled"},
            "reasoning_effort": "high",
        }
        try:
            with requests.post(url, headers=headers, json=payload, stream=True, timeout=120) as r:
                self._response = r   # 让 stop() 能关闭连接，打断阻塞读取
                if r.status_code != 200:
                    self.error.emit(f"HTTP {r.status_code}: {r.text[:500]}")
                    return
                # 不用 iter_lines(decode_unicode=True)：SSE 响应头常不带 charset，
                # requests 会按 ISO-8859-1 解码，中文全部变乱码。这里自己按 UTF-8 解。
                for raw in r.iter_lines():
                    if self._stop:
                        return
                    if not raw:
                        continue
                    if isinstance(raw, bytes):
                        line = raw.decode("utf-8", "replace").strip()
                    else:
                        line = str(raw).strip()
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        obj = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                    content = delta.get("content")
                    if reasoning:
                        self.chunk.emit("think", reasoning)
                    if content:
                        self.chunk.emit("content", content)
            if not self._stop:
                self.done.emit()
        except requests.exceptions.Timeout:
            # 主动停止导致的读取中断不算错误，不再弹框打扰用户
            if not self._stop:
                self.error.emit("请求超时，请检查网络或稍后重试")
        except requests.exceptions.ConnectionError:
            if not self._stop:
                self.error.emit("网络连接失败，请检查网络")
        except Exception as e:
            if not self._stop:
                self.error.emit(f"请求异常: {e}")
        finally:
            self._response = None


# ==================== 主窗口 ====================
class ConversationViewer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("DeepSeek 对话查看器")
        self.setStyleSheet(STYLESHEET)
        self.setAcceptDrops(True)

        self.settings = QSettings("DeepSeekViewer", "AppState")
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪")

        self.conversations = []
        self.conv_dict = {}
        self.loader_thread = None
        self._threads = []               # 运行中的线程强引用：防止被 GC 提前销毁导致崩溃
        self._load_token = 0
        self.left_panel_visible = True
        self.left_width_cache = 260
        self.current_conv_id = None
        self.current_file = None
        self.view_mode = "list"          # list / questions / chat

        # ---- API 对话状态 ----
        self.chat_thread = None
        self.api_history = []            # [{"id":..., "title":..., "messages":[...]}]
        self.api_messages = []
        self.api_conv_title = "新对话"
        self.current_api_id = None       # 用唯一 id 定位，避免索引错位
        self.current_file_conv = None
        self._dirty = False              # 本次会话是否真的发过消息（避免只浏览就把文件对话写进历史）
        self._last_render_ts = 0.0
        self._stream_mode = False         # 正在流式输出
        self._live_ready = False          # 流式页面已加载，可以做局部更新

        saved_model = self.settings.value("model", DEFAULT_MODEL) or DEFAULT_MODEL
        self.model_name = LEGACY_MODELS.get(saved_model, saved_model)
        self._load_history()

        self._build_ui()
        self._rebuild_list()
        self.restore_geometry()
        self.show_list(placeholder=True)
        QTimer.singleShot(100, self.load_last_file)

    # ========== UI 构建 ==========
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ===== 左侧面板 =====
        self.left_panel = QWidget()
        self.left_panel.setObjectName("leftPanel")
        self.left_panel.setMinimumWidth(220)
        self.left_panel.setMaximumWidth(400)
        left_layout = QVBoxLayout(self.left_panel)
        left_layout.setContentsMargins(14, 16, 14, 12)
        left_layout.setSpacing(10)

        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(2, 0, 0, 0)
        logo_row.setSpacing(6)
        logo_box = QVBoxLayout()
        logo_box.setSpacing(0)
        logo_main = QLabel("DeepSeek")
        logo_main.setObjectName("logoLabel")
        logo_sub = QLabel("对话查看器")
        logo_sub.setObjectName("logoSub")
        logo_box.addWidget(logo_main)
        logo_box.addWidget(logo_sub)
        logo_row.addLayout(logo_box)
        logo_row.addStretch()

        self.open_btn = QPushButton("📂")
        self.open_btn.setObjectName("openBtn")
        self.open_btn.setToolTip("打开 conversations.json 或导出的 .zip（Ctrl+O）")
        self.open_btn.clicked.connect(self.open_file_dialog)
        logo_row.addWidget(self.open_btn)

        self.new_btn = QPushButton("＋")
        self.new_btn.setObjectName("newChatBtn")
        self.new_btn.setToolTip("新建 API 对话")
        self.new_btn.clicked.connect(self.new_api_chat)
        logo_row.addWidget(self.new_btn)
        left_layout.addLayout(logo_row)

        self.back_btn = QPushButton("← 返回对话列表")
        self.back_btn.setObjectName("backBtn")
        self.back_btn.clicked.connect(self.go_back)
        self.back_btn.setVisible(False)
        left_layout.addWidget(self.back_btn)

        self.left_stack = QStackedWidget()
        self.left_stack.setStyleSheet("QStackedWidget { background: transparent; }")

        # page 0：统一列表（API 会话 + 文件对话）
        self.api_list_view = QTreeView()
        self.api_list_view.setHeaderHidden(True)
        self.api_list_view.clicked.connect(self.on_list_selected)
        self.left_stack.addWidget(self.api_list_view)

        # page 1：当前对话的问题导航
        self.question_view = QTreeView()
        self.question_view.setHeaderHidden(True)
        self.question_view.clicked.connect(self.on_question_selected)
        self.left_stack.addWidget(self.question_view)

        left_layout.addWidget(self.left_stack)

        # ===== 右侧面板 =====
        right_panel = QWidget()
        right_panel.setObjectName("rightPanel")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(16, 10, 16, 10)
        self.collapse_btn = QPushButton("« 收起侧栏")
        self.collapse_btn.setObjectName("collapseBtn")
        self.collapse_btn.clicked.connect(self.toggle_left_panel)
        top_bar.addWidget(self.collapse_btn)
        top_bar.addStretch()

        self.min_btn = QPushButton("—")
        self.min_btn.setObjectName("minBtn")
        self.min_btn.setToolTip("最小化")
        self.min_btn.clicked.connect(self.showMinimized)
        top_bar.addWidget(self.min_btn)
        right_layout.addLayout(top_bar)

        if WEBENGINE_AVAILABLE:
            self.content_view = QWebEngineView()
            self.content_view.setAcceptDrops(False)
            self.content_view.loadFinished.connect(self._on_page_load_finished)
            self.content_view.setHtml("<body style='background:#ffffff; margin:0;'></body>")
        else:
            self.content_view = QTextEdit()
            self.content_view.setReadOnly(True)
            self.content_view.setAcceptDrops(False)
            QTimer.singleShot(200, lambda: QMessageBox.information(
                self, "提示", "未检测到 PyQt6-WebEngine，将使用纯文本模式。\n"
                "pip install PyQt6-WebEngine 可获得最佳效果"))
        right_layout.addWidget(self.content_view, 1)

        # 输入区
        self.input_bar = QWidget()
        self.input_bar.setObjectName("inputBar")
        input_layout = QHBoxLayout(self.input_bar)
        input_layout.setContentsMargins(20, 10, 20, 14)
        input_layout.setSpacing(10)

        self.chat_input = QLineEdit()
        self.chat_input.setObjectName("chatInput")
        self.chat_input.setPlaceholderText("给 DeepSeek 发送消息…")
        self.chat_input.returnPressed.connect(self.send_api_message)
        input_layout.addWidget(self.chat_input, 1)

        self.send_btn = QPushButton("↑")
        self.send_btn.setObjectName("sendBtn")
        self.send_btn.clicked.connect(self.send_api_message)
        input_layout.addWidget(self.send_btn)

        self.input_bar.setVisible(False)
        right_layout.addWidget(self.input_bar)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.left_panel)
        self.splitter.addWidget(right_panel)
        self.splitter.setSizes([260, 1040])
        self.splitter.setHandleWidth(1)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        main_layout.addWidget(self.splitter)

        # 快捷键
        self.shortcut_open = QShortcut(QKeySequence("Ctrl+O"), self)
        self.shortcut_open.activated.connect(self.open_file_dialog)
        self.shortcut_browse = QShortcut(QKeySequence("Ctrl+L"), self)
        self.shortcut_browse.activated.connect(self.go_back)
        self.shortcut_key = QShortcut(QKeySequence("Ctrl+Shift+K"), self)
        self.shortcut_key.activated.connect(self.change_api_key)

    # ========== 窗口位置大小记忆 ==========
    def restore_geometry(self):
        # 默认窗口大小 = 屏幕可用区的一半（宽、高各 1/2），居中显示。
        # 不再读取 window_geometry：saveGeometry() 是 Qt 二进制格式，
        # 之前用 QDataStream 读前两个 int 当坐标会得到 -21845 之类的垃圾值，
        # 把窗口挪到屏幕外，导致进程在运行但界面看不见（像"打不开"）。
        screen = QApplication.primaryScreen()
        sg = screen.availableGeometry() if screen else None
        if sg is not None:
            w = max(400, sg.width() // 2)
            h = max(300, sg.height() // 2)
        else:
            w, h = 640, 360
        self.resize(w, h)
        if sg is not None:
            self.move(sg.x() + (sg.width() - w) // 2,
                      sg.y() + (sg.height() - h) // 2)

    def closeEvent(self, event):
        self.settings.setValue("window_geometry", self.saveGeometry())
        self._stop_chat_thread()
        self._commit_current()
        self._save_history()
        super().closeEvent(event)

    # ========== 拖拽打开 ==========
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith((".json", ".zip")):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith((".json", ".zip")):
                event.acceptProposedAction()
                self.do_load_file(path)
                return
        event.ignore()

    # ========== 打开文件 ==========
    def open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "打开对话导出文件", os.path.expanduser("~"),
            "对话导出 (*.json *.zip);;所有文件 (*)",
        )
        if path:
            self.do_load_file(path)

    def load_last_file(self):
        last_path = self.settings.value("last_file", "")
        if last_path and os.path.isfile(last_path):
            self.do_load_file(last_path)
        elif os.path.exists("conversations.json"):
            self.do_load_file("conversations.json")

    def do_load_file(self, filename):
        # 递增令牌：旧线程迟到的结果/错误一律丢弃，不再用 terminate() 硬杀线程
        self._load_token += 1
        token = self._load_token
        self.status_bar.showMessage("加载中...")

        thread = LoaderThread(filename)
        thread.progress.connect(
            lambda msg, tk=token: self.status_bar.showMessage(msg) if tk == self._load_token else None
        )
        thread.loaded.connect(
            lambda convs, cdict, fn, tk=token: self._on_loaded(tk, convs, cdict, fn)
        )
        thread.failed.connect(
            lambda msg, tk=token: self._on_load_failed(tk, msg)
        )
        self.loader_thread = thread
        self._track_thread(thread)   # 旧线程未结束时也不被 GC 销毁
        thread.start()

    def _on_loaded(self, token, convs, cdict, filename):
        if token != self._load_token:
            return
        self.conversations, self.conv_dict = convs, cdict
        self.current_file = filename
        self.save_last_file(filename)
        self._rebuild_list()
        # 换了文件后，原来正在浏览的对话已经不在新文件里了，回到列表
        if self.view_mode == "questions":
            self.show_list()
        self.status_bar.showMessage(
            f"加载成功 · 共 {len(convs)} 条对话 · {os.path.basename(filename)}"
        )
        self.setWindowTitle(f"DeepSeek 对话查看器 · {os.path.basename(filename)}")
        if self.view_mode == "list":
            self._show_placeholder(
                f"已加载 {len(convs)} 条对话",
                "在左侧列表点击任意会话即可查看内容；输入框可以直接就这条历史继续追问。",
            )

    def _on_load_failed(self, token, msg):
        if token != self._load_token:
            return
        # 关键修复：失败时不再让界面停在“禁用”状态，也不再默默只写状态栏
        self.status_bar.showMessage(msg)
        QMessageBox.warning(self, "加载失败", msg)

    def save_last_file(self, filename):
        self.settings.setValue("last_file", filename)

    # ========== API 历史持久化 ==========
    def _history_path(self):
        # 不能用 QSettings.fileName()：Windows 下它是注册表路径，写文件会失败
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        if not folder:
            folder = os.path.join(os.path.expanduser("~"), ".deepseek_viewer")
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception:
            folder = os.path.join(os.path.expanduser("~"), ".deepseek_viewer")
            os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, "api_history.json")

    def _load_history(self):
        try:
            with open(self._history_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                for rec in data:
                    if not isinstance(rec, dict):
                        continue
                    rec.setdefault("id", uuid.uuid4().hex)
                    rec.setdefault("title", "新对话")
                    if isinstance(rec.get("messages"), list):
                        self.api_history.append(rec)
        except FileNotFoundError:
            pass
        except Exception:
            self.api_history = []

    def _save_history(self):
        try:
            with open(self._history_path(), "w", encoding="utf-8") as f:
                json.dump(self.api_history, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    # ========== 统一列表 ==========
    def _rebuild_list(self):
        model = QStandardItemModel()
        root = model.invisibleRootItem()

        if self.api_history:
            grp = QStandardItem("💬 API 对话")
            grp.setEditable(False)
            f = grp.font()
            f.setBold(True)
            f.setPointSize(9)
            grp.setFont(f)
            grp.setForeground(QBrush(QColor("#9b9b9b")))
            for rec in self.api_history:
                it = QStandardItem(rec.get("title") or "新对话")
                it.setEditable(False)
                it.setData(("api", rec.get("id")), Qt.ItemDataRole.UserRole)
                grp.appendRow(it)
            root.appendRow(grp)

        if self.conversations:
            grp = QStandardItem(f"📁 文件对话（{len(self.conversations)}）")
            grp.setEditable(False)
            f = grp.font()
            f.setBold(True)
            f.setPointSize(9)
            grp.setFont(f)
            grp.setForeground(QBrush(QColor("#9b9b9b")))
            for conv in self.conversations:
                it = QStandardItem(conv.title or "无标题")
                it.setEditable(False)
                it.setData(("file", conv.id), Qt.ItemDataRole.UserRole)
                grp.appendRow(it)
            root.appendRow(grp)

        if not self.api_history and not self.conversations:
            tip = QStandardItem("暂无对话，点击左上角 📂 打开文件")
            tip.setEditable(False)
            tip.setForeground(QBrush(QColor("#9b9b9b")))
            root.appendRow(tip)

        self.api_list_view.setModel(model)
        self.api_list_view.expandAll()

    def _schedule_rebuild(self):
        QTimer.singleShot(0, self._rebuild_list)

    def on_list_selected(self, index):
        item = self.api_list_view.model().itemFromIndex(index)
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return  # 分组标题
        kind, ident = data

        self._stop_chat_thread()
        self._commit_current()

        if kind == "api":
            self._open_api_conv(ident)
        elif kind == "file":
            self._open_file_conv(ident)

    # ========== 打开一条 API 会话 ==========
    def _open_api_conv(self, conv_id):
        rec = next((r for r in self.api_history if r.get("id") == conv_id), None)
        if rec is None:
            return
        self._stream_mode = False
        self.view_mode = "chat"
        self.current_api_id = rec["id"]
        self.current_file_conv = None
        self.current_conv_id = None
        self.api_messages = [dict(m) for m in rec.get("messages", []) if isinstance(m, dict)]
        self.api_conv_title = rec.get("title") or "新对话"
        self._dirty = False
        self.left_stack.setCurrentIndex(0)
        self.back_btn.setVisible(True)
        self.input_bar.setVisible(True)
        self._last_render_ts = 0.0
        self._render_api_html(self.api_messages, streaming=False)
        self.chat_input.setFocus()
        self.status_bar.showMessage(f"继续对话 · {self.api_conv_title}")

    # ========== 打开一条文件里的对话 ==========
    def _open_file_conv(self, conv_id):
        conv = self.conv_dict.get(conv_id)
        if conv is None:
            return
        self._stream_mode = False
        self.view_mode = "questions"
        self.current_conv_id = conv_id
        self.current_file_conv = conv
        self.current_api_id = None
        self.api_conv_title = conv.title or "无标题"
        self.api_messages = self._file_conv_to_api_messages(conv)
        self._dirty = False
        self.build_question_tree(conv)
        self.left_stack.setCurrentIndex(1)
        self.back_btn.setVisible(True)
        self.input_bar.setVisible(True)
        self._last_render_ts = 0.0
        self.display_conversation(conv)
        self.status_bar.showMessage(f"{self.api_conv_title} · 共 {len(conv.messages)} 条消息")

    def build_question_tree(self, conv):
        model = QStandardItemModel()
        for idx, (role, content, _) in enumerate(conv.messages):
            if role == 'REQUEST':
                s = content[:40].replace('\n', ' ') + ('…' if len(content) > 40 else '')
                it = QStandardItem(s)
                it.setEditable(False)
                it.setData(idx, Qt.ItemDataRole.UserRole)
                model.appendRow(it)
        self.question_view.setModel(model)
        self.question_view.expandAll()

    def on_question_selected(self, index):
        if self.chat_thread and self.chat_thread.isRunning():
            self.status_bar.showMessage("正在回复中，请稍候…")
            return
        item = self.question_view.model().itemFromIndex(index)
        if not item:
            return
        mi = item.data(Qt.ItemDataRole.UserRole)
        conv = self.conv_dict.get(self.current_conv_id)
        if conv and isinstance(mi, int):
            self.display_conversation(conv, focus_index=mi)

    # ========== 列表 / 返回 ==========
    def show_list(self, placeholder=False):
        if self.view_mode != "list":
            self._stop_chat_thread()
        self._stream_mode = False
        self.view_mode = "list"
        self.left_stack.setCurrentIndex(0)
        self.back_btn.setVisible(False)
        self.input_bar.setVisible(False)
        self.current_conv_id = None
        self.current_api_id = None
        self.current_file_conv = None
        self.api_messages = []
        self._dirty = False
        if placeholder:
            self._show_placeholder(
                "还没有加载任何对话",
                "点击左上角 📂 选择 conversations.json 或导出的 .zip，也可以把文件直接拖进窗口。",
            )

    def go_back(self):
        self._stop_chat_thread()
        self._commit_current()
        self.show_list()
        if not self.conversations and not self.api_history:
            self._show_placeholder(
                "还没有加载任何对话",
                "点击左上角 📂 选择 conversations.json 或导出的 .zip，也可以把文件直接拖进窗口。",
            )

    # ========== 渲染文件对话 ==========
    def display_conversation(self, conv, focus_index=None):
        self._live_ready = False
        if WEBENGINE_AVAILABLE:
            self.content_view.setHtml(self.build_html_webengine(conv, focus_index))
        else:
            self.content_view.setHtml(self.build_html_textedit(conv))
            if focus_index is not None:
                self.content_view.scrollToAnchor(f"msg-{focus_index}")

    def _show_placeholder(self, title, sub):
        html = self._base_css() + (
            '<div class="chat-container"><div class="empty-msg">'
            f'<div style="font-size:40px;margin-bottom:14px;">🗂️</div>'
            f'<div style="font-size:16px;color:#4b4b4b;margin-bottom:8px;">{self._escape_html(title)}</div>'
            f'<div style="font-size:13px;">{self._escape_html(sub)}</div>'
            '</div></div>'
        )
        self._live_ready = False
        self.content_view.setHtml(html)

    # ========== 文件对话 → API 消息转换 ==========
    def _file_conv_to_api_messages(self, conv):
        msgs = []
        pending_think = ""
        for role, content, _ in conv.messages:
            if role == 'THINK':
                pending_think = content
            elif role == 'REQUEST':
                pending_think = ""
                msgs.append({"role": "user", "content": content})
            elif role == 'RESPONSE':
                m = {"role": "assistant", "content": content}
                if pending_think:
                    m["reasoning_content"] = pending_think
                    pending_think = ""
                msgs.append(m)
        return msgs

    # ========== 线程与提交 ==========
    def _track_thread(self, thread):
        """登记线程强引用，并在其真正结束后自动移除，避免运行中被 GC 销毁。"""
        self._threads.append(thread)
        thread.finished.connect(lambda t=thread: self._on_thread_finished(t))

    def _on_thread_finished(self, thread):
        if thread in self._threads:
            self._threads.remove(thread)
        thread.deleteLater()

    def _stop_chat_thread(self):
        t = self.chat_thread
        self.chat_thread = None
        if t and t.isRunning():
            t.stop()                 # close 掉响应，打断阻塞的 iter_lines()
            t.wait(3000)             # 现在能很快退出；仅作兜底等待
            if t.isRunning():
                # 极端情况下仍未退出，保留 _threads 里的强引用，绝不置 None 后放任 GC
                self.status_bar.showMessage("正在停止生成…")
        if hasattr(self, "send_btn"):
            self.send_btn.setEnabled(True)

    def _commit_current(self):
        if not self._dirty:
            return
        if not self.api_messages:
            return
        if not any(m.get("role") == "assistant" for m in self.api_messages):
            return

        if not self.current_api_id:
            self.current_api_id = uuid.uuid4().hex

        record = {
            "id": self.current_api_id,
            "title": self.api_conv_title,
            "messages": [dict(m) for m in self.api_messages],
        }
        for i, rec in enumerate(self.api_history):
            if rec.get("id") == self.current_api_id:
                self.api_history[i] = record
                break
        else:
            self.api_history.insert(0, record)

        self._save_history()
        self._schedule_rebuild()

    # ========== 新建 API 对话 ==========
    def new_api_chat(self):
        self._stream_mode = False
        self._stop_chat_thread()
        self._commit_current()

        self.view_mode = "chat"
        self.api_messages = []
        self.api_conv_title = "新对话"
        self.current_api_id = None
        self.current_file_conv = None
        self.current_conv_id = None
        self._dirty = False
        self._last_render_ts = 0.0

        self.left_stack.setCurrentIndex(0)
        self.back_btn.setVisible(True)
        self.input_bar.setVisible(True)

        self._render_api_html([], streaming=False)
        self.chat_input.clear()
        self.chat_input.setFocus()
        self.status_bar.showMessage("新建 API 对话 · 输入消息开始")
        self._rebuild_list()

    # ========== API Key（系统钥匙串优先） ==========
    def _load_api_key(self):
        if KEYRING_AVAILABLE:
            try:
                key = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
                if key:
                    return key
            except Exception:
                pass
        key = self.settings.value("api_key", "") or ""
        if key and KEYRING_AVAILABLE:
            # 旧版本把 Key 明文存在配置里，这里顺手迁移到钥匙串并删掉明文
            try:
                keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)
                self.settings.remove("api_key")
                self.settings.sync()
            except Exception:
                pass
        return key

    def _save_api_key(self, key):
        if KEYRING_AVAILABLE:
            try:
                keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)
                self.settings.remove("api_key")
                self.settings.sync()
                return True
            except Exception:
                pass
        self.settings.setValue("api_key", key)
        return False

    def _forget_api_key(self):
        if KEYRING_AVAILABLE:
            try:
                keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
            except Exception:
                pass
        self.settings.remove("api_key")
        self.settings.sync()

    def change_api_key(self):
        """Ctrl+Shift+K：重新录入 API Key（会先清掉钥匙串/配置里的旧值）。"""
        self._forget_api_key()
        key = self._ask_api_key()
        if key:
            QMessageBox.information(self, "API Key", "已更新 API Key。")

    def _ask_api_key(self):
        api_key = self._load_api_key()
        if api_key:
            return api_key
        api_key, ok = QInputDialog.getText(
            self, "DeepSeek API Key",
            "请输入 API Key（保存在系统钥匙串，不写入配置文件）：\n"
            "获取地址: https://platform.deepseek.com/api_keys",
            QLineEdit.EchoMode.Password,
        )
        if not ok or not api_key.strip():
            return ""
        api_key = api_key.strip()
        if self._save_api_key(api_key):
            self.status_bar.showMessage("API Key 已保存到系统钥匙串")
        else:
            self.status_bar.showMessage("系统钥匙串不可用，API Key 已存到本地配置文件")
        return api_key

    # ========== 上下文裁剪 ==========
    def _build_context(self, messages):
        """从最新消息往前累加，控制在 token 预算内；返回 (上下文, 丢弃条数)。

        至少保留最后一条用户消息，避免预算过小时上下文为空导致 API 报错。
        """
        try:
            budget = int(self.settings.value("max_context_tokens", DEFAULT_MAX_CONTEXT_TOKENS))
        except (TypeError, ValueError):
            budget = DEFAULT_MAX_CONTEXT_TOKENS
        budget = max(budget, 2000)

        usable = [
            m for m in messages
            if m.get("role") in ("user", "assistant") and m.get("content")
        ]
        picked = []
        total = 0
        for m in reversed(usable):
            cost = estimate_tokens(m.get("content", ""))
            if picked and total + cost > budget:
                break
            picked.append({"role": m["role"], "content": m.get("content", "")})
            total += cost
        picked.reverse()
        return picked, len(usable) - len(picked)

    # ========== 发送消息 ==========

    def send_api_message(self):
        text = self.chat_input.text().strip()
        if not text:
            return
        if self.chat_thread and self.chat_thread.isRunning():
            self.status_bar.showMessage("正在回复中，请稍候…")
            return

        api_key = self._ask_api_key()
        if not api_key:
            return

        # 从文件对话继续：第一次发消息时复制成一条独立的 API 会话
        if self.current_file_conv is not None and not self.current_api_id:
            self.current_api_id = uuid.uuid4().hex
            self.api_history.insert(0, {
                "id": self.current_api_id,
                "title": self.api_conv_title,
                "messages": [dict(m) for m in self.api_messages],
            })
            self.current_file_conv = None

        if not self.api_messages:
            self.api_conv_title = text[:20] + ("…" if len(text) > 20 else "")

        self.api_messages.append({"role": "user", "content": text})
        self._dirty = True
        self.chat_input.clear()
        self.send_btn.setEnabled(False)

        # 构建上下文：不回传 reasoning_content，并按 token 预算裁剪历史，
        # 避免从文件继续追问时把整份导出（可能上千条）一次性发给 API。
        context, dropped = self._build_context(self.api_messages)

        self.status_bar.showMessage("DeepSeek 正在思考…")
        if dropped:
            self.status_bar.showMessage(
                f"DeepSeek 正在思考…（上下文较长，已省略较早的 {dropped} 条消息）"
            )
        self.view_mode = "chat"
        self._stream_mode = True

        self.chat_thread = ChatThread(api_key, context, model=self.model_name)
        self.chat_thread.chunk.connect(self._on_api_chunk)
        self.chat_thread.done.connect(self._on_api_done)
        self.chat_thread.error.connect(self._on_api_error)
        self._track_thread(self.chat_thread)
        self.chat_thread.start()

        self._render_api_html(self.api_messages, streaming=True)

    # ========== 流式接收（节流渲染） ==========
    def _on_api_chunk(self, role, text):
        if not self._stream_mode:
            return
        if not self.api_messages or self.api_messages[-1].get("role") != "assistant":
            self.api_messages.append({"role": "assistant", "content": "", "reasoning_content": ""})

        if role == "think":
            self.api_messages[-1]["reasoning_content"] = \
                self.api_messages[-1].get("reasoning_content", "") + text
        else:
            self.api_messages[-1]["content"] = \
                self.api_messages[-1].get("content", "") + text

        # 页面已就绪就只刷新流式区块（不重载页面）；否则退化为全量重绘，且降低频率
        interval = 0.15 if self._live_ready else 0.8
        now = time.time()
        if now - self._last_render_ts < interval:
            return
        self._last_render_ts = now
        if WEBENGINE_AVAILABLE and self._live_ready:
            self._push_live_update()
        else:
            self._render_api_html(self.api_messages, streaming=True)

    def _on_api_done(self):
        if not self._stream_mode:
            return
        self._stream_mode = False
        self.send_btn.setEnabled(True)
        self.status_bar.showMessage("回复完成")
        if self.api_messages and self.api_messages[-1].get("role") == "assistant":
            last = self.api_messages[-1]
            if not last.get("content") and last.get("reasoning_content"):
                last["content"] = last["reasoning_content"]
                last["reasoning_content"] = ""
        self._commit_current()
        self._render_api_html(self.api_messages, streaming=False)

    def _on_api_error(self, msg):
        if not self._stream_mode:
            self.send_btn.setEnabled(True)
            return
        self._stream_mode = False
        self.send_btn.setEnabled(True)
        self.status_bar.showMessage("请求失败")
        if "401" in msg or "invalid_api_key" in msg.lower():
            self._forget_api_key()
            msg += "\n\n已清除本地保存的 API Key，下次发送会重新询问。"
        QMessageBox.critical(self, "API 请求失败", msg)
        if self.api_messages and self.api_messages[-1].get("role") == "assistant":
            last = self.api_messages[-1]
            if not last.get("content") and not last.get("reasoning_content"):
                self.api_messages.pop()
        self._render_api_html(self.api_messages, streaming=False)

    # ========== API 对话 HTML 渲染 ==========
    def _render_api_html(self, messages, streaming=False):
        parts = [self._base_css(), '<div class="chat-container">']

        if not messages:
            parts.append('<div class="empty-msg">发送一条消息开始新的对话</div>')
            parts.append('</div>')
            self._live_ready = False
            self.content_view.setHtml(''.join(parts))
            return

        live_done = False
        last_idx = len(messages) - 1

        for i, m in enumerate(messages):
            role = m.get("role")

            if role == "user":
                parts.append(f'''
                <div class="msg-user">
                    <div class="bubble-wrap">
                        <div class="bubble">{self._md_to_html(m.get("content", ""))}</div>
                    </div>
                </div>''')
                continue

            if role != "assistant":
                continue

            reasoning = (m.get("reasoning_content") or "").strip()
            content = (m.get("content") or "").strip()

            # 流式输出的最后一条：留出固定 id，后续只做局部更新，不整页重绘
            if streaming and i == last_idx:
                parts.append(self._live_blocks(reasoning, content))
                live_done = True
                continue

            if reasoning:
                think_html = self._escape_html(reasoning).replace("\n", "<br>")
                parts.append(f'''
                <div class="msg-ai">
                    <div class="avatar think-avatar"></div>
                    <div class="content">
                        <details class="think-block">
                            <summary>已深度思考</summary>
                            <div class="think-content">{think_html}</div>
                        </details>
                    </div>
                </div>''')

            if content:
                parts.append(f'''
                <div class="msg-ai">
                    <div class="avatar">{DEEPSEEK_WHALE_SVG}</div>
                    <div class="content">{self._md_to_html(content)}</div>
                </div>''')

        # 还没收到第一个 chunk（最后一条是用户消息）时也先把“思考中”占位挂上
        if streaming and not live_done:
            parts.append(self._live_blocks("", ""))

        parts.append('</div>')
        if streaming:
            parts.append('<script>setTimeout(function(){window.scrollTo(0,document.body.scrollHeight);},20);</script>')
        self._live_ready = False
        self.content_view.setHtml(''.join(parts))

    def _live_blocks(self, reasoning, content):
        """流式输出的可变区块，带固定 id，供 JS 局部刷新。"""
        think_style = "" if reasoning else "display:none;"
        think_body = self._escape_html(reasoning)
        if content:
            content_html = self._md_to_html(content)
        else:
            content_html = '<span id="live-placeholder" style="color:#9b9b9b;">思考中…</span>'
        return f'''
        <div class="msg-ai" id="live-think-wrap" style="{think_style}">
            <div class="avatar think-avatar"></div>
            <div class="content">
                <details class="think-block" open>
                    <summary>已深度思考</summary>
                    <div class="think-content" id="live-think-body">{think_body}</div>
                </details>
            </div>
        </div>
        <div class="msg-ai">
            <div class="avatar">{DEEPSEEK_WHALE_SVG}</div>
            <div class="content" id="live-content">{content_html}</div>
        </div>'''

    def _push_live_update(self):
        """只把最新文本推给页面里的流式区块，避免 QWebEngineView 整页重载。"""
        last = self.api_messages[-1] if self.api_messages else {}
        reasoning = last.get("reasoning_content") or ""
        content = last.get("content") or ""
        content_html = self._md_to_html(content) if content.strip() else ""
        js = """
        (function () {
            var wrap = document.getElementById('live-think-wrap');
            var think = document.getElementById('live-think-body');
            var body = document.getElementById('live-content');
            if (!body) { return false; }
            var reasoning = %s;
            var html = %s;
            if (wrap) {
                if (reasoning.length) {
                    wrap.style.display = 'flex';
                    if (think) { think.textContent = reasoning; }
                } else {
                    wrap.style.display = 'none';
                }
            }
            if (html.length) { body.innerHTML = html; }
            window.scrollTo(0, document.body.scrollHeight);
            return true;
        })();
        """ % (json.dumps(reasoning), json.dumps(content_html))
        try:
            self.content_view.page().runJavaScript(js, 0, self._on_live_js_result)
        except Exception:
            self._render_api_html(self.api_messages, streaming=True)

    def _on_live_js_result(self, ok):
        if ok is False and self._stream_mode:
            # 页面里没有流式区块（可能刚切换过页面），退回一次全量渲染
            self._render_api_html(self.api_messages, streaming=True)

    def _on_page_load_finished(self, ok):
        if ok and self._stream_mode:
            self._live_ready = True

    # ========== 公共 CSS ==========
    def _base_css(self):
        return f"""
        <style>
            * {{ box-sizing: border-box; }}
            html, body {{
                margin:0; padding:0; background:#ffffff;
                font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Segoe UI",sans-serif;
                color:#1f1f1f; font-size:15px; line-height:1.75;
                -webkit-font-smoothing:antialiased;
            }}
            ::-webkit-scrollbar {{ width:8px; height:8px; }}
            ::-webkit-scrollbar-thumb {{ background:#d9d9d9; border-radius:4px; }}
            ::-webkit-scrollbar-thumb:hover {{ background:#bdbdbd; }}
            ::-webkit-scrollbar-track {{ background:transparent; }}
            .chat-container {{ max-width:800px; margin:0 auto; padding:32px 40px 100px 40px; }}
            .conv-header {{ padding-bottom:20px; margin-bottom:8px; }}
            .conv-title {{ font-size:22px; font-weight:600; color:#1a1a1a; margin:0 0 8px 0; line-height:1.35; letter-spacing:-0.2px; }}
            .conv-meta {{ font-size:12.5px; color:#9b9b9b; }}
            .conv-meta span {{ margin-right:18px; }}
            .msg-user {{ display:flex; justify-content:flex-end; margin:28px 0; }}
            .msg-user .bubble-wrap {{ max-width:76%; }}
            .msg-user .bubble {{ background:{USER_BUBBLE}; color:#1f1f1f; padding:12px 18px; border-radius:18px; word-wrap:break-word; overflow-wrap:break-word; line-height:1.7; font-size:15px; }}
            .msg-user .bubble p {{ margin:0; }}
            .msg-user .bubble p + p {{ margin-top:8px; }}
            .msg-user .bubble ul, .msg-user .bubble ol {{ margin:4px 0; padding-left:22px; }}
            .msg-user .bubble code {{ background:rgba(77,107,254,0.10); color:#1e40af; padding:2px 6px; border-radius:5px; font-family:ui-monospace,Consolas,"Cascadia Code",monospace; font-size:0.88em; }}
            .msg-user .bubble pre {{ background:#ffffff; border:1px solid #d6e0fa; border-radius:10px; padding:12px 16px; overflow-x:auto; margin:8px 0; }}
            .msg-user .bubble pre code {{ background:transparent; color:#1f1f1f; padding:0; }}
            .msg-ai {{ display:flex; justify-content:flex-start; margin:28px 0; align-items:flex-start; gap:14px; }}
            .msg-ai .avatar {{ flex-shrink:0; width:32px; height:32px; border-radius:50%; background:{BRAND}; color:#ffffff; display:flex; align-items:center; justify-content:center; margin-top:2px; }}
            .msg-ai .avatar svg {{ width:18px; height:16px; color:#ffffff; display:block; }}
            .msg-ai .avatar.think-avatar {{ background:#f0f2f5; color:#9b9b9b; }}
            .msg-ai .avatar.think-avatar svg {{ display:none; }}
            .msg-ai .avatar.think-avatar::after {{ content:'⋯'; font-size:18px; font-weight:700; line-height:1; color:#9b9b9b; }}
            .msg-ai .content {{ flex:1; min-width:0; padding-top:2px; word-wrap:break-word; overflow-wrap:break-word; color:#1f1f1f; }}
            .msg-ai .content > *:first-child {{ margin-top:0; }}
            .msg-ai .content > *:last-child {{ margin-bottom:0; }}
            .think-block {{ background:{CODE_BG}; border-radius:12px; padding:12px 16px; margin:10px 0 16px 0; font-size:14px; color:#6b6b6b; border:none; }}
            .think-block summary {{ cursor:pointer; font-weight:400; color:#6b6b6b; list-style:none; user-select:none; font-size:13.5px; display:flex; align-items:center; gap:6px; outline:none; }}
            .think-block summary::-webkit-details-marker {{ display:none; }}
            .think-block summary::before {{ content:''; display:inline-block; width:14px; height:14px; background-size:contain; background-repeat:no-repeat; opacity:0.8; background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='%239b9b9b'><path d='M8 1.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM0 8a8 8 0 1116 0A8 8 0 010 8zm9 3.5a1 1 0 11-2 0 1 1 0 012 0zM8 3.75c-1.38 0-2.5.98-2.5 2.19h1.5c0-.4.45-.74 1-.74s1 .33 1 .74c0 .4-.45.74-1 .74-.41 0-.75.3-.75.68v.89h1.5v-.52c.87-.23 1.75-.9 1.75-1.79 0-1.21-1.12-2.19-2.5-2.19z'/></svg>"); }}
            .think-block[open] summary {{ margin-bottom:10px; padding-bottom:10px; border-bottom:1px dashed #e5e7eb; }}
            .think-content {{ white-space:pre-wrap; line-height:1.75; color:#6b6b6b; font-size:14px; }}
            .content h1,.content h2,.content h3,.content h4 {{ margin:20px 0 10px 0; font-weight:600; line-height:1.4; color:#1a1a1a; }}
            .content h1 {{ font-size:1.4em; }} .content h2 {{ font-size:1.22em; }} .content h3 {{ font-size:1.08em; }} .content h4 {{ font-size:1em; }}
            .content p {{ margin:0 0 12px 0; }}
            .content ul,.content ol {{ margin:8px 0 14px 0; padding-left:24px; }}
            .content li {{ margin:4px 0; }}
            .content a {{ color:{BRAND}; text-decoration:none; }}
            .content a:hover {{ text-decoration:underline; }}
            .content code {{ background:{CODE_BG}; color:#eb5757; padding:2px 6px; border-radius:5px; font-family:ui-monospace,"Cascadia Code",Consolas,monospace; font-size:0.88em; }}
            .content pre {{ background:{CODE_BG}; border-radius:12px; padding:14px 18px; overflow-x:auto; margin:12px 0; line-height:1.6; border:none; }}
            .content pre code {{ background:transparent; color:#1f1f1f; padding:0; font-size:13.5px; border-radius:0; }}
            .content blockquote {{ border-left:3px solid #d0d3d9; margin:12px 0; padding:6px 14px; color:#6b6b6b; }}
            .content table {{ border-collapse:collapse; width:100%; margin:12px 0; font-size:14px; display:block; overflow-x:auto; }}
            .content th,.content td {{ border:1px solid #e5e7eb; padding:8px 12px; text-align:left; vertical-align:top; }}
            .content th {{ background:{CODE_BG}; font-weight:600; }}
            .content tr:nth-child(even) {{ background:#fcfcfd; }}
            .content hr {{ border:none; border-top:1px solid {BORDER}; margin:20px 0; }}
            .content img {{ max-width:100%; border-radius:8px; }}
            .msg-time {{ text-align:right; font-size:11.5px; color:#b0b0b0; margin-top:6px; }}
            .empty-msg {{ text-align:center; color:#9b9b9b; padding:80px 20px; font-size:14px; }}
            .warn-tip {{ background:#fff8e6; border:1px solid #fde68a; color:#92400e; padding:10px 14px; border-radius:8px; margin-bottom:18px; font-size:13px; }}
        </style>
        """

    # ========== 文件对话 HTML ==========
    def build_html_webengine(self, conv, focus_index=None):
        parts = [self._base_css(), '<div class="chat-container">']
        if not MD_AVAILABLE:
            parts.append('<div class="warn-tip">安装 markdown 库可获得完整格式渲染（pip install markdown）</div>')

        created_dt = to_local(parse_iso(conv.inserted_at))
        updated_dt = to_local(parse_iso(conv.updated_at))
        created = created_dt.strftime("%Y-%m-%d %H:%M") if created_dt else "未知"
        updated = updated_dt.strftime("%Y-%m-%d %H:%M") if updated_dt else "未知"

        parts.append(f'''
        <div class="conv-header">
            <div class="conv-title">{self._escape_html(conv.title or "无标题")}</div>
            <div class="conv-meta">
                <span>创建: {created}</span>
                <span>更新: {updated}</span>
            </div>
        </div>''')

        if not conv.messages:
            parts.append('<div class="empty-msg">该对话暂无消息</div>')
            parts.append('</div>')
            return ''.join(parts)

        for idx, (role, content, timestamp) in enumerate(conv.messages):
            raw = content.strip()
            ts = ""
            dt = to_local(parse_iso(timestamp))
            if dt:
                ts = dt.strftime('%H:%M')
            id_attr = f'id="msg-{idx}"'
            if role == 'REQUEST':
                parts.append(
                    f'<div class="msg-user" {id_attr}><div class="bubble-wrap">'
                    f'<div class="bubble">{self._md_to_html(raw)}</div>'
                    f'<div class="msg-time">{ts}</div></div></div>'
                )
            elif role == 'RESPONSE':
                parts.append(
                    f'<div class="msg-ai" {id_attr}><div class="avatar">{DEEPSEEK_WHALE_SVG}</div>'
                    f'<div class="content">{self._md_to_html(raw)}</div></div>'
                )
            elif role == 'THINK':
                think_html = self._escape_html(raw).replace("\n", "<br>")
                parts.append(
                    f'<div class="msg-ai" {id_attr}><div class="avatar think-avatar"></div>'
                    f'<div class="content"><details class="think-block"><summary>已深度思考</summary>'
                    f'<div class="think-content">{think_html}</div></details></div></div>'
                )
            else:
                parts.append(
                    f'<div class="msg-ai" {id_attr}><div class="avatar">{DEEPSEEK_WHALE_SVG}</div>'
                    f'<div class="content">{self._md_to_html(raw)}</div></div>'
                )

        parts.append('</div>')
        if focus_index is not None:
            parts.append(
                f'<script>setTimeout(function(){{var el=document.getElementById("msg-{focus_index}");'
                f'if(el)el.scrollIntoView({{block:"center",behavior:"auto"}});}},40);</script>'
            )
        return ''.join(parts)

    def build_html_textedit(self, conv):
        parts = [self._base_css(), '<div class="chat-container">']
        parts.append(
            f'<div class="conv-header"><div class="conv-title">'
            f'{self._escape_html(conv.title or "无标题")}</div></div>'
        )
        for idx, (role, content, _) in enumerate(conv.messages):
            raw = content.strip()
            anchor = f'<a name="msg-{idx}"></a>'
            if role == 'THINK':
                parts.append(
                    f'{anchor}<div class="msg-ai"><div class="avatar think-avatar"></div>'
                    f'<div class="content"><details class="think-block" open><summary>已深度思考</summary>'
                    f'<div class="think-content">{self._escape_html(raw)}</div></details></div></div>'
                )
            elif role == 'REQUEST':
                parts.append(
                    f'{anchor}<div class="msg-user"><div class="bubble-wrap">'
                    f'<div class="bubble">{self._md_to_html(raw)}</div></div></div>'
                )
            else:
                parts.append(
                    f'{anchor}<div class="msg-ai"><div class="avatar">{DEEPSEEK_WHALE_SVG}</div>'
                    f'<div class="content">{self._md_to_html(raw)}</div></div>'
                )
        parts.append('</div>')
        return ''.join(parts)

    # ========== 工具 ==========
    def _escape_html(self, text):
        return (
            str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        )

    def _md_to_html(self, text):
        text = "" if text is None else str(text)
        if MD_AVAILABLE:
            try:
                # 去掉 codehilite（依赖 pygments，且没有配套 CSS）
                out = markdown.markdown(text, extensions=['extra', 'sane_lists'])
            except Exception:
                return '<pre>' + self._escape_html(text) + '</pre>'
            # markdown 对原始 HTML 是原样透传的，导出文件里的 <script> 会被执行
            return sanitize_html(out)
        return '<pre>' + self._escape_html(text) + '</pre>'

    def toggle_left_panel(self):
        sizes = self.splitter.sizes()
        total = sum(sizes)
        if self.left_panel_visible:
            self.left_width_cache = sizes[0] or 260
            self.splitter.setSizes([0, total])
            self.collapse_btn.setText("» 展开侧栏")
            self.left_panel_visible = False
        else:
            rw = max(self.left_width_cache, 220)
            if rw > total:
                rw = int(total * 0.7)
            self.splitter.setSizes([rw, total - rw])
            self.collapse_btn.setText("« 收起侧栏")
            self.left_panel_visible = True


def main():
    app = QApplication(sys.argv)
    app.setOrganizationName("DeepSeekViewer")
    app.setApplicationName("DeepSeekViewer")
    app.setFont(QFont("Microsoft YaHei", 10))
    window = ConversationViewer()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()