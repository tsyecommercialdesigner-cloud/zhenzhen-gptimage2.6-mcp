using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Windows.Forms;

class Launcher {
    const string Title = "ZhenZhen ImageGen MCP";
    static string SelectAction(string dir) {
        var form = new Form { Text=Title, Width=520, Height=285, StartPosition=FormStartPosition.CenterScreen };
        var box = new FlowLayoutPanel { Dock=DockStyle.Fill, Padding=new Padding(12) };
        form.Controls.Add(box);
        box.Controls.Add(new Label {Width=460, Height=90, Text=dir+"\n操作前请关闭所有使用该目录的 Host。升级将迁移 shared 数据库。回退仅适用于未新增业务记录的升级。卸载保留数据和恢复材料。"});
        string action=null;
        bool managed=File.Exists(Path.Combine(dir,".imagegen-maintenance","state.json"));
        string[] options=managed ? new[]{"verify|检查","repair|修复或继续","uninstall|卸载新版","rollback|回退升级"} :
            new[]{File.Exists(Path.Combine(dir,"pyproject.toml")) ? "upgrade|升级" : "install|安装"};
        foreach(string item in options) {
            string[] opt=item.Split('|');
            var button=new Button {Width=108,Height=43,Text=opt[1]};
            button.Click+=delegate { action=opt[0];form.Close(); };
            box.Controls.Add(button);
        }
        form.ShowDialog();
        return action;
    }
    internal static bool Verified(int exitCode, string line, string nonce, string action) {
        return exitCode == 0 && line == "OK " + nonce + " " + action;
    }
    internal static bool NeedsGuide(bool gui, bool ok, string action) {
        return gui && ok && (action == "install" || action == "upgrade");
    }
    [STAThread]
    static int Main(string[] args) {
        bool gui=args.Length==0;
        string tmp=Path.Combine(Path.GetTempPath(),"zz-"+Guid.NewGuid().ToString("N"));
        try {
            string exe=Assembly.GetExecutingAssembly().Location;
            string dir,action;
            if(gui) {
                Application.EnableVisualStyles();
                var folder=new FolderBrowserDialog {Description="选择空目录或原安装根目录（如 D:\\MCP\\zhenzhen-imagegen-mcp）",SelectedPath=Directory.GetParent(exe).Name==".imagegen-maintenance" ? Directory.GetParent(exe).Parent.FullName : Directory.GetParent(exe).FullName};
                if(folder.ShowDialog()!=DialogResult.OK) return 2;
                dir=folder.SelectedPath;
                action=SelectAction(dir);
                if(action==null || MessageBox.Show("确认执行 "+action+"？\n"+dir,Title, MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes) return 2;
            } else {
                if(args.Length!=3 || args[0]!="--confirm") return 2;
                action=args[1];dir=Path.GetFullPath(args[2]);
            }
            if(!System.Text.RegularExpressions.Regex.IsMatch(action,@"^(install|upgrade|verify|repair|rollback|uninstall)$") || dir.Length<=3 || dir.Contains("\"") || dir.StartsWith(@"\\")) return 2;
            dir=dir.TrimEnd('\\');
            Directory.CreateDirectory(tmp);
            string zip=Path.Combine(tmp,"runtime.zip");
            using(var src=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
            using(var dst=new FileStream(zip,FileMode.CreateNew)) src.CopyTo(dst);
            using(var hash=SHA256.Create())
            using(var data=File.OpenRead(zip))
                if(BitConverter.ToString(hash.ComputeHash(data)).Replace("-","").ToLowerInvariant()!="@SHA256@") return 3;
            string runtime=Path.Combine(tmp,"runtime");
            ZipFile.ExtractToDirectory(zip,runtime);
            string nonce=Guid.NewGuid().ToString("N");
            var start=new ProcessStartInfo(Path.Combine(runtime,"python.exe"),
                "-I -B maintain.py "+action+" \""+dir+"\" \""+exe+"\" "+nonce) {
                UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=runtime,
                RedirectStandardOutput=true
            };
            using(var p=Process.Start(start)) {
                string line=p.StandardOutput.ReadToEnd().Trim();
                p.WaitForExit();
                bool ok=Verified(p.ExitCode, line, nonce, action);
                if (NeedsGuide(gui, ok, action)) {
                    // The verified installation must survive an editor or browser failure.
                    try { EnvGuide.Show(dir, action); }
                    catch (Exception) {
                        MessageBox.Show("本地操作完成。无法打开配置或手册。请核对目录和权限，稍后按发行页手册配置，无需重装。", Title);
                    }
                } else if(gui) MessageBox.Show(ok ? "本地操作完成。请按手册核对 Host 配置和连接。\n"+dir :
                    "操作未完成。请保持服务停止，保留原目录和恢复材料，联系维护者。\n"+dir,Title);
                return ok?0:4;
            }
        } catch(Exception) {
            if(gui) MessageBox.Show("无法准备或验证维护材料，请停止操作并联系维护者。",Title);
            return 5;
        } finally {
            try { if(Directory.Exists(tmp)) Directory.Delete(tmp,true); } catch(IOException) {} catch(UnauthorizedAccessException) {}
        }
    }
}
