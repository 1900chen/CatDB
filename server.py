#!/usr/bin/env python3
"""
手机语音输入 → 电脑实时上屏（豆包喵喵·发送键版）
魔改内容：
  1. 中间猫猫动画替换为「↵ 发送」键（PC 端按物理 Enter），并按发送后清空网页输入框；
  2. 原猫猫动画缩小置于标题「豆包喵喵」右侧，保留眨眼与打字爪子动画；
  3. 输入框回车改为换行（PC 端按物理 Shift+Enter）；
  4. 设置中新增「原字体 ↔ 思源黑体（Noto Sans SC，在线加载）」双向切换（localStorage 持久化）；
  5. 发送历史：每次点击发送键记录一条，可在历史弹窗点击回填（先清空再填充），上限 1~1000 可设置（默认 20），设置里支持一键清空；设置按钮移至右上角状态徽章右侧并缩小。
  6. PC 端日志：点击发送后打印一条带时间戳的完整发送内容；
  7. 软键盘遮挡应对（A+B）：viewport 增加 interactive-widget=resizes-content 并以 visualViewport 动态收缩 body 高度，输入框底部留两行空白且输入时自动把光标行滚到可见区。
"""

import asyncio
import socket
import json
import platform
import threading
import time
from aiohttp import web
import aiohttp
import pyautogui
import pyperclip

# 剪贴板操作锁
clipboard_lock = threading.Lock()

# ============== 配置项 ==============
CONFIG = {
    'port': 5000,
    'hotkey': 'f9',
}
# ===================================

pyautogui.PAUSE = 0
connected_clients = set()
client_configs = {}
synced_text = ""
main_loop = None
typing_in_progress = False
rebase_triggered = False  # 标记是否已触发增量模式，避免重复触发
pending_strip_punctuation = False  # 标记下次输入是否需要去除开头标点

