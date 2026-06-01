#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Share Talk -> Video Builder — CLI入口

用法:
  # 文稿→视频（第三代）
  python run.py                      # 全流程
  python run.py --step 1             # 只解析文稿
  python run.py --step 2             # 只生成音频
  python run.py --step 3             # 只截图幻灯片
  python run.py --step 4             # 只组装视频
  python run.py --provider external  # 使用外部音频文件

  # 片段→成品（第一代+第二代合并）
  python run.py assemble             # 后期合成（裁剪+拼接+字幕+logo+BGM）

  # 全流程（文稿→片段→成品）
  python run.py pipeline             # 一站式
"""
import sys
from builder.main import main

if __name__ == "__main__":
    main()
