"""游戏翻译助手 —— 入口。

用法：
    python main.py                正常启动（托盘常驻）
    python main.py --settings     启动后直接打开设置
    python main.py --verbose      输出调试日志
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import sys
import threading
import traceback
from pathlib import Path


def app_dir() -> Path:
    """程序所在目录（打包后的 exe 目录，或源码根目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    """日志、锁文件等运行时数据目录。"""
    base = app_dir()
    try:
        base.mkdir(parents=True, exist_ok=True)
        probe = base / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return base
    except OSError:
        fallback = Path.home() / ".gametranslator"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def setup_logging(verbose: bool) -> Path:
    log_dir = data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "translator.log"
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    root = logging.getLogger("translator")
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    file_handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3,
                                                         encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    try:
        if sys.stderr is not None and sys.stderr.isatty():
            console = logging.StreamHandler()
            console.setFormatter(fmt)
            root.addHandler(console)
    except Exception:  # pythonw 下没有控制台
        pass
    return log_file


def _install_excepthooks(log_file: Path) -> None:
    log = logging.getLogger("translator")

    def report(kind, value, tb) -> None:
        log.error("未捕获的异常：\n%s", "".join(traceback.format_exception(kind, value, tb)))

    def show_error(text: str) -> None:
        """优先用 Qt 弹窗；Qt 还没起来（或已崩）时退回 Win32 MessageBox。"""
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(None, "游戏翻译助手 - 程序出错了", text)
                return
        except Exception:  # pragma: no cover
            pass
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, "游戏翻译助手 - 程序出错了", 0x10)
        except Exception:  # pragma: no cover
            pass

    def hook(exc_type, exc_value, exc_tb) -> None:
        report(exc_type, exc_value, exc_tb)
        show_error(f"{exc_type.__name__}: {exc_value}\n\n详细信息已写入日志：\n{log_file}")

    sys.excepthook = hook
    threading.excepthook = lambda args: report(args.exc_type, args.exc_value, args.exc_traceback)


def _lock_owner_pid(lock) -> int:
    try:
        info = lock.getLockInfo()
        # PySide6 返回 (pid, hostname, appname) 或 (ok, pid, hostname, appname)
        return int(next(v for v in info if isinstance(v, int) and not isinstance(v, bool)))
    except Exception:  # noqa: BLE001
        logging.getLogger("translator.main").debug("读取锁文件 PID 失败")
        return 0


def _find_ipc_hwnd(pid: int) -> int:
    from app.hotkeys import IPC_WINDOW_TITLE
    from app.winutil import find_window_by_process, find_window_by_title

    hwnd = find_window_by_process(pid, IPC_WINDOW_TITLE) if pid else 0
    if not hwnd:
        hwnd = find_window_by_title(IPC_WINDOW_TITLE)
    return hwnd


def _takeover_running_instance(hwnd: int, *, upgrade_running: bool, timeout: float = 2.5) -> bool:
    """通知低权限或热键实现过旧的实例退出。"""
    import time

    from app.hotkeys import IPC_VERSION, IPC_VERSION_PROPERTY, WM_APP_QUIT
    from app.winutil import (get_window_pid, get_window_property, integrity_level, integrity_level_name,
                             is_window_valid, post_message, process_integrity_level)

    pid = get_window_pid(hwnd)
    if not pid:
        return False
    existing_il = process_integrity_level(pid)
    my_il = integrity_level()
    if existing_il is None or my_il < existing_il:
        return False
    version = get_window_property(hwnd, IPC_VERSION_PROPERTY)
    if my_il == existing_il and (not upgrade_running or version >= IPC_VERSION):
        return False

    log = logging.getLogger("translator.main")
    log.info("通知运行中的实例退出（PID %s，%s 权限，热键协议 %s）",
             pid, integrity_level_name(existing_il), version)
    if not post_message(hwnd, WM_APP_QUIT):
        return False
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if not is_window_valid(hwnd):
            return True
        time.sleep(0.05)
    return False


