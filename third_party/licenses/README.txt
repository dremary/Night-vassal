Nightvassal 第三方组件许可证
==============================

本目录（发布包中位于 _internal\third_party\licenses）列出实际组件及仍使用的
第三方内容的许可。相同 GNU 许可共用一份原文；原始游戏参数或地图 CSV
不因内容一致而自动继承参考工具许可证。Nightvassal 自身使用 AGPL-3.0，
完整文本为 LICENSE；游戏素材权利属于游戏权利人。
目录与数据的上游来源见 THIRD_PARTY_NOTICES.txt。游戏素材的独立权利范围见
GAME_ASSETS_NOTICE.txt；该声明不是游戏素材授权证书。
再分发二进制时应同时提供相应版本的源码及构建材料，并保留上游许可与署名。

路径均相对发布包根目录。

参考内容与共用许可
------------------
NightreignQuickRef 的部分分类、叠加性及人工说明仍保留：GPL-3.0-only.txt。
GPL-3.0 共用 GPL-3.0-only.txt，AGPL-3.0 共用 LICENSE，不另放工具名称副本。
计算器的动作整理等仍有使用，不以本项目许可代作者授予其资料的额外许可。

Source Han Serif 2.003 (CN Regular / Bold)
  Copyright 2017-2022 Adobe; SIL Open Font License 1.1.
  文件：_internal\app\ui\assets\fonts\SourceHanSerifCN-Regular.otf、SourceHanSerifCN-Bold.otf
  文本：source-han-serif-OFL-1.1.txt
  来源及文件摘要：_internal\app\ui\assets\fonts\manifest.json

Qt 与 Qt for Python（PySide6、shiboken6）6.11.2
  许可证：LGPL-3.0-only
  文件：_internal\PySide6\ 下的 Qt6*.dll、plugins\、translations\、*.pyd、
        pyside6.abi3.dll；_internal\shiboken6\
  文本：LGPL-3.0-only.txt、GPL-3.0-only.txt（LGPL-3.0 以 GPL-3.0 为基础，须一并提供）

Qt 内含的第三方代码
  许可证：MIT、BSD-2/3-Clause、FTL、IJG、Libpng、Zlib、libtiff、Unicode-3.0、
          MPL-2.0 等，逐项见文本
  文件：同上的 Qt6*.dll 与 plugins\
  文本：Qt-third-party.txt

Python 3.13 / 3.14 及其 Windows 版内含组件（bzip2、libffi、zstd、OpenSSL 等）
  许可证：PSF-2.0；各内含组件见文本
  文件：Nightvassal.exe 内的 Python 模块、_internal\python3.dll、python313.dll / python314.dll、
        base_library.zip、*.pyd、libffi-8.dll、libcrypto-3.dll、libssl-3.dll
  文本：Python.txt

Microsoft Visual C++ 运行库
  条款：Microsoft 可再分发代码条款
  文件：_internal\ 及其子目录中的 MSVCP140*.dll、VCRUNTIME140*.dll
  文本：Python.txt 中的 “Additional Conditions for this Windows binary build”

cryptography
  许可证：Apache-2.0（原项目为 Apache-2.0 或 BSD-3-Clause 双许可，此处选用 Apache-2.0）
  文件：_internal\cryptography\
  文本：Apache-2.0.txt

PyInstaller 与 pyinstaller-hooks-contrib 的运行时钩子
  许可证：Apache-2.0；PyInstaller 引导程序为 GPL-2.0-or-later 并附“引导程序例外”，
          嵌入后的分发不受 GPL 限制
  文件：Nightvassal.exe
  文本：Apache-2.0.txt；PyInstaller-COPYING.txt；pyinstaller-hooks-contrib-LICENSE.txt

PyYAML
  许可证：MIT
  文件：Nightvassal.exe 内的 yaml 模块、_internal\yaml\
  文本：PyYAML.txt

cffi（_cffi_backend）
  许可证：MIT 或 MIT-0，依实际分发版本的许可原文为准
  文件：_internal\_cffi_backend.*.pyd
  文本：cffi-LICENSE.txt；实际版本见 runtime-versions.json

me3（由官方稳定发行包取得）
  许可证：MIT 或 Apache-2.0
  文件：_internal\merchant_container\me3\bin\
  文本：_internal\merchant_container\me3\LICENSE-MIT、LICENSE-APACHE
  版本和哈希：_internal\merchant_container\me3\release.json
  来源：https://github.com/garyttierney/me3

LGPL 说明
---------
Qt 与 Qt for Python 以独立的动态链接库随附，可以用自行编译的兼容版本替换
_internal\PySide6、_internal\shiboken6 中的同名文件。对应源代码：
  Qt:          https://download.qt.io/official_releases/qt/
  Qt for Python: https://download.qt.io/official_releases/QtForPython/pyside6/
Qt6Network.dll 内含的 Public Suffix List 采用 MPL-2.0，其源形式见
https://publicsuffix.org/list/


致谢
----
Portions of this software are copyright (c) The FreeType Project
(https://freetype.org). All rights reserved.

This software is based in part on the work of the Independent JPEG Group.

python-zstandard：BSD-3-Clause；内含 zstd：BSD-3-Clause；文本见 python-zstandard.txt、zstd-BSD-3-Clause.txt。
具体运行时版本以runtime-versions.json为准，按实际版本选择对应的 Qt 与 Qt for Python 源代码。
