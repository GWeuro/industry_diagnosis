#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python}"

cd "${APP_DIR}"

pause() {
    echo
    read -r -p "按回车返回菜单..."
}

run_pipeline() {
    local mode="$1"
    "${PYTHON_BIN}" main.py "${mode}"
}

run_diagnosis_in_tmux() {
    local mode="$1"
    local task_name
    local session_name
    local log_file
    local command

    if ! command -v tmux >/dev/null 2>&1; then
        echo "未检测到 tmux，未启动诊断任务。请先安装 tmux 后重试。"
        return 1
    fi

    if [[ "${mode}" == "6" ]]; then
        task_name="recompute"
    else
        task_name="resume"
    fi
    session_name="industry-diagnosis-${task_name}-$(date +%Y%m%d-%H%M%S)-${RANDOM}"
    log_file="${APP_DIR}/logs/${session_name}.log"
    mkdir -p "${APP_DIR}/logs"

    printf -v command 'set -o pipefail; %q main.py %q 2>&1 | tee -a %q; exit ${PIPESTATUS[0]}' \
        "${PYTHON_BIN}" "${mode}" "${log_file}"
    tmux new-session -d -s "${session_name}" -c "${APP_DIR}" "bash -lc $(printf '%q' "${command}")"

    cat <<EOF
✓ 已在 tmux 会话中启动诊断任务。
  会话名: ${session_name}
  日志: ${log_file}
  可按 Ctrl-b d 脱离会话；之后用以下命令重新连接：
    tmux attach -t ${session_name}
EOF

    if [[ -n "${TMUX:-}" ]]; then
        echo "当前已处于 tmux 中，请在新终端使用上面的 attach 命令查看任务。"
    else
        tmux attach-session -t "${session_name}"
    fi
}

run_tests() {
    cd "${APP_DIR}"
    "${PYTHON_BIN}" -m unittest discover -s tests -p 'test_*.py'
}

show_paths() {
    cat <<EOF
应用目录: ${APP_DIR}
测试目录: ${APP_DIR}/tests
Python: $("${PYTHON_BIN}" --version 2>&1)

常用数据目录:
  导入文件: ${APP_DIR}/data/import_data.xlsx
  导出批次: ${APP_DIR}/data/export
  手工下载: ${APP_DIR}/data/downloads
  诊断报告: ${APP_DIR}/data/reports
  日志目录: ${APP_DIR}/logs
EOF
}

show_git_status() {
    git status --short --branch
}

install_dependencies() {
    echo "将使用当前 Python 环境安装/更新 requirements.txt 中的依赖。"
    read -r -p "确认继续？(y/n): " ans
    case "${ans}" in
        y|Y)
            "${PYTHON_BIN}" -m pip install -r requirements.txt
            ;;
        *)
            echo "已取消依赖安装。"
            ;;
    esac
}

show_menu() {
    clear
    cat <<'EOF'
企业数据处理项目菜单
============================================================
业务流程
  1. 完整流程：导入（增量/全量快照）-> 提取导出 -> API 自动解析入库
  2. 仅第一部分：导入（增量/全量快照）-> 提取名称 -> 生成上传批次
  3. 仅第二部分：提示天眼查手动操作流程
  4. 仅第二部分：调用 API 自动处理并入库
  5. 仅第三部分：解析手工下载报告 -> 自动去重入库
  6. 重算当前有效企业行业诊断（tmux 后台运行、可断点续跑）
  7. 继续当前有效范围内未完成诊断（tmux 后台运行、断点续传）
  8. 仅生成 Excel 诊断报告
  9. 自动转换导入文件格式 (任意格式 -> 标准 CSV)

开发与维护
  t. 运行当前测试
  p. 显示项目路径和数据目录
  g. 显示 Git 状态
  i. 安装/更新 Python 依赖
  q. 退出
============================================================
EOF
}

while true; do
    show_menu
    read -r -p "请选择: " choice

    case "${choice}" in
        1|2|3|4|5|8|9)
            run_pipeline "${choice}"
            pause
            ;;
        6|7)
            run_diagnosis_in_tmux "${choice}"
            pause
            ;;
        t|T)
            run_tests
            pause
            ;;
        p|P)
            show_paths
            pause
            ;;
        g|G)
            show_git_status
            pause
            ;;
        i|I)
            install_dependencies
            pause
            ;;
        q|Q)
            exit 0
            ;;
        *)
            echo "无效选项: ${choice}"
            pause
            ;;
    esac
done
