# SPDX-License-Identifier: MIT

"""终端界面层（需要可选依赖 textual）。"""

from .app import ChatApp, launch

__all__ = ["ChatApp", "launch"]
