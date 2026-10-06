"""Builtin tool entries the general agent sees (spec 005 §5.2).

The catalog is a *discovery* surface — the actual tool execution lives
in the harness (deer-flow side). `doc` is the lazy `.md` body written
to `capabilities/<name>.md` when the model asks for detail.
"""

from __future__ import annotations

from .registry import CapabilityEntry

BUILTIN_TOOLS: tuple[CapabilityEntry, ...] = (
    CapabilityEntry(
        name="bash",
        kind="tool",
        summary="Chạy lệnh shell trong workspace (đã cắt net/env theo sandbox)",
        when_to_use="xử lý file, chạy script nhỏ, kiểm tra nhanh",
        inputs=("command",),
        outputs=("stdout/stderr text",),
        cost_hint="low",
        load_ref="tool:bash",
        doc=(
            "# bash\n\n"
            "Chạy `/bin/sh -c <command>` trong workspace.\n\n"
            "- cwd = workspace root; mọi đường dẫn tương đối.\n"
            "- Mạng bị cắt (deny_all). Env whitelist — không có key/bí mật.\n"
            "- Timeout mặc định theo cấu hình kernel.\n"
            "- Không ghi được ngoài workspace.\n"
        ),
    ),
    CapabilityEntry(
        name="ls",
        kind="tool",
        summary="Liệt kê file/thư mục",
        when_to_use="trước khi đọc/ghi để biết cấu trúc",
        inputs=("path?",),
        outputs=("list tên file",),
        cost_hint="low",
        load_ref="tool:ls",
        doc="# ls\n\nLiệt kê file trong thư mục (mặc định workspace root).\n",
    ),
    CapabilityEntry(
        name="glob",
        kind="tool",
        summary="Tìm file theo pattern",
        when_to_use="tìm *.xlsx, *.csv… trong uploads/outputs",
        inputs=("pattern",),
        outputs=("paths khớp",),
        cost_hint="low",
        load_ref="tool:glob",
        doc="# glob\n\nTìm file theo glob pattern trong workspace.\n",
    ),
    CapabilityEntry(
        name="grep",
        kind="tool",
        summary="Tìm nội dung trong file",
        when_to_use="dò nhanh text/regex trong nhiều file",
        inputs=("pattern", "path?"),
        outputs=("matching lines",),
        cost_hint="low",
        load_ref="tool:grep",
        doc="# grep\n\nRegex search trong file (giới hạn workspace).\n",
    ),
    CapabilityEntry(
        name="read_file",
        kind="tool",
        summary="Đọc file text/ảnh",
        when_to_use="đọc nội dung file cụ thể",
        inputs=("path", "offset?", "limit?"),
        outputs=("nội dung file",),
        cost_hint="low",
        load_ref="tool:read_file",
        doc="# read_file\n\nĐọc file trong workspace.\n",
    ),
    CapabilityEntry(
        name="write_file",
        kind="tool",
        summary="Ghi/tạo file",
        when_to_use="tạo state.json, contract, deliverable",
        inputs=("path", "content"),
        outputs=("written",),
        cost_hint="low",
        load_ref="tool:write_file",
        doc=(
            "# write_file\n\nGhi file trong workspace (outbox/outputs/"
            "state.json…). Không ghi được ngoài workspace.\n"
        ),
    ),
    CapabilityEntry(
        name="str_replace",
        kind="tool",
        summary="Sửa file theo find/replace",
        when_to_use="vá nhỏ file text/code",
        inputs=("path", "old", "new"),
        outputs=("written",),
        cost_hint="low",
        load_ref="tool:str_replace",
        doc="# str_replace\n\nThay thế chuỗi trong file.\n",
    ),
    CapabilityEntry(
        name="present_files",
        kind="tool",
        summary="Khai báo deliverable cho người dùng",
        when_to_use=(
            "KHÔNG dùng — deliverable khai qua "
            "ewcp/outbox declare_done"
        ),
        inputs=("files",),
        outputs=(),
        cost_hint="low",
        load_ref="tool:present_files",
        doc=(
            "# present_files\n\nTrong lane general, kernel đọc "
            "declare_done envelope — không gọi tool này.\n"
        ),
    ),
)