def _claim_instance(lock, *, upgrade_running: bool = False) -> int | None:
    """取得单实例锁后继续启动（None），或返回应退出的代码。"""
    import time

    from app import APP_TITLE
    from app.hotkeys import WM_APP_ACTIVATE
    from app.winutil import post_message

    log = logging.getLogger("translator.main")
    owned = lock.tryLock(200)
    hwnd = _find_ipc_hwnd(0 if owned else _lock_owner_pid(lock))
    if not owned and not hwnd:
        # 另一个实例可能正处于拿到锁、创建 IPC 窗口之间。
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if lock.tryLock(100):
                owned = True
                break
            hwnd = _find_ipc_hwnd(_lock_owner_pid(lock))
            if hwnd:
                break
    if hwnd and _takeover_running_instance(hwnd, upgrade_running=upgrade_running):
        if owned or lock.tryLock(500):
            log.info("已接管旧实例，重新注册快捷键")
            return None
        hwnd = _find_ipc_hwnd(_lock_owner_pid(lock))
    elif not hwnd and owned:
        return None

    if owned:
        lock.unlock()
    if hwnd and post_message(hwnd, WM_APP_ACTIVATE):
        log.info("已有实例在运行，已通知它显示主界面")
        return 0

    log.error("存在单实例锁，但无法唤起已有窗口")
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, "无法唤起已运行的游戏翻译助手，请从托盘打开。", APP_TITLE, 0x30)
    except Exception:  # pragma: no cover
        pass
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="游戏翻译助手：截图翻译 + 中文输入翻译")
    parser.add_argument("--settings", action="store_true", help="启动后直接打开主界面（设置）")
    parser.add_argument("--minimized", action="store_true",
                        help="启动后不显示主界面和托盘气泡，只在托盘待命（配合开机自启）")
    parser.add_argument("--selftest", action="store_true",
                        help="运行环境自检（窗口、抓屏、防截屏、快捷键、配置），结果写入日志后退出")
    parser.add_argument("--verbose", action="store_true", help="输出调试日志")
    parser.add_argument("--upgrade-running", action="store_true", help="更新热键实现后接管旧的运行实例")
    args = parser.parse_args(argv)

    log_file = setup_logging(args.verbose)
    _install_excepthooks(log_file)
    log = logging.getLogger("translator.main")

    # 必须先导入 app（它会预加载 Windows 系统 ICU），再导入 PySide6，
    # 否则在 Anaconda/conda 创建的虚拟环境里 Qt 的 DLL 会加载失败。详见 app/runtime.py。
    import app  # noqa: F401
    from app import APP_NAME, APP_TITLE, __version__
    from app.app import TranslatorApp
    from app.config import _is_dir_writable, _low_integrity_config_dir, user_config_dir
    from app.ui.style import APP_FONT_FAMILY, APP_QSS, make_app_icon
    from PySide6.QtCore import QLockFile, Qt
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    # 源码、打包版和不同安装目录共用单实例锁。IPC 查找也能识别使用旧锁路径的版本。
    shared_dir = _low_integrity_config_dir() if sys.platform == "win32" else user_config_dir()
    lock_dir = shared_dir if _is_dir_writable(shared_dir) else data_dir()
    lock = QLockFile(str(lock_dir / ".translator.lock"))
    exit_code = _claim_instance(lock, upgrade_running=args.upgrade_running)
    if exit_code is not None:
        return exit_code

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setOrganizationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setFont(QFont(APP_FONT_FAMILY, 10))
    app.setStyleSheet(APP_QSS)
    app.setWindowIcon(make_app_icon())

    log.info("启动 %s %s  Python %s", APP_TITLE, __version__, sys.version.split()[0])
    controller = TranslatorApp(app)
    if args.selftest:
        from app import selftest

        ok = selftest.run(controller)
        log.info("自检退出，结果 %s", "OK" if ok else "FAILED")
        lock.unlock()
        return 0 if ok else 2
    controller.start(show_window=not args.minimized)
    if args.settings:
        controller.show_main_window()

    rc = app.exec()
    lock.unlock()
    log.info("退出，代码 %s", rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
