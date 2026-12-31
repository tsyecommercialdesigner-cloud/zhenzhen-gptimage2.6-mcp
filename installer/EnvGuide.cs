using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;
using Microsoft.Win32.SafeHandles;

internal static class EnvGuide {
    const string Key = "ZHENZHEN_IMAGE_API_KEY";
    const string Template = "# api.seedance.nz\r\n# 使用文件配置时，去掉下一行开头的 # 和空格，在等号后填写密钥。\r\n# " + Key + "=\r\n";

    [StructLayout(LayoutKind.Sequential)]
    struct FileInfoNative {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Written;
        public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
    }

    [DllImport("kernel32.dll")]
    static extern bool GetFileInformationByHandle(SafeFileHandle handle, out FileInfoNative info);

    internal static string Prepare(string dir) {
        for (var current = new DirectoryInfo(dir); current != null; current = current.Parent) {
            if ((current.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException();
        }
        string file = Path.Combine(dir, ".env");
        if (!File.Exists(file) && !Directory.Exists(file)) {
            using (var stream = new FileStream(file, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                byte[] data = Encoding.UTF8.GetBytes(Template);
                stream.Write(data, 0, data.Length);
            }
        }
        if ((File.GetAttributes(file) & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
            throw new IOException();
        // Match maintain.py's hard-link guard without reading any configuration bytes.
        using (var stream = File.Open(file, FileMode.Open, FileAccess.Read, FileShare.Read)) {
            FileInfoNative info;
            if (!GetFileInformationByHandle(stream.SafeFileHandle, out info) || info.Links != 1)
                throw new IOException();
        }
        return file;
    }

    internal static bool HasUserKey() {
        try {
            return !String.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable(Key, EnvironmentVariableTarget.User));
        } catch (System.Security.SecurityException) { return false; }
    }

    internal static Form Dialog(string dir, bool hasKey, bool failed) {
        var form = new Form {
            Text = "ZhenZhen ImageGen MCP · 配置",
            StartPosition = FormStartPosition.CenterScreen,
            FormBorderStyle = FormBorderStyle.FixedDialog,
            MaximizeBox = false, MinimizeBox = false,
            AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            AutoScaleMode = AutoScaleMode.Font
        };
        var panel = new FlowLayoutPanel {
            AutoSize = true, Padding = new Padding(14),
            FlowDirection = FlowDirection.TopDown, WrapContents = false
        };
        form.Controls.Add(panel);
        string hint = hasKey
            ? "检测到用户级 " + Key + "，可跳过编辑。尚未验证密钥有效性。"
            : "默认服务使用 " + Key + "。已有配置可跳过。";
        string message = failed
            ? "无法准备 .env。请核对目录、文件类型和权限，无需重新安装。"
            : "使用文件配置时，在记事本中去掉密钥行开头的 # 和空格，填入密钥并保存。";
        panel.Controls.Add(new Label {
            AutoSize = true, MaximumSize = new System.Drawing.Size(500, 0), UseMnemonic = false,
            Text = "本地操作完成。\n" + dir + "\n\n" + message + "\n" + hint +
                "\n请按手册配置客户端。更改密钥后重启共享后台和客户端。"
        });
        var row = new FlowLayoutPanel { AutoSize = true, WrapContents = false };
        panel.Controls.Add(row);
        var later = new Button { Text = "稍后配置", AutoSize = true, DialogResult = DialogResult.Cancel };
        row.Controls.Add(new Button { Text = "打开 .env", AutoSize = true, DialogResult = DialogResult.OK });
        row.Controls.Add(new Button { Text = "查看使用手册", AutoSize = true, DialogResult = DialogResult.Yes });
        row.Controls.Add(later);
        form.CancelButton = later;
        form.AcceptButton = later;
        return form;
    }

    internal static ProcessStartInfo Target(string dir, DialogResult choice) {
        if (choice == DialogResult.OK)
            return new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "notepad.exe"),
                "\"" + Prepare(dir) + "\"") { UseShellExecute = false, WorkingDirectory = Environment.SystemDirectory };
        if (choice == DialogResult.Yes)
            return new ProcessStartInfo("https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/blob/v@VERSION@/MANUAL.md") {
                UseShellExecute = true
            };
        return null;
    }

    internal static bool TryOpen(string dir, DialogResult choice, Action<ProcessStartInfo> open) {
        try {
            var target = Target(dir, choice);
            if (target != null) open(target);
            return true;
        } catch (Exception) { return false; }
    }

    internal static void Show(string dir, string action) {
        bool failed = false;
        if (action == "install") {
            try { Prepare(dir); } catch (Exception) { failed = true; }
        }
        using (var dialog = Dialog(dir, HasUserKey(), failed)) {
            if (!TryOpen(dir, dialog.ShowDialog(), delegate(ProcessStartInfo target) {
                using (Process process = Process.Start(target)) { }
            })) {
                MessageBox.Show("本地操作完成。无法打开配置或手册。请核对文件权限、记事本和默认浏览器，稍后按发行页手册配置。", dialog.Text);
            }
        }
    }
}
