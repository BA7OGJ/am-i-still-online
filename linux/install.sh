#!/usr/bin/env bash
# Presence Linux 客户端安装脚本（docs/10 §6/§7）
#
# 做的事情：
#   1. 检测发行版（Debian/Ubuntu、Arch）并安装系统包（不再需要 xlib/dbus 系包）；
#   2. 创建用户级 venv（~/.local/share/presence/venv）并安装 ../core 与本包；
#   3. 写入 ~/.local/bin/presence-client 启动器；
#   4. 安装 systemd user unit 并 daemon-reload + enable --now。
#
# 说明：本脚本只在 Linux 上执行；以普通用户运行（无需 root，除安装系统包时 sudo）。
# 隐私边界：脚本不创建任何 Token，Token 由 `presence-client init` 写入凭据库。

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd "${HERE}/../core" && pwd)"
VENV_DIR="${HOME}/.local/share/presence/venv"
BIN_DIR="${HOME}/.local/bin"
UNIT_DIR="${HOME}/.config/systemd/user"
CONFIG_DIR="${HOME}/.config/presence"

log() { printf '[presence] %s\n' "$*"; }
die() { printf '[presence] 错误：%s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- 发行版检测
detect_distro() {
  if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    printf '%s' "${ID:-unknown}"
  else
    printf '%s' "unknown"
  fi
}

install_packages() {
  local distro="$1"
  case "${distro}" in
    debian | ubuntu)
      # 收缩后只剩：venv/pip、PyYAML（core 依赖）、libglib2.0-bin（提供 gdbus，
      # 用于订阅 logind 的挂起/关机信号；缺失时客户端自动降级为仅 SIGTERM）。
      sudo apt-get update
      sudo apt-get install -y python3-venv python3-pip python3-yaml libglib2.0-bin
      ;;
    arch)
      sudo pacman -Sy --needed --noconfirm python python-pip python-yaml glib2
      ;;
    *)
      die "未支持的发行版：${distro}（docs/10 仅承诺 Debian/Ubuntu/Arch）"
      ;;
  esac
}

# ---------------------------------------------------------------- venv 与安装
install_python_package() {
  python3 -m venv "${VENV_DIR}"
  # 优先使用系统包（docs/10 §7 要求先装系统依赖），缺依赖时回退联网安装。
  if "${VENV_DIR}/bin/python" -c "import yaml" >/dev/null 2>&1; then
    "${VENV_DIR}/bin/pip" install --no-deps -e "${CORE_DIR}" -e "${HERE}"
  else
    "${VENV_DIR}/bin/pip" install -e "${CORE_DIR}" -e "${HERE}"
  fi
}

write_launcher() {
  mkdir -p "${BIN_DIR}"
  cat >"${BIN_DIR}/presence-client" <<EOF
#!/usr/bin/env bash
# Presence 客户端启动器（由 install.sh 生成）
exec "${VENV_DIR}/bin/python" -m presence_linux "\$@"
EOF
  chmod 0755 "${BIN_DIR}/presence-client"
}

install_systemd_unit() {
  mkdir -p "${UNIT_DIR}" "${CONFIG_DIR}"
  cp "${HERE}/systemd/presence-client.service" "${UNIT_DIR}/presence-client.service"
  chmod 0644 "${UNIT_DIR}/presence-client.service"
  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload
    systemctl --user enable --now presence-client.service || log "systemd 启用失败，可稍后手动执行"
  else
    log "未检测到 systemctl，跳过 systemd 安装"
  fi
}

main() {
  local distro
  distro="$(detect_distro)"
  log "检测到发行版：${distro}"
  install_packages "${distro}"
  install_python_package
  write_launcher
  install_systemd_unit
  log "安装完成。下一步："
  log "  presence-client init --base-url https://example.com/api/v1 --admin-token <管理员Token>"
  log "  presence-client run"
}

main "$@"
