# pyClock / pyPet

基于 ESP32-C3 桌面彩屏硬件 `pyClock` 的 MicroPython 开源项目。本仓库包含全新打造的复古彩色像素电子宠物 **pyPet**，并完整保留原始天气时钟例程、固件与硬件资料。

## 核心特性（pyPet）

- **离线单键畅玩**：通电即玩，无需联网即可完成全部养成操作；通过 `GPIO9` 双边沿中断采样，支持短按切图标、双击执行动作、长按 1 秒查看详情图鉴、超长按 6 秒呼出热点配网。
- **四阶段进化与图鉴**：`神秘蛋 → 小软团 → 跳跳兽 → 4 种成年分支（元气猫猫兽 / 贪吃胖龙 / 熬夜小幽灵 / 佛系史莱姆）`，成年形态永久收录进 `DEX X/4` 图鉴，支持保留图鉴重孵新蛋。
- **断电防丢档与冬眠保护**：采用 `/pet_save.json` + `/pet_save.bak` + `/pet_save.tmp` 双文件原子写入与 CRC32 校验；久未通电时自动进入温和冬眠结算，且采用不死机制，不会因疏忽清档。
- **可选 Wi-Fi 与手机中文面板**：支持 `pyPet-Setup` 热点配网（2.4GHz），联网后自动同步 UTC+8 昼夜背景与作息，并开放局域网手机中文控制页面（实时状态、快捷互动、改名、日志查看与体验加速）。

完整玩法、按键表与排查说明请参阅：[pyPet 使用手册](docs/pyPet-使用手册.md)。

## 硬件资源

- **主控**：ESP32-C3（4 MB Flash，支持 2.4GHz Wi-Fi / BLE）
- **屏幕**：1.54 寸 IPS 彩屏（240×240）
- **交互**：1 × 物理按键（`GPIO9`）、1 × 蓝色 LED（`GPIO2`）
- **接口**：1 × 传感器接口（XH-1.25MM-3P）、1 × Type-C（供电 / 下载 / REPL 调试）

## 目录结构

| 目录 | 说明 |
| :--- | :--- |
| `pet/` | `pyPet` 电子宠物板端 MicroPython 源码（状态机、双文件存储、中断按键 HAL、像素精灵、局部渲染器、Wi-Fi/Web 服务） |
| `tools/` | 串口部署工具 `deploy_pet.py`（Raw-Paste 流控 + CRC32 校验）与精灵预览导出工具 `preview_sprites.py` |
| `tests/` | 基于标准库 `unittest` 的单元测试套件 |
| `docs/` | [使用手册](docs/pyPet-使用手册.md) 与设计/实现文档 |
| `code/` | 原始天气时钟 MicroPython 例程代码 |
| `firmware/` | 适配 `pyClock` 的 MicroPython 固件镜像 |
| `hardware/` | 硬件原理图与尺寸图等资料 |

## 快速开始

### 1. 部署 pyPet 到开发板

将 `pyClock` 通过 Type-C 连接电脑，执行（需安装 `pyserial`，默认保留板上宠物存档与 Wi-Fi 配置）：

```bash
python3 tools/deploy_pet.py --port /dev/cu.usbmodem1101
```

首次从旧天气时钟切换时可附加 `--clean-legacy` 清理旧天气资源；如需同时写入 Wi-Fi 配置可附加 `--write-wifi "SSID" "PASSWORD"`。

### 2. 运行单元测试与预览精灵

```bash
# 运行全部单元测试（仅依赖 Python 标准库）
python3 -W error -m unittest discover -s tests -v

# 导出全部像素精灵与图标预览图
python3 tools/preview_sprites.py /tmp/pypet_sprites_preview.png
```

## 许可协议

本项目采用 [MIT License](LICENSE) 开源许可。