# 核心 HTML/CSS 代码
HTML_PAGE = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover, interactive-widget=resizes-content">
    <title>豆包喵喵</title>
    <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;500;700&family=ZCOOL+KuaiLe&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-color: #FFF9F0;
            --card-bg: #FFFFFF;
            --text-main: #5D4037;
            --text-light: #8D6E63;
            --accent-orange: #FFB74D;
            --accent-red: #FF8A65;
            --btn-bg: #FFFFFF;
            --line-color: #FBE9E7;
            /* 调整项：更密的行高，更小的顶部留白 */
            --line-height: 36px;
            --header-height: 40px;
            --font-main: 'ZCOOL KuaiLe', cursive, sans-serif;
        }
        body.font-sans { --font-main: 'Noto Sans SC', '思源黑体', 'Microsoft YaHei', sans-serif; }

        * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
        
        body {
            font-family: var(--font-main);
            background-color: var(--bg-color);
            color: var(--text-main);
            height: 100vh;
            height: 100dvh;
            display: flex;
            flex-direction: column;
            padding: 12px 14px;
            overflow: hidden;
        }

        /* === 顶部栏 === */
        .header {
            display: grid;
            grid-template-columns: 1fr auto 1fr;
            align-items: end;
            padding-bottom: 5px;
            margin-bottom: 0px;
        }

        .brand-container {
            display: flex; align-items: flex-end; justify-content: center; gap: 2px;
        }
        .brand {
            font-size: 19px;
            display: flex; align-items: center;
            text-shadow: 2px 2px 0px rgba(93, 64, 55, 0.15);
            line-height: 1; white-space: nowrap;
        }

        /* === 标题右侧的迷你猫猫动画 === */
        .cat-slot {
            width: 42px; height: 28px;
            position: relative; flex: none;
        }
        .cat-wrapper {
            width: 130px; height: 85px;
            position: absolute; bottom: 0; left: 0;
            display: flex; justify-content: center; align-items: flex-end;
            transform-origin: bottom left;
            transform: scale(0.32);
        }
        .cat-head {
            width: 90px; height: 60px; background: var(--text-main);
            border-radius: 45px 45px 35px 35px; position: relative; z-index: 5;
        }
        .cat-ear {
            width: 0; height: 0;
            border-left: 14px solid transparent;
            border-right: 14px solid transparent;
            border-bottom: 22px solid var(--text-main);
            position: absolute; top: -14px;
        }
        .cat-ear.left { left: 6px; transform: rotate(-20deg); }
        .cat-ear.right { right: 6px; transform: rotate(20deg); }
        .cat-ear::after {
            content: '';
            position: absolute;
            top: 6px; left: -5px;
            border-left: 5px solid transparent;
            border-right: 5px solid transparent;
            border-bottom: 10px solid #FFAB91;
        }
        .cat-face {
            position: absolute; top: 20px; left: 50%; transform: translateX(-50%);
            display: flex; flex-direction: column; align-items: center; width: 100%;
        }
        .eyes-row { display: flex; gap: 24px; }
        .cat-eye {
            width: 10px; height: 10px;
            background: #fff;
            border-radius: 50%;
            animation: blink 4s infinite;
            box-shadow: inset 0 0 2px rgba(0,0,0,0.2);
        }
        .cat-nose {
            width: 10px; height: 7px;
            background: var(--accent-red);
            border-radius: 50% 50% 50% 50% / 30% 30% 70% 70%;
            margin-top: 6px;
        }
        .whiskers {
            position: absolute; top: 30px; left: 50%; transform: translateX(-50%);
            width: 90px; height: 16px;
        }
        .whisker { position: absolute; height: 1px; background: rgba(255,255,255,0.85); }
        .whisker.left-1 { width: 28px; left: 0; top: 3px; transform: rotate(10deg); transform-origin: right center; }
        .whisker.left-2 { width: 28px; left: 0; top: 11px; transform: rotate(-10deg); transform-origin: right center; }
        .whisker.right-1 { width: 28px; right: 0; top: 3px; transform: rotate(-10deg); transform-origin: left center; }
        .whisker.right-2 { width: 28px; right: 0; top: 11px; transform: rotate(10deg); transform-origin: left center; }
        .cat-paw {
            width: 26px; height: 18px; background: #FFF8E1;
            border-radius: 13px 13px 8px 8px;
            border: 2px solid var(--text-main); border-bottom: none;
            position: absolute; bottom: 0; z-index: 20;
            box-shadow: 0 2px 4px rgba(0,0,0,0.12);
        }
        .cat-paw.left { left: 22px; }
        .cat-paw.right { right: 22px; }
        .cat-paw::before {
            content: '';
            position: absolute;
            top: 4px; left: 50%; transform: translateX(-50%);
            width: 8px; height: 6px;
            background: #FFCCBC;
            border-radius: 50%;
        }
        .typing .cat-paw.left { animation: tap 0.15s infinite alternate; }
        .typing .cat-paw.right { animation: tap 0.15s infinite alternate-reverse; }
        @keyframes tap { to { transform: translateY(6px); } }
        @keyframes blink { 0%,96%,100%{transform:scaleY(1)} 98%{transform:scaleY(0.1)} }

        .status-container { display: flex; justify-content: flex-end; align-items: center; gap: 6px; }
        .status-badge {
            font-size: 13px; padding: 4px 10px; border-radius: 14px;
            background: #EFEBE9; color: var(--text-light);
            line-height: 1.2; display: flex; align-items: center;
            box-shadow: inset 0 2px 5px rgba(0,0,0,0.03); white-space: nowrap;
        }
        .status-badge.connected { background: #C8E6C9; color: #2E7D32; }
        .status-badge.disconnected { background: #FFCDD2; color: #C62828; }
        .header-btn {
            background: #fff; border: 2px solid #EFEBE9; color: var(--text-light);
            font-family: inherit; font-size: 12px; line-height: 1;
            padding: 5px 8px; border-radius: 12px; cursor: pointer;
            box-shadow: 0 2px 0 #D7CCC8; white-space: nowrap;
            display: flex; align-items: center; gap: 3px;
        }
        .header-btn:active { transform: translateY(2px); box-shadow: none; }

        /* 浮动气泡 */
        .help-bubble {
            background: #fff; border: 2px solid #EFEBE9;
            padding: 5px 14px; border-radius: 20px;
            font-size: 13px; color: var(--text-light);
            cursor: pointer; position: relative; bottom: 2px;
            box-shadow: 0 3px 0 #D7CCC8;
            animation: float 3s ease-in-out infinite; 
        }
        .help-bubble:active { transform: translateY(3px); box-shadow: none; animation: none; }
        .help-bubble::after {
            content: ''; position: absolute; bottom: -6px; left: 50%; margin-left: -5px;
            width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent; border-top: 6px solid #EFEBE9;
        }
        .help-bubble::before {
            content: ''; position: absolute; bottom: -3px; left: 50%; margin-left: -3px;
            width: 0; height: 0; border-left: 3px solid transparent; border-right: 3px solid transparent; border-top: 4px solid #fff; z-index: 1;
        }
        @keyframes float { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-5px); } }

        /* === 核心控制区 === */
        .control-area {
            display: flex; justify-content: space-between; align-items: flex-end;
            margin-bottom: -22px; 
            position: relative; z-index: 10; padding: 0 4px;
            margin-top: 15px;
        }

        .capsule-btn {
            background: var(--btn-bg); border: 2px solid #EFEBE9; color: var(--text-main);
            height: 48px; width: 100px; border-radius: 24px;
            display: flex; align-items: center; justify-content: center;
            gap: 6px; font-size: 17px; font-family: inherit;
            box-shadow: 0 4px 0 #D7CCC8; cursor: pointer;
            margin-bottom: 22px; transition: all 0.1s;
        }
        .capsule-btn:active { transform: translateY(4px); box-shadow: none; }
        .capsule-btn.clear { background: var(--accent-orange); color: #fff; border-color: #FFA726; box-shadow: 0 4px 0 #EF6C00; }
        .capsule-btn.clear:active { box-shadow: none; }

        /* === 发送按钮（替换原猫猫动画） === */
        .send-btn {
            width: 96px; height: 96px; border-radius: 50%;
            background: var(--accent-red); color: #fff;
            border: 3px solid #FF7043;
            box-shadow: 0 5px 0 #E64A19, 0 8px 18px rgba(230, 74, 25, 0.25);
            display: flex; flex-direction: column; align-items: center; justify-content: center;
            font-family: inherit; font-size: 20px; line-height: 1.1;
            cursor: pointer; user-select: none;
            margin-bottom: 0; transition: transform 0.1s, box-shadow 0.1s, background 0.1s;
        }
        .send-btn .enter-icon { display: flex; align-items: center; justify-content: center; height: 32px; margin-bottom: 4px; }
        .send-btn .enter-icon svg { width: 36px; height: 32px; display: block; }
        .send-btn:active, .send-btn.sending {
            transform: translateY(5px); box-shadow: 0 0 0 #E64A19;
            background: #FF7043;
        }

        /* === 便签纸 === */
        .paper-card {
            flex: 1;
            background: var(--card-bg);
            border-radius: 20px;
            box-shadow: 0 4px 15px rgba(93,64,55,0.08);
            border: 4px solid #EFEBE9;
            display: flex; flex-direction: column;
            padding: 0 4px 10px;
            position: relative; z-index: 1;
        }

        textarea {
            flex: 1; width: 100%; border: none; outline: none; resize: none;
            background: transparent;
            font-family: var(--font-main);
            font-size: 22px; /* 字体稍微减小以匹配密行距 */
            color: var(--text-main);
            line-height: var(--line-height);
            padding: 0 16px;
            
            /* 顶部留白大幅减小，让文字靠近猫猫 */
            padding-top: var(--header-height);
            /* 底部留两行空白：光标行滚到底部时仍与软键盘保持距离 */
            padding-bottom: calc(var(--line-height) * 2);
            overflow-y: auto;
            -webkit-overflow-scrolling: touch;
            
            background-image: 
                linear-gradient(to bottom, var(--card-bg) var(--header-height), transparent var(--header-height)),
                repeating-linear-gradient(
                    transparent,
                    transparent calc(var(--line-height) - 1px),
                    var(--line-color) calc(var(--line-height) - 1px),
                    var(--line-color) var(--line-height)
                );
            
            background-attachment: local;
            /* 调整背景线：让线位于行高偏下的位置，从而让文字看起来贴着线 */
            background-position: 0 -4px; 
            caret-color: var(--text-main);
        }
        textarea::placeholder { color: #D7CCC8; font-size: 20px; }

        .info-bar {
            text-align: right; padding: 5px 16px 0; font-size: 12px; color: #BCAAA4;
            display: flex; justify-content: space-between;
        }
        .footer-credit { text-align: center; font-size: 11px; color: #D7CCC8; margin-top: 8px; }

        /* 弹窗通用 */
        .modal-overlay {
            position: fixed; top: 0; left: 0; right: 0; bottom: 0;
            background: rgba(93, 64, 55, 0.4); z-index: 999;
            display: none; align-items: center; justify-content: center; backdrop-filter: blur(2px);
        }
        .modal {
            background: #fff; width: 85%; max-width: 320px;
            border-radius: 24px; padding: 24px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.15);
            animation: popUp 0.3s cubic-bezier(0.18, 0.89, 0.32, 1.28);
        }
        @keyframes popUp { from{transform: scale(0.8); opacity:0} to{transform: scale(1); opacity:1} }
        
        .setting-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px; font-size: 16px; }
        .setting-input { width: 70px; padding: 6px; border: 2px solid #EFEBE9; border-radius: 8px; text-align: center; font-family: inherit; font-size: 16px; color: var(--text-main); }
        .font-toggle { padding: 6px 12px; border: 2px solid #FFCC80; border-radius: 10px; background: #FFF3E0; color: var(--text-main); font-family: inherit; font-size: 14px; cursor: pointer; }
        .font-toggle:active { background: #FFE0B2; }
        .modal-btn { width: 100%; padding: 10px; background: var(--accent-orange); color: #fff; border: none; border-radius: 12px; font-family: inherit; font-size: 16px; margin-top: 10px; }
        .danger-btn { background: #FF8A80; border-color: #FFAB91; }
        .danger-btn:active { background: #FF7043; }

        /* === 历史列表 === */
        .history-list { max-height: 55vh; overflow-y: auto; margin: 8px 0 4px; -webkit-overflow-scrolling: touch; }
        .history-item {
            padding: 10px 12px; border: 2px solid #EFEBE9; border-radius: 12px;
            margin-bottom: 8px; cursor: pointer; background: #FFFDFB;
        }
        .history-item:active { background: #FFF3E0; border-color: #FFCC80; }
        .history-text {
            font-size: 14px; line-height: 1.45; color: var(--text-main);
            white-space: pre-wrap; word-break: break-word;
            max-height: 84px; overflow: hidden;
        }
        .history-time { font-size: 11px; color: var(--text-light); margin-top: 5px; text-align: right; }
        .history-empty { text-align: center; color: var(--text-light); font-size: 14px; padding: 24px 0; }
    </style>
</head>
<body>
    <div class="header">
        <div class="brand-container">
            <div class="brand">豆包喵喵</div>
            <div class="cat-slot" id="catAnim">
                <div class="cat-wrapper">
                    <div class="cat-head">
                        <div class="cat-ear left"></div>
                        <div class="cat-ear right"></div>
                        <div class="cat-face">
                            <div class="eyes-row">
                                <div class="cat-eye"></div>
                                <div class="cat-eye"></div>
                            </div>
                            <div class="cat-nose"></div>
                        </div>
                        <div class="whiskers">
                            <div class="whisker left-1"></div>
                            <div class="whisker left-2"></div>
                            <div class="whisker right-1"></div>
                            <div class="whisker right-2"></div>
                        </div>
                    </div>
                    <div class="cat-paw left"></div>
                    <div class="cat-paw right"></div>
                </div>
            </div>
        </div>
        <div class="help-bubble" id="helpBtn">使用帮助?</div>
        <div class="status-container">
            <div class="status-badge disconnected" id="status">断开</div>
            <button class="header-btn" id="settingsBtn" type="button" title="设置">⚙️ 设置</button>
        </div>
    </div>

    <div class="control-area">
        <button class="capsule-btn" id="historyBtn" type="button"><span>🕘</span> 历史</button>
        
        <button class="send-btn" id="sendBtn" type="button" aria-label="发送并按回车">
            <span class="enter-icon" aria-hidden="true"><svg viewBox="0 0 36 32" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><path d="M30 5v10a5 5 0 0 1-5 5H9"/><path d="M15 13l-6 7 6 7"/></svg></span>
            <span>发送</span>
        </button>

        <button class="capsule-btn clear" id="clearBtn"><span>🗑️</span> 清空</button>
    </div>

    <div class="paper-card">
        <textarea 
            id="input" 
            placeholder="点击这里输入文字，回车换行，点「发送」上屏并回车..."
            autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false"
        ></textarea>
        <div class="info-bar">
            <span id="timer"></span>
            <span id="stats">已同步 0 字</span>
        </div>
    </div>

    <div class="footer-credit">Claude和Gemini共同制作的豆包输入法同步程序</div>

    <!-- 弹窗部分 -->
    <div class="modal-overlay" id="settingsModal">
        <div class="modal">
            <h3 style="text-align:center; margin-bottom:20px;">⚙️ 喵喵设置</h3>
            <div class="setting-row">
                <span>发送延迟 (ms)</span>
                <input type="number" class="setting-input" id="debounceDelay" value="500" step="100">
            </div>
            <div class="setting-row">
                <span>自动清空 (s)</span>
                <input type="number" class="setting-input" id="autoClearDelay" value="0" placeholder="0禁用">
            </div>
            <div class="setting-row">
                <span>检测电脑键盘</span>
                <input type="checkbox" id="detectKeyboard" style="width:20px; height:20px;" checked>
            </div>
            <div class="setting-row">
                <span id="fontStatus">字体：原字体</span>
                <button type="button" class="font-toggle" id="fontToggleBtn">切换思源黑体</button>
            </div>
            <div class="setting-row">
                <span>历史条数上限</span>
                <input type="number" class="setting-input" id="historyLimit" value="20" min="1" max="1000">
            </div>
            <div class="setting-row">
                <span>发送历史记录</span>
                <button type="button" class="font-toggle danger-btn" id="clearHistoryBtn">清空全部历史</button>
            </div>
            <button class="modal-btn" onclick="closeModal('settingsModal')">保存设置</button>
        </div>
    </div>

    <div class="modal-overlay" id="historyModal">
        <div class="modal">
            <h3 style="text-align:center; margin-bottom:12px;">🕘 发送历史</h3>
            <div class="history-list" id="historyList"></div>
            <button class="modal-btn" onclick="closeModal('historyModal')">关闭</button>
        </div>
    </div>

    <div class="modal-overlay" id="helpModal">
        <div class="modal">
            <h3 style="text-align:center; margin-bottom:15px;">📖 使用指南</h3>
            <ul style="padding-left: 20px; line-height: 1.6; font-size: 14px; color: var(--text-main);">
                <li style="margin-bottom:8px"><b>基本用法：</b>在横线纸上语音或打字，文字会实时“飞”到电脑光标处。</li>
                <li style="margin-bottom:8px"><b>发送键：</b>点中间「↵ 发送」，先把文字上屏，再让电脑按下 <b>Enter</b>（适合提交/确认），随后自动清空。</li>
                <li style="margin-bottom:8px"><b>回车换行：</b>输入框内按回车为换行，电脑端相当于按下 <b style="background:#eee;padding:0 4px;border-radius:4px">Shift + Enter</b>；长文本可上下滚动，输入时会自动把光标行滚到软键盘上方。</li>
                <li style="margin-bottom:8px"><b>如何清空：</b>手机点「清空」或电脑按 <b style="background:#eee;padding:0 4px;border-radius:4px">F9</b> 均可。</li>
                <li style="margin-bottom:8px"><b>发送历史：</b>每按一次「发送」会保存一条记录；点左下「🕘 历史」可选某条，清空当前文本框后填入，条数上限（默认 20，最多 1000）与一键清空都在「设置」中。</li>
                <li style="margin-bottom:8px"><b>电脑介入（智能续写）：</b><br>当你操作电脑（打字/点击）后，手机会自动“翻篇”，下次输入将作为新段落发送，<b>不会</b>修改你刚才在电脑上编辑的内容。</li>
                <li><b>设置小贴士：</b><br>
                    • <b>发送延迟</b>：语音输入建议设为 300ms 以上，让输入法有时间自动纠错。<br>
                    • <b>检测键盘</b>：开启后才能使用“电脑介入”功能。
                </li>
            </ul>
            <button class="modal-btn" onclick="closeModal('helpModal')">明白啦</button>
        </div>
    </div>

    <script>
        const input = document.getElementById('input');
        const status = document.getElementById('status');
        const stats = document.getElementById('stats');
        const timer = document.getElementById('timer');
        const sendBtn = document.getElementById('sendBtn');
        const catAnim = document.getElementById('catAnim');

        // === A：可视高度随软键盘收缩，避免 textarea 下半部被输入法挡住 ===
        let lastBodyHeight = 0;
        function syncViewportHeight() {
            const vv = window.visualViewport;
            if(vv) {
                const h = Math.round(vv.height);
                if(h > 100 && Math.abs(h - lastBodyHeight) > 1) {
                    document.body.style.height = h + 'px';
                    lastBodyHeight = h;
                }
                if(vv.offsetTop) window.scrollTo(0, 0);
            }
            requestAnimationFrame(keepCaretVisible);
        }
        // === B：输入时把光标行滚到可见区（距底部约 2 行），不贴着键盘 ===
        function keepCaretVisible() {
            if(!input || document.activeElement !== input) return;
            const pos = input.selectionEnd || 0;
            const lineIndex = input.value.slice(0, pos).split('\\n').length - 1;
            const cs = getComputedStyle(input);
            const lh = parseFloat(cs.lineHeight) || 36;
            const padTop = parseFloat(cs.paddingTop) || 0;
            const caretY = padTop + lineIndex * lh;
            const viewTop = input.scrollTop;
            const viewBottom = viewTop + input.clientHeight;
            if(caretY < viewTop + lh || caretY + lh > viewBottom - lh * 2) {
                const targetTop = Math.max(0, Math.min(
                    caretY + lh * 3 - input.clientHeight,
                    input.scrollHeight - input.clientHeight
                ));
                input.scrollTop = targetTop;
            }
        }
        if(window.visualViewport) {
            window.visualViewport.addEventListener('resize', syncViewportHeight);
            window.visualViewport.addEventListener('scroll', syncViewportHeight);
        }
        window.addEventListener('resize', syncViewportHeight);
        input.addEventListener('focus', () => setTimeout(keepCaretVisible, 50));
        input.addEventListener('compositionupdate', () => requestAnimationFrame(keepCaretVisible));
        input.addEventListener('keyup', () => requestAnimationFrame(keepCaretVisible));
        syncViewportHeight();
        
        function openModal(id) { document.getElementById(id).style.display = 'flex'; }
        function closeModal(id) { document.getElementById(id).style.display = 'none'; }
        
        document.getElementById('settingsBtn').onclick = () => openModal('settingsModal');
        document.getElementById('helpBtn').onclick = () => openModal('helpModal');
        document.querySelectorAll('.modal-overlay').forEach(el => el.onclick = (e) => { if(e.target === el) closeModal(el.id); });
        document.getElementById('clearBtn').onclick = performClearWithBlur;
        sendBtn.onclick = performSend;

        const debounceDelayInput = document.getElementById('debounceDelay');
        const autoClearDelayInput = document.getElementById('autoClearDelay');
        const detectKeyboardInput = document.getElementById('detectKeyboard');
        const fontToggleBtn = document.getElementById('fontToggleBtn');
        const fontStatus = document.getElementById('fontStatus');
        const historyLimitInput = document.getElementById('historyLimit');
        const historyList = document.getElementById('historyList');
        const HISTORY_KEY = 'catdbHistory';
        let historyItems = [];

        function getHistoryLimit() {
            const n = parseInt(historyLimitInput.value, 10);
            return Math.min(1000, Math.max(1, isNaN(n) ? 20 : n));
        }
        function loadHistory() {
            try {
                const v = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
                return Array.isArray(v) ? v.filter(x => x && typeof x.text === 'string') : [];
            } catch(e) { return []; }
        }
        function saveHistory() {
            historyItems = historyItems.slice(0, getHistoryLimit());
            try { localStorage.setItem(HISTORY_KEY, JSON.stringify(historyItems)); } catch(e) {}
        }
        function addHistory(text) {
            const t = (text || '').trim();
            if(!t) return;
            historyItems.unshift({ text: t, time: Date.now() });
            saveHistory();
        }
        function renderHistory() {
            historyList.innerHTML = '';
            if(!historyItems.length) {
                const empty = document.createElement('div');
                empty.className = 'history-empty';
                empty.textContent = '暂无发送历史';
                historyList.appendChild(empty);
                return;
            }
            historyItems.forEach((item) => {
                const div = document.createElement('div');
                div.className = 'history-item';
                const txt = document.createElement('div');
                txt.className = 'history-text';
                txt.textContent = item.text;
                const tm = document.createElement('div');
                tm.className = 'history-time';
                const d = new Date(item.time || Date.now());
                tm.textContent = `${d.getMonth()+1}/${d.getDate()} ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
                div.appendChild(txt); div.appendChild(tm);
                div.onclick = () => applyHistoryItem(item.text);
                historyList.appendChild(div);
            });
        }
        function applyHistoryItem(text) {
            if(debounceTimer) clearTimeout(debounceTimer);
            if(autoClearTimer) { clearInterval(autoClearTimer); timer.textContent = ''; }
            suppressInputUntil = 0;
            // 先彻底清空主界面与同步状态，再填入历史文本
            input.value = ''; ignoreLength = 0; lastSentText = '';
            if(ws && ws.readyState === 1) ws.send(JSON.stringify({ type: 'reset' }));
            input.value = text; ignoreLength = 0; lastSentText = '';
            catAnim.classList.add('typing');
            input.setSelectionRange(text.length, text.length);
            requestAnimationFrame(keepCaretVisible);
            const delay = parseInt(debounceDelayInput.value) || 500;
            debounceTimer = setTimeout(() => { sendTextDiff(); catAnim.classList.remove('typing'); }, delay);
            closeModal('historyModal');
            input.focus();
        }
        document.getElementById('historyBtn').onclick = () => { renderHistory(); openModal('historyModal'); };
        document.getElementById('clearHistoryBtn').onclick = () => {
            historyItems = []; saveHistory(); renderHistory();
        };

        function applyFont(mode) {
            const sans = (mode === 'sans' || mode === 'yahei');
            document.body.classList.toggle('font-sans', sans);
            fontStatus.textContent = sans ? '字体：思源黑体' : '字体：原字体';
            fontToggleBtn.textContent = sans ? '恢复原字体' : '切换思源黑体';
        }
        fontToggleBtn.onclick = () => {
            const next = document.body.classList.contains('font-sans') ? 'default' : 'sans';
            localStorage.setItem('fontMode', next);
            applyFont(next);
        };

        function saveSettings() {
            localStorage.setItem('debounceDelay', debounceDelayInput.value);
            localStorage.setItem('autoClearDelay', autoClearDelayInput.value);
            localStorage.setItem('detectKeyboard', detectKeyboardInput.checked);
            const limit = getHistoryLimit();
            historyLimitInput.value = limit;
            localStorage.setItem('historyLimit', String(limit));
            saveHistory();
        }
        function loadSettings() {
            const s1 = localStorage.getItem('debounceDelay');
            const s2 = localStorage.getItem('autoClearDelay');
            const s3 = localStorage.getItem('detectKeyboard');
            const s4 = localStorage.getItem('historyLimit');
            if(s1) debounceDelayInput.value = s1;
            if(s2) autoClearDelayInput.value = s2;
            if(s3 !== null) detectKeyboardInput.checked = s3 === 'true';
            historyLimitInput.value = s4 || 20;
            historyLimitInput.value = getHistoryLimit();
            historyItems = loadHistory().slice(0, getHistoryLimit());
            saveHistory();
            applyFont(localStorage.getItem('fontMode') || 'default');
        }
        [debounceDelayInput, autoClearDelayInput, historyLimitInput].forEach(el => el.addEventListener('change', saveSettings));
        detectKeyboardInput.addEventListener('change', () => {
            saveSettings();
            if(ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'config', detectKeyboard: detectKeyboardInput.checked }));
        });
        loadSettings();

        let ws = null, lastSentText = '', totalSent = 0, ignoreLength = 0;
        let debounceTimer = null, autoClearTimer = null, autoClearCountdown = 0;
        let suppressInputUntil = 0;  // 发送后短暂忽略输入法收起时的回填

        function connect() {
            const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
            ws = new WebSocket(`${protocol}//${location.host}/ws`);
            ws.onopen = () => {
                status.textContent = '已连接'; status.className = 'status-badge connected';
                ws.send(JSON.stringify({ type: 'config', detectKeyboard: detectKeyboardInput.checked }));
            };
            ws.onclose = () => {
                status.textContent = '断开重连中'; status.className = 'status-badge disconnected';
                setTimeout(connect, 2000);
            };
            ws.onerror = () => ws.close();
            ws.onmessage = (e) => {
                const data = JSON.parse(e.data);
                if(data.type === 'clear') performClear();
                else if(data.type === 'clear_with_blur') performClearWithBlur();
                else if(data.type === 'rebase') {
                    ignoreLength = input.value.length; lastSentText = ''; status.textContent = '电脑介入';
                    setTimeout(() => { if(ws.readyState===1) status.textContent='已连接'; }, 2000);
                }
            };
        }

        function performClear() {
            if(debounceTimer) clearTimeout(debounceTimer);
            sendTextDiff();
            input.value = ''; ignoreLength = 0; lastSentText = ''; input.scrollTop = 0;
            if(ws && ws.readyState===1) ws.send(JSON.stringify({ type: 'reset' }));
            if(autoClearTimer) { clearInterval(autoClearTimer); timer.textContent=''; }
        }

        function performClearWithBlur() {
            performClear(); input.blur();
            requestAnimationFrame(() => requestAnimationFrame(() => input.focus()));
        }

        // 发送键：先同步全部文字，再让电脑按下物理 Enter，随后彻底清空网页输入框
        function performSend() {
            const sentText = input.value;
            addHistory(sentText);
            if(debounceTimer) clearTimeout(debounceTimer);
            sendTextDiff();
            sendBtn.classList.add('sending');
            setTimeout(() => sendBtn.classList.remove('sending'), 150);
            if(ws && ws.readyState === 1) {
                ws.send(JSON.stringify({ type: 'enter', text: sentText }));
                ws.send(JSON.stringify({ type: 'reset' }));
            }
            if(autoClearTimer) { clearInterval(autoClearTimer); timer.textContent = ''; }
            // 先失焦让输入法收起组合态，再清空，避免候选词在清空之后回填
            suppressInputUntil = Date.now() + 250;
            input.blur();
            input.value = ''; ignoreLength = 0; lastSentText = ''; input.scrollTop = 0;
            catAnim.classList.remove('typing');
            requestAnimationFrame(() => requestAnimationFrame(() => input.focus()));
            setTimeout(() => {
                input.value = ''; ignoreLength = 0; lastSentText = ''; input.scrollTop = 0;
                catAnim.classList.remove('typing');
            }, 60);
        }

        input.addEventListener('input', () => {
            // 发送后短时间内丢弃输入法收起引起的残留上屏，不回传到电脑
            if(Date.now() < suppressInputUntil) {
                input.value = '';
                return;
            }
            catAnim.classList.add('typing');
            requestAnimationFrame(keepCaretVisible);
            const delay = parseInt(debounceDelayInput.value) || 500;
            if(debounceTimer) clearTimeout(debounceTimer);
            debounceTimer = setTimeout(() => {
                sendTextDiff(); catAnim.classList.remove('typing');
            }, delay);
            
            const acDelay = parseInt(autoClearDelayInput.value) || 0;
            if(autoClearTimer) clearInterval(autoClearTimer);
            if(acDelay > 0 && input.value) {
                autoClearCountdown = acDelay; timer.textContent = `${autoClearCountdown}s后清空`;
                autoClearTimer = setInterval(() => {
                    autoClearCountdown--;
                    if(autoClearCountdown <= 0) { clearInterval(autoClearTimer); performClearWithBlur(); }
                    else timer.textContent = `${autoClearCountdown}s后清空`;
                }, 1000);
            } else timer.textContent = '';
        });

        function sendTextDiff() {
            const full = input.value;
            if(full.length < ignoreLength) ignoreLength = full.length;
            const effective = full.substring(ignoreLength);
            if(effective === lastSentText) return;
            if(ws && ws.readyState===1) {
                ws.send(JSON.stringify({ type: 'diff', oldText: lastSentText, newText: effective }));
                const diff = effective.length - lastSentText.length;
                if(diff > 0) totalSent += diff;
                stats.textContent = `已同步 ${totalSent} 字`;
                lastSentText = effective;
            }
        }

        // 不再拦截 Enter：让输入框正常换行，换行符经 diff 同步后在电脑端按 Shift+Enter

        connect();
        window.onload = () => setTimeout(() => input.focus(), 100);
    </script>
</body>
</html>
'''

def get_local_ip():
    try:
        hostname = socket.gethostname()
        ips = socket.gethostbyname_ex(hostname)[2]
        for ip in ips:
            if ip.startswith('192.168.') or ip.startswith('10.'): return ip
        for ip in ips:
            if ip.startswith('172.') and 16 <= int(ip.split('.')[1]) <= 31: return ip
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]; s.close()
        return ip
    except: return '127.0.0.1'

def compute_diff(old, new):
    common = 0
    for i in range(min(len(old), len(new))):
        if old[i] == new[i]: common += 1
        else: break
    return len(old) - common, new[common:]

def type_text(text):
    """上屏文本；其中的换行符映射为电脑端物理 Shift+Enter。"""
    global typing_in_progress
    if not text: return
    typing_in_progress = True
    with clipboard_lock:
        try: orig = pyperclip.paste()
        except: orig = ''
        try:
            parts = text.split('\n')
            for idx, part in enumerate(parts):
                if part:
                    pyperclip.copy(part)
                    if platform.system() == 'Darwin': pyautogui.hotkey('command', 'v')
                    else: pyautogui.hotkey('ctrl', 'v')
                    time.sleep(0.08)
                if idx < len(parts) - 1:
                    pyautogui.hotkey('shift', 'enter')
                    time.sleep(0.05)
        finally:
            try: pyperclip.copy(orig)
            except: pass
    typing_in_progress = False

def press_enter():
    """发送键：相当于电脑端按下物理 Enter。"""
    global typing_in_progress
    typing_in_progress = True
    try:
        pyautogui.press('enter')
        time.sleep(0.05)  # 避免自身模拟按键触发「电脑介入」检测
    finally:
        typing_in_progress = False

def send_backspaces(count):
    global typing_in_progress
    if count <= 0: return
    typing_in_progress = True
    try:
        for i in range(count):
            pyautogui.press('backspace')
            if i < count - 1: time.sleep(0.04)
    finally: typing_in_progress = False

async def handle_index(req): return web.Response(text=HTML_PAGE, content_type='text/html')
async def handle_websocket(req):
    global synced_text
    ws = web.WebSocketResponse()
    await ws.prepare(req)
    connected_clients.add(ws)
    print('📱 手机已连接')
    try:
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                data = json.loads(msg.data)
                if data.get('type') == 'config':
                    client_configs[ws] = {'detect_keyboard': data.get('detectKeyboard')}
                elif data.get('type') == 'diff':
                    global rebase_triggered, pending_strip_punctuation
                    new_txt = data.get('newText', '')
                    d_cnt, add_txt = compute_diff(synced_text, new_txt)
                    # 触发增量/清空后，下一次无回退的输入才剪除句首标点
                    if pending_strip_punctuation and d_cnt == 0 and add_txt:
                        # 中英文常见标点符号（不含书名号、方括号等成对符号，但保留引号）
                        punctuations = "，。、；：？！""''·…—～,.;:?!'\""
                        if add_txt[0] in punctuations:
                            add_txt = add_txt[1:]  # 只剪除发送内容的标点
                            print(f'✂️ 去除开头标点')
                        pending_strip_punctuation = False  # 只处理一次
                    rebase_triggered = False  # 手机端有新输入，重置增量触发标志
                    if d_cnt: send_backspaces(d_cnt); print(f'⌫ {d_cnt}')
                    if add_txt: type_text(add_txt); print(f'⌨️ {add_txt}')
                    synced_text = new_txt
                elif data.get('type') == 'enter':
                    sent_text = data.get('text', '')
                    press_enter()
                    print('-' * 50)
                    print(f'📤 发送内容 [{time.strftime("%H:%M:%S")}]:')
                    print(sent_text if sent_text else '(空)')
                    print('⏎ 已按 Enter')
                    print('-' * 50)
                elif data.get('type') == 'reset':
                    synced_text = ""
                    pending_strip_punctuation = True  # 清空后下次输入需要检查标点
                    print('🔄 重置')
    finally: connected_clients.discard(ws); client_configs.pop(ws, None); print('📱 断开')
    return ws

async def broadcast_clear_with_blur():
    for ws in list(connected_clients):
        try: await ws.send_json({'type': 'clear_with_blur'})
        except: pass

async def broadcast_rebase():
    for ws in list(connected_clients):
        try: await ws.send_json({'type': 'rebase'})
        except: pass

def reset_synced_text():
    global synced_text, rebase_triggered, pending_strip_punctuation
    if typing_in_progress: return
    if rebase_triggered: return  # 已触发过增量模式，等待手机端新输入后再允许触发
    if synced_text:
        synced_text = ""
        rebase_triggered = True  # 标记已触发
        pending_strip_punctuation = True  # 下次输入需要检查标点
        print('🔄 电脑端输入，触发增量同步')
        if main_loop: asyncio.run_coroutine_threadsafe(broadcast_rebase(), main_loop)

def setup_hotkey():
    global main_loop
    hotkey = CONFIG.get('hotkey', '').strip()
    IGNORED = {'shift','ctrl','alt','cmd','num_lock','scroll_lock','home','end','page_up','page_down','insert','escape','print_screen','pause','f1','f2','f3','f4','f5','f6','f7','f8','f9','f10','f11','f12'}
    try:
        from pynput import keyboard, mouse

        # 键盘监听
        def on_press(key):
            try:
                k = key.char if hasattr(key, 'char') else key.name
                if not k: return
                if hotkey and k.lower() == hotkey.lower():
                    if main_loop: asyncio.run_coroutine_threadsafe(broadcast_clear_with_blur(), main_loop)
                    return
                if k.lower() not in IGNORED and any(c.get('detect_keyboard') for c in client_configs.values()):
                    reset_synced_text()
            except: pass

        # 鼠标监听 - 左键点击触发增量模式
        def on_click(x, y, button, pressed):
            try:
                # 只在左键按下时触发，释放时不触发
                if button == mouse.Button.left and pressed:
                    if any(c.get('detect_keyboard') for c in client_configs.values()):
                        reset_synced_text()
            except: pass

        keyboard.Listener(on_press=on_press).start()
        mouse.Listener(on_click=on_click).start()
        if hotkey: print(f'🎹 热键: [{hotkey}]')
        print('🖱️ 鼠标左键监测已启用')
    except: print('⚠️  热键需安装 pynput')

async def main():
    global main_loop
    main_loop = asyncio.get_event_loop()
    app = web.Application()
    app.router.add_get('/', handle_index)
    app.router.add_get('/ws', handle_websocket)
    runner = web.AppRunner(app)
    await runner.setup()
    port = CONFIG.get('port', 5000)
    await web.TCPSite(runner, '0.0.0.0', port).start()
    
    print('='*50 + f'\n🚀 豆包喵喵服务已启动\n📱 手机访问: http://{get_local_ip()}:{port}\n' + '='*50)
    setup_hotkey()
    while True: await asyncio.sleep(3600)

if __name__ == '__main__':
    try: asyncio.run(main())
    except KeyboardInterrupt: print('\n👋 喵喵休息了')