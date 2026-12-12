"""模态设置对话框：包一层 SettingsForm + 保存 / 取消 / 恢复默认。

日常使用请走主窗口（关闭即最小化到托盘）；这个对话框给自检和脚本化的"一次性设置"流程用。
"""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..config import Config
from .settings_form import HotkeyEdit, SettingsForm  # noqa: F401  (HotkeyEdit 向后兼容再导出)

__all__ = ["SettingsDialog", "HotkeyEdit", "SettingsForm"]


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, parent: QWidget | None = None, first_run: bool = False):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("欢迎使用游戏翻译助手 · 请先完成设置" if first_run else "设置 · 游戏翻译助手")
        self.setMinimumWidth(600)

        self.form = SettingsForm(cfg)
        # 向后兼容：旧代码/测试直接访问这些控件名
        for name in (
            "ed_base", "ed_key", "ed_vision", "ed_text", "ed_extra", "sp_timeout",
            "btn_test_text", "btn_test_vision", "lbl_test",
            "hk_capture", "hk_input", "hk_recapture",
            "cmb_lang", "cmb_upscale", "sp_font", "chk_auto_copy", "chk_no_focus",
        ):
            setattr(self, name, getattr(self.form, name))
        self.lbl_save_error = self.form.lbl_error

        self.btn_save = QPushButton("保存")
        self.btn_save.setProperty("accent", "true")
        self.btn_save.setDefault(True)
        self.btn_cancel = QPushButton("取消")
        self.btn_reset = QPushButton("恢复默认")
        self.btn_reset.setToolTip("把所有设置恢复成默认值（不会立即保存，需再点保存）")
        bottom = QHBoxLayout()
        bottom.addWidget(self.btn_reset)
        bottom.addStretch(1)
        bottom.addWidget(self.btn_cancel)
        bottom.addWidget(self.btn_save)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)
        if first_run:
            hint = QLabel("先到大模型平台申请一个 API Key 填到「接口」页，然后点「测试连接」确认可用，最后保存即可。")
            hint.setWordWrap(True)
            hint.setProperty("role", "muted")
            root.addWidget(hint)
        root.addWidget(self.form, 1)
        root.addLayout(bottom)

        self.btn_save.clicked.connect(self._on_save)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_reset.clicked.connect(self._on_reset)
        self.finished.connect(lambda _r: self.form.stop_test())

    # ---- 兼容旧接口 ---------------------------------------------------------
    _select_data = staticmethod(SettingsForm._select_data)

    def _collect_api(self):
        return self.form.collect_api()

    def _on_reset(self, confirmed: bool = False) -> None:
        self.form.reset_defaults(confirmed=confirmed)

    def _on_save(self) -> None:
        if self.form.save_to_cfg():
            self.accept()
