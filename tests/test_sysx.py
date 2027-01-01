#!/usr/bin/env python3
"""
sysx 自动化测试套件

使用标准库 unittest 实现，不引入任何第三方测试依赖。
运行方式：

    python3 -m unittest discover -s tests -v
    python3 tests/test_sysx.py
"""

import argparse
import datetime
import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

# 让测试可以直接 import sysx.py
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import sysx  # noqa: E402


SUBCOMMANDS = [
    "info", "mem", "disk", "proc", "net", "env", "ports", "uptime", "doctor",
]


def run_cli(args, expect_ok=True):
    """在子进程中运行 CLI，返回 (returncode, stdout, stderr)。"""
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "sysx.py")] + args,
        capture_output=True, text=True, timeout=60,
    )
    if expect_ok:
        assert proc.returncode == 0, (
            f"命令 {args} 失败，退出码 {proc.returncode}\n"
            f"stdout: {proc.stdout}\nstderr: {proc.stderr}"
        )
    return proc.returncode, proc.stdout, proc.stderr


def call_main(args):
    """在进程内调用 main()，捕获 stdout。"""
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = sysx.main(args)
    return rc, buf.getvalue()


# ------------------------------------------------------------ 工具函数测试

class TestHelpers(unittest.TestCase):
    """human_bytes / human_duration / render_table 等纯函数。"""

    def test_human_bytes_units(self):
        cases = [
            (0, "0 B"),
            (512, "512 B"),
            (1024, "1.0 KB"),
            (1536, "1.5 KB"),
            (1024 ** 2, "1.0 MB"),
            (1024 ** 3, "1.0 GB"),
            (1024 ** 4, "1.0 TB"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(sysx.human_bytes(raw), expected)

    def test_human_bytes_negative_does_not_crash(self):
        # 不保证语义正确，但必须不抛异常
        self.assertIsInstance(sysx.human_bytes(-1), str)

    def test_human_duration(self):
        cases = [
            (0, "0s"),
            (59, "59s"),
            (60, "1m 0s"),
            (3600, "1h 0m 0s"),
            (3661, "1h 1m 1s"),
            (86400, "1d 0h 0m 0s"),
            (90061, "1d 1h 1m 1s"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(sysx.human_duration(raw), expected)

    def test_read_text_missing_file_returns_none(self):
        self.assertIsNone(sysx.read_text("/no/such/file/at/all"))

    def test_render_table_empty_rows(self):
        self.assertEqual(sysx.render_table(["a", "b"], []), "")

    def test_render_table_basic(self):
        out = sysx.render_table(["名称", "值"], [["a", "1"], ["bb", "22"]])
        lines = out.splitlines()
        self.assertEqual(len(lines), 4)  # 表头 + 分隔 + 2 行
        self.assertIn("名称", lines[0])
        # 第二行是分隔线，由连续的 '-' 组成
        self.assertTrue(set(lines[1]) <= {"-", " "},
                        f"分隔行含非分隔字符: {lines[1]!r}")
        self.assertIn("-", lines[1])
        self.assertIn("bb", lines[3])

    def test_render_table_ragged_rows(self):
        # 行长度不足时不应崩溃
        out = sysx.render_table(["a", "b", "c"], [["1"], ["1", "2", "3"]])
        self.assertIn("1", out)

    def test_render_bar_length(self):
        # 关闭颜色后，进度条字符数应等于宽度
        sysx.C.disable()
        bar = sysx.render_bar(50, width=20)
        self.assertEqual(len(bar), 20)
        self.assertEqual(bar.count("█"), 10)

    def test_render_bar_extremes(self):
        sysx.C.disable()
        self.assertEqual(sysx.render_bar(0, 10).count("█"), 0)
        self.assertEqual(sysx.render_bar(100, 10).count("█"), 10)

    def test_render_bar_out_of_range_clamped(self):
        # percent 超出 [0,100] 时必须被 clamp，进度条长度恒等于 width
        sysx.C.disable()
        for bad in (-10, 150, 999):
            with self.subTest(percent=bad):
                bar = sysx.render_bar(bad, width=20)
                self.assertEqual(len(bar), 20)
        # >100 时填满，<0 时为空
        self.assertEqual(sysx.render_bar(150, 10).count("█"), 10)
        self.assertEqual(sysx.render_bar(-5, 10).count("█"), 0)

    def test_human_duration_negative_clamped(self):
        # 负值（时钟回拨等异常）不应产生 "-1d -1h..." 这类输出
        for raw in (-1, -3600, -999999):
            with self.subTest(raw=raw):
                out = sysx.human_duration(raw)
                self.assertEqual(out, "0s")
                self.assertNotIn("-", out)

    def test_disp_width(self):
        self.assertEqual(sysx._disp_width("abc"), 3)
        self.assertEqual(sysx._disp_width("名称"), 4)   # CJK 双宽
        self.assertEqual(sysx._disp_width("中a"), 3)

    def test_render_table_cjk_header_width(self):
        # 表头中文应按双宽计算，分隔行该列为 4 个 '-'
        sysx.C.disable()
        out = sysx.render_table(["项目"], [["os"]])
        self.assertEqual(out.splitlines()[1], "----")

    def test_human_bytes_negative_is_zero(self):
        self.assertEqual(sysx.human_bytes(-1), "0 B")
        self.assertEqual(sysx.human_bytes(-(1024 ** 3)), "0 B")

    def test_render_bar_none(self):
        sysx.C.disable()
        bar = sysx.render_bar(None, width=10)
        self.assertEqual(len(bar), 10)
        self.assertEqual(bar.count("█"), 0)


class TestColorControl(unittest.TestCase):
    """颜色控制与 NO_COLOR 约定。"""

    def tearDown(self):
        # 恢复颜色状态，避免污染其他测试
        sysx.C._enabled = False

    def test_disable_clears_codes(self):
        sysx.C.disable()
        self.assertEqual(sysx.C.RED, "")
        self.assertEqual(sysx.C.RESET, "")

    def test_paint_with_colors_disabled(self):
        sysx.C.disable()
        self.assertEqual(sysx._paint("text", "\033[31m"), "text")


# ------------------------------------------------------------ 子命令测试

class TestSubcommands(unittest.TestCase):
    """每个子命令都应能正常退出且产出输出。"""

    def test_all_subcommands_exit_zero(self):
        for cmd in SUBCOMMANDS:
            with self.subTest(cmd=cmd):
                rc, out, err = run_cli([cmd])
                self.assertEqual(rc, 0)
                self.assertTrue(out.strip(), f"{cmd} 无输出")
                self.assertEqual(err.strip(), "", f"{cmd} 输出到了 stderr: {err}")

    def test_narrow_encoding_console_no_crash(self):
        """模拟 GBK / ASCII 严格编码终端，所有子命令与帮助信息都不得因 Unicode 编码崩溃。"""
        cmds = ["--help", "--version"] + SUBCOMMANDS
        for enc in ("gbk", "ascii"):
            env = dict(os.environ, PYTHONIOENCODING=f"{enc}:strict", PYTHONUTF8="0")
            for cmd in cmds:
                with self.subTest(encoding=enc, cmd=cmd):
                    proc = subprocess.run(
                        [sys.executable, os.path.join(ROOT, "sysx.py"), cmd],
                        capture_output=True, timeout=60, env=env,
                    )
                    err = proc.stderr.decode(enc, errors="replace")
                    self.assertEqual(proc.returncode, 0, f"{enc} 下 {cmd} 退出码 {proc.returncode}: {err}")
                    self.assertNotIn("UnicodeEncodeError", err)

    def test_all_subcommands_json_valid(self):
        for cmd in SUBCOMMANDS:
            with self.subTest(cmd=cmd):
                rc, out, err = run_cli([cmd, "-j"])
                self.assertEqual(rc, 0)
                try:
                    parsed = json.loads(out)
                except json.JSONDecodeError as exc:
                    self.fail(f"{cmd} -j 输出非法 JSON: {exc}\n原始输出: {out[:300]}")
                self.assertIsNotNone(parsed)

    def test_proc_limit_option(self):
        rc, out, _ = run_cli(["proc", "-n", "3"])
        self.assertEqual(rc, 0)
        # 表头 2 行 + 分隔 + 最多 3 条数据
        data_lines = [ln for ln in out.splitlines()
                      if ln.strip() and not ln.startswith("PID") and "---" not in ln]
        self.assertLessEqual(len(data_lines), 3)

    def test_proc_sort_by_mem(self):
        rc, out, _ = run_cli(["proc", "-s", "mem", "-n", "5"])
        self.assertEqual(rc, 0)
        self.assertTrue(out.strip())

    def test_proc_json_has_required_keys(self):
        _, out, _ = run_cli(["proc", "-j", "-n", "5"])
        data = json.loads(out)
        self.assertIsInstance(data, list)
        for item in data:
            for key in ("pid", "name", "state", "cpu_percent", "rss", "mem_percent"):
                self.assertIn(key, item)
            self.assertIsInstance(item["pid"], int)
            # CPU 占用率必须在合理区间内
            self.assertGreaterEqual(item["cpu_percent"], 0)
            self.assertLessEqual(item["cpu_percent"], os.cpu_count() * 100)


# ------------------------------------------------------------ 数据结构测试

class TestCollectors(unittest.TestCase):
    """collector 返回的数据结构应稳定。"""

    def test_collect_info_keys(self):
        data = sysx.collect_info(None)
        for key in ("hostname", "os", "kernel", "arch", "cpu", "python",
                    "uptime", "load_average"):
            self.assertIn(key, data)
        self.assertIn("cores", data["cpu"])
        self.assertIn("version", data["python"])

    def test_collect_mem_structure(self):
        data = sysx.collect_mem(None)
        # 任何平台都必须返回 dict，不能是 None（保证 JSON 输出始终是对象）
        self.assertIsInstance(data, dict, "collect_mem 应始终返回 dict")
        self.assertIn("supported", data)

        if not data["supported"]:
            self.skipTest("当前平台不支持 /proc/meminfo")

        for key in ("total", "used", "free", "available", "percent", "swap"):
            self.assertIn(key, data)
        self.assertGreater(data["total"], 0)
        self.assertGreaterEqual(data["percent"], 0)
        self.assertLessEqual(data["percent"], 100)
        self.assertIn("total", data["swap"])

    def test_collect_disk_no_duplicate_devices(self):
        data = sysx.collect_disk(None)
        devices = [d["device"] for d in data]
        self.assertEqual(len(devices), len(set(devices)),
                         "磁盘列表存在重复设备（容器 bind mount 未去重）")

    def test_collect_disk_sorted_by_percent_desc(self):
        data = sysx.collect_disk(None)
        percents = [d["percent"] for d in data]
        self.assertEqual(percents, sorted(percents, reverse=True))

    def test_collect_uptime(self):
        data = sysx.collect_uptime(None)
        # 结构必须稳定
        for key in ("seconds", "human", "load"):
            self.assertIn(key, data)
        if data["seconds"] is None:
            self.skipTest("当前平台不支持 /proc/uptime")
        self.assertGreater(data["seconds"], 0)
        self.assertIsInstance(data["human"], str)
        self.assertTrue(data["human"])

    def test_collect_ports_structure(self):
        data = sysx.collect_ports(None)
        for item in data:
            self.assertIn("proto", item)
            self.assertIn("port", item)
            self.assertIn(item["proto"], ("tcp", "tcp6", "udp", "udp6"))
            self.assertGreater(item["port"], 0)
            self.assertLessEqual(item["port"], 65535)

    def test_collect_net_structure(self):
        data = sysx.collect_net(None)
        self.assertIn("hostname", data)
        self.assertIn("interfaces", data)
        self.assertIn("dns", data)

    def test_collect_env_returns_dict(self):
        data = sysx.collect_env(None)
        self.assertIsInstance(data, dict)

    def test_collect_doctor_checks(self):
        data = sysx.collect_doctor(None)
        self.assertIsInstance(data, list)
        self.assertTrue(data, "doctor 应至少产出一项检查")
        for item in data:
            self.assertIn("name", item)
            self.assertIn("ok", item)
            self.assertIn("detail", item)
            self.assertIsInstance(item["ok"], bool)

    def test_collect_proc_returns_list(self):
        data = sysx.collect_proc(limit=5, sort_by="cpu")
        self.assertIsInstance(data, list)
        self.assertLessEqual(len(data), 5)


HAS_PROC = os.path.isdir("/proc") and os.path.isfile("/proc/self/stat")


class TestProcStatParsing(unittest.TestCase):
    """进程 stat 解析的边界情况。"""

    @unittest.skipUnless(HAS_PROC, "当前平台无 /proc 文件系统（如 macOS/Windows）")
    def test_read_proc_stat_self(self):
        info = sysx._read_proc_stat(str(os.getpid()))
        self.assertIsNotNone(info, "应能读到当前进程的 stat")
        self.assertIn("name", info)
        self.assertGreaterEqual(info["cpu_ticks"], 0)
        self.assertGreater(info["rss"], 0)

    def test_read_proc_stat_invalid_pid(self):
        self.assertIsNone(sysx._read_proc_stat("999999999"))

    def test_read_total_cpu_ticks(self):
        ticks = sysx._read_total_cpu_ticks()
        if ticks is None:
            self.skipTest("当前平台不支持 /proc/stat")
        self.assertGreater(ticks, 0)

    def test_comm_with_spaces_parsed(self):
        # 构造一个 comm 含空格与右括号的假 stat 文本，验证解析逻辑
        fake = "1234 (my (weird) proc) R " + " ".join(["0"] * 12) + " 42 " + \
               " ".join(["0"] * 8) + " 99 " + " ".join(["0"] * 30)
        with mock.patch.object(sysx, "read_text", return_value=fake):
            info = sysx._read_proc_stat("1234")
        self.assertIsNotNone(info)
        self.assertEqual(info["name"], "my (weird) proc")
        self.assertEqual(info["state"], "R")


# ------------------------------------------------------------ CLI 行为测试

class TestCliBehavior(unittest.TestCase):
    """帮助、版本、错误处理、退出码。"""

    def test_no_args_shows_help(self):
        rc, out = call_main([])
        self.assertEqual(rc, 0)
        self.assertIn("usage:", out)
        self.assertIn("info", out)

    def test_version_output(self):
        rc, out, _ = run_cli(["--version"])
        self.assertEqual(rc, 0)
        self.assertIn(sysx.__version__, out)

    def test_help_exit_zero(self):
        rc, out, _ = run_cli(["--help"])
        self.assertEqual(rc, 0)
        for cmd in SUBCOMMANDS:
            self.assertIn(cmd, out)

    def test_invalid_subcommand_fails(self):
        rc, out, err = run_cli(["definitely-not-a-command"], expect_ok=False)
        self.assertNotEqual(rc, 0)
        self.assertIn("invalid choice", err)

    def test_invalid_sort_option_fails(self):
        rc, _, err = run_cli(["proc", "-s", "bogus"], expect_ok=False)
        self.assertNotEqual(rc, 0)
        self.assertIn("invalid choice", err)

    def test_subcommand_help_works(self):
        for cmd in SUBCOMMANDS:
            with self.subTest(cmd=cmd):
                rc, out, _ = run_cli([cmd, "--help"])
                self.assertEqual(rc, 0)
                self.assertIn("usage:", out)

    def test_json_flag_documented_in_help(self):
        rc, out, _ = run_cli(["mem", "--help"])
        self.assertEqual(rc, 0)
        self.assertIn("--json", out)


class TestJsonOutputMode(unittest.TestCase):
    """JSON 模式下 stdout 必须是纯净的 JSON（可被 jq 直接消费）。"""

    def test_json_output_is_pure(self):
        for cmd in SUBCOMMANDS:
            with self.subTest(cmd=cmd):
                _, out, _ = run_cli([cmd, "-j"])
                # 非 TTY 环境下不应有 ANSI 转义序列
                self.assertNotIn("\033[", out,
                                 f"{cmd} -j 在非 TTY 下仍输出了颜色转义码")
                json.loads(out)  # 必须能整体解析

    def test_json_pipe_safe_when_tty_flag_set(self):
        # 模拟：即使显式关闭颜色，JSON 依然合法
        buf = io.StringIO()
        sysx.C.disable()
        with redirect_stdout(buf):
            sysx.main(["mem", "-j"])
        json.loads(buf.getvalue())


# ------------------------------------------------------------ 打包元信息测试

class TestPackaging(unittest.TestCase):
    """pyproject.toml 与入口点配置。"""

    def setUp(self):
        path = os.path.join(ROOT, "pyproject.toml")
        if not os.path.exists(path):
            self.skipTest("未找到 pyproject.toml")
        with open(path, "rb") as fh:
            raw = fh.read()
        try:
            import tomllib
            self.meta = tomllib.loads(raw.decode("utf-8"))
        except ImportError:
            self.skipTest("Python < 3.11 无 tomllib")

    def test_project_metadata(self):
        project = self.meta["project"]
        # PyPI 发行名（命令名单独在 scripts 中定义）
        self.assertEqual(project["name"], "sysx-cli")
        self.assertIn("description", project)
        self.assertIn("readme", project)

    def test_no_runtime_dependencies(self):
        # 本项目的核心卖点：零依赖
        self.assertEqual(self.meta["project"].get("dependencies", []), [])

    def test_console_script_entry_point(self):
        scripts = self.meta["project"]["scripts"]
        # 命令名与包名解耦：安装 sysx-cli 后提供 sysx 命令
        self.assertEqual(scripts.get("sysx"), "sysx:main")

    def test_version_matches_module(self):
        self.assertEqual(self.meta["project"]["version"], sysx.__version__)

    def test_pypi_required_metadata(self):
        """PyPI 上传要求的关键字段。"""
        project = self.meta["project"]
        for field in ("name", "version", "description", "readme",
                      "requires-python", "license"):
            self.assertIn(field, project, f"缺少 PyPI 必需字段: {field}")
        self.assertTrue(project.get("authors"), "缺少 authors")
        self.assertTrue(project.get("classifiers"), "缺少 classifiers")

    def test_distribution_name_is_pypi_safe(self):
        """发行名必须符合 PyPI 命名规范，且不能与已占用的名字冲突。"""
        import re
        name = self.meta["project"]["name"]
        # PyPI 允许字母、数字、连字符、下划线、点
        self.assertRegex(name, r"^[A-Za-z0-9._-]+$")
        # 记录已知被占用的名字，防止误用
        taken = {"sysx", "systools", "systool"}
        self.assertNotIn(name.lower(), taken,
                         f"{name} 在 PyPI 上已被占用")

    def test_urls_present(self):
        urls = self.meta["project"].get("urls", {})
        self.assertIn("Homepage", urls)
        self.assertIn("Repository", urls)


class TestPortParsing(unittest.TestCase):
    """/proc/net/{tcp,udp} 端口解析的纯逻辑（用 mock 喂假数据）。"""

    # 注意：IPv4 地址是小端十六进制。0100007F -> 127.0.0.1；00000000 -> 0.0.0.0
    TCP = (
        "  sl  local_address rem_address   st ...\n"
        "   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000 1000 0 111 1\n"
        "   1: 00000000:0050 00000000:0000 0A 00000000:00000000 00:00000000 00000000 0 0 222 1\n"
        "   2: 0100007F:9999 0100007F:1F90 01 00000000:00000000 00:00000000 00000000 1000 0 333 1\n"
    )
    UDP = (
        "  sl  local_address rem_address   st ...\n"
        "   0: 00000000:0035 00000000:0000 07 00000000:00000000 00:00000000 00000000 0 0 444 1\n"
        "   1: 0100007F:1234 0100007F:9999 01 00000000:00000000 00:00000000 00000000 1000 0 555 1\n"
    )

    def run_collect(self, tcp, tcp6=None, udp=None, udp6=None):
        mapping = {
            "/proc/net/tcp": tcp,
            "/proc/net/tcp6": tcp6,
            "/proc/net/udp": udp,
            "/proc/net/udp6": udp6,
        }
        with mock.patch.object(sysx, "read_text",
                               side_effect=lambda p: mapping.get(p)):
            return sysx.collect_ports(None)

    def test_tcp_listen_parsed(self):
        data = self.run_collect(tcp=self.TCP)
        ports = {(p["proto"], p["port"]) for p in data}
        self.assertIn(("tcp", 8080), ports)    # 0x1F90
        self.assertIn(("tcp", 80), ports)      # 0x0050
        # 状态非 LISTEN(0A) 的 9999(0x9999=39321) 不应出现
        self.assertNotIn(("tcp", 39321), ports)

    def test_ipv4_address_decoded(self):
        data = self.run_collect(tcp=self.TCP)
        by_port = {p["port"]: p for p in data}
        self.assertEqual(by_port[8080]["address"], "127.0.0.1")
        self.assertEqual(by_port[80]["address"], "0.0.0.0")

    def test_udp_bound_parsed(self):
        data = self.run_collect(tcp="", udp=self.UDP)
        ports = {(p["proto"], p["port"]) for p in data}
        self.assertIn(("udp", 53), ports)      # 0x0035
        # 状态非 07 的 UDP(0x1234=4660) 不应出现
        self.assertNotIn(("udp", 4660), ports)

    def test_missing_files_skipped(self):
        # 只喂 tcp，其余为 None，不应崩溃，且只产出 tcp
        data = self.run_collect(tcp=self.TCP)
        self.assertTrue(data)
        self.assertTrue(all(p["proto"] == "tcp" for p in data))

    def test_dedup_same_proto_port(self):
        dup = self.TCP + (
            "   3: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000 1000 0 666 1\n"
        )
        data = self.run_collect(tcp=dup)
        tcp_8080 = [p for p in data if p["proto"] == "tcp" and p["port"] == 8080]
        self.assertEqual(len(tcp_8080), 1)

    def test_invalid_port_hex_skipped(self):
        broken = (
            "  sl  local_address rem_address   st ...\n"
            "   0: 0100007F:ZZZZ 00000000:0000 0A 00000000:00000000 00:00000000 00000000 0 0 1 1\n"
            "   1: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000 0 0 2 1\n"
        )
        data = self.run_collect(tcp=broken)
        self.assertEqual([p["port"] for p in data if p["proto"] == "tcp"], [8080])

    def test_invalid_ip_hex_yields_question_mark(self):
        broken = (
            "  sl  local_address rem_address   st ...\n"
            "   0: ZZZZZZZZ:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000 0 0 1 1\n"
        )
        data = self.run_collect(tcp=broken)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["port"], 8080)
        self.assertEqual(data[0]["address"], "?")

    def test_decode_ipv6(self):
        self.assertEqual(sysx._decode_ipv6("0" * 32), "::")
        # 内核小端表示的 loopback ::1
        self.assertEqual(sysx._decode_ipv6("00000000000000000000000001000000"), "::1")
        # 长度不足或非法均返回 "?"
        self.assertEqual(sysx._decode_ipv6("00" * 15), "?")
        self.assertEqual(sysx._decode_ipv6("xyz"), "?")

    def test_unescape_mount(self):
        self.assertEqual(sysx._unescape_mount("/mnt/my\\040disk"), "/mnt/my disk")
        self.assertEqual(sysx._unescape_mount("/a\\134b"), "/a\\b")  # \134 = 反斜杠
        self.assertEqual(sysx._unescape_mount("/plain/path"), "/plain/path")


class TestDistroParsing(unittest.TestCase):
    """/etc/os-release 解析：引号剥离与续行合并。"""

    def _read(self, content):
        with mock.patch.object(sysx, "read_text", return_value=content):
            return sysx._read_distro()

    def test_quotes_stripped_once(self):
        content = 'NAME="Ubuntu"\nPRETTY_NAME="Ubuntu 24.04.3 LTS"\n'
        self.assertEqual(self._read(content), "Ubuntu 24.04.3 LTS")

    def test_unmatched_quote_preserved(self):
        # 仅一端有引号时不应剥离（旧 .strip('"') 会误剥首引号）
        content = 'PRETTY_NAME="Ubuntu\n'
        self.assertEqual(self._read(content), '"Ubuntu')

    def test_inner_quote_not_stripped(self):
        # 首尾不成对（尾非引号）时，旧 .strip('"') 会误伤首引号
        content = 'PRETTY_NAME="a"b\n'
        self.assertEqual(self._read(content), '"a"b')

    def test_single_quotes(self):
        content = "PRETTY_NAME='Arch Linux'\n"
        self.assertEqual(self._read(content), "Arch Linux")

    def test_line_continuation(self):
        # 反斜杠续行应被合并
        content = 'NAME="Debian\\\n GNU/Linux"\n'
        self.assertEqual(self._read(content), "Debian GNU/Linux")

    def test_pretty_name_preferred(self):
        content = 'NAME="Ubuntu"\nPRETTY_NAME="Ubuntu 24.04"\n'
        self.assertEqual(self._read(content), "Ubuntu 24.04")

    def test_fallback_to_name(self):
        content = 'NAME="Alpine"\nID=alpine\n'
        self.assertEqual(self._read(content), "Alpine")

    def test_empty_returns_none(self):
        self.assertIsNone(self._read(""))
        self.assertIsNone(self._read(None))

    def test_newline_unescape(self):
        # 值内的 \n 应还原为真实换行
        content = 'PRETTY_NAME="Line1\\nLine2"\n'
        self.assertEqual(self._read(content), "Line1\nLine2")


class TestRobustness(unittest.TestCase):
    """平台判断、启动时间、debug 模式等健壮性逻辑。"""

    def test_is_root_returns_bool_or_none(self):
        r = sysx._is_root()
        # Linux 返回 bool；无 geteuid 的平台返回 None
        self.assertTrue(r is None or isinstance(r, bool))

    def test_read_boot_time_parses_btime(self):
        fake = "cpu  1 2 3\nbtime 1700000000\nprocesses 10\n"
        with mock.patch.object(sysx, "read_text", return_value=fake):
            bt = sysx._read_boot_time()
        self.assertEqual(bt, datetime.datetime.fromtimestamp(1700000000))

    def test_read_boot_time_missing(self):
        with mock.patch.object(sysx, "read_text", return_value=None):
            self.assertIsNone(sysx._read_boot_time())

    def test_debug_reraises_exception(self):
        def boom(args):
            raise ValueError("boom")
        args = argparse.Namespace(command="info", json=False, debug=True,
                                  collector=boom, renderer=lambda d: None)
        with mock.patch.object(sysx, "build_parser") as bp:
            bp.return_value.parse_args.return_value = args
            with self.assertRaises(ValueError):
                sysx.main([])

    def test_no_debug_returns_one_on_error(self):
        def boom(args):
            raise ValueError("boom")
        args = argparse.Namespace(command="info", json=False, debug=False,
                                  collector=boom, renderer=lambda d: None)
        with mock.patch.object(sysx, "build_parser") as bp:
            bp.return_value.parse_args.return_value = args
            buf = io.StringIO()
            with redirect_stderr(buf):
                rc = sysx.main([])
        self.assertEqual(rc, 1)
        self.assertIn("ValueError", buf.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
