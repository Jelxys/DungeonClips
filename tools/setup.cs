// "DungeonClips Setup.exe": all of DungeonClips in one file. Made by tools/make_setup.py, which packs program.zip inside it.
// It puts DungeonClips in the person's own folder (C:\Users\you\DungeonClips) with a shortcut on the desktop. It doesn't need an administrator.
// Running a newer one puts the new program over the old one. Your clips, settings, emotes and sounds stay, and the old parts folder is kept in saves.
// For tests: /test "folder" only unpacks it there, and /look "picture.png" only draws the window in a picture.
using System; using System.ComponentModel; using System.Diagnostics; using System.Drawing; using System.IO; using System.IO.Compression; using System.Reflection; using System.Runtime.InteropServices; using System.Windows.Forms; using Microsoft.Win32;
[assembly: AssemblyTitle("DungeonClips Setup")]
[assembly: AssemblyProduct("DungeonClips")]
[assembly: AssemblyDescription("Puts DungeonClips on your computer")]
[assembly: AssemblyVersion("1.0.0.0")]

static class Setup {
    const string Name = "DungeonClips";
    static readonly string Paper = "#151a15", Ink = "#f2e8d2", Gold = "#d6ad66", Dark = "#1c1507";   // the colors of a version for one streamer, see make_edition.py. Its picture is banner.jpg
    static readonly string[] Ours = { "parts", "engine", "models", "tools" };   // everything else in the folder is the person's own
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

    static void Unpack(string to, Action<int> tell) {
        to = Path.GetFullPath(to).TrimEnd('\\'); var temp = to + "\\~new"; var old = to + "\\~old";
        if (Directory.Exists(to) && Directory.GetFileSystemEntries(to).Length > 0 && !File.Exists(to + "\\DungeonClips.pyw") && !Directory.Exists(to + "\\saves") && !Directory.Exists(temp)) throw new Exception("There's already something else in " + to + ".");
        foreach (var d in new[] { temp, old }) if (Directory.Exists(d)) Directory.Delete(d, true);
        using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("program.zip")) using (var z = new ZipArchive(s)) {
            int i = 0; foreach (var e in z.Entries) {
                var f = Path.GetFullPath(Path.Combine(temp, e.FullName.Replace('/', '\\')));
                if (e.FullName.EndsWith("/") || !f.StartsWith(temp + "\\", StringComparison.OrdinalIgnoreCase)) continue;
                Directory.CreateDirectory(Path.GetDirectoryName(f)); using (var a = e.Open()) using (var b = File.Create(f)) a.CopyTo(b);
                tell(++i * 100 / z.Entries.Count);
            }
        }
        // everything is unpacked, so only now it takes the place of the old one. If a folder is in use, the old ones go back
        Directory.CreateDirectory(old); int done = 0;
        try { foreach (var d in Ours) { if (Directory.Exists(to + "\\" + d)) Directory.Move(to + "\\" + d, old + "\\" + d); done++; } }
        catch (Exception) {
            for (int i = 0; i < done; i++) if (Directory.Exists(old + "\\" + Ours[i])) Directory.Move(old + "\\" + Ours[i], to + "\\" + Ours[i]);
            Directory.Delete(temp, true); throw new Exception("DungeonClips is still open. Close it, and try again.");
        }
        foreach (var d in Ours) Directory.Move(temp + "\\" + d, to + "\\" + d);
        foreach (var f in Directory.GetFiles(temp)) File.Copy(f, to + "\\" + Path.GetFileName(f), true);
        Directory.Delete(temp, true);
        if (Directory.Exists(old + "\\parts")) {   // somebody may have changed these, so they're kept
            if (Directory.Exists(old + "\\parts\\sign") && !Directory.Exists(to + "\\parts\\sign")) Copy(old + "\\parts\\sign", to + "\\parts\\sign");
            Directory.CreateDirectory(to + "\\saves"); Directory.Move(old + "\\parts", to + "\\saves\\parts before " + DateTime.Now.ToString("yyyy-MM-dd HH.mm.ss"));
        }
        try { Directory.Delete(old, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
    }
    static void Copy(string a, string b) { Directory.CreateDirectory(b); foreach (var f in Directory.GetFiles(a)) File.Copy(f, Path.Combine(b, Path.GetFileName(f))); }

    static string Link { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), Name + ".lnk"); } }
    static void Shortcut(string dir) {
        var t = Type.GetTypeFromProgID("WScript.Shell"); var shell = Activator.CreateInstance(t);
        var k = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { Link }); var kt = k.GetType();
        Action<string, string> set = (n, v) => kt.InvokeMember(n, BindingFlags.SetProperty, null, k, new object[] { v });
        set("TargetPath", dir + "\\engine\\pythonw.exe"); set("Arguments", "\"" + dir + "\\DungeonClips.pyw\""); set("WorkingDirectory", dir); set("IconLocation", dir + "\\DungeonClips.ico"); set("Description", "Clips from your VODs");
        kt.InvokeMember("Save", BindingFlags.InvokeMethod, null, k, null);
    }
    // so that it can be taken off again in Windows' Settings. That leaves clips, settings, emotes and sounds where they are
    static void Listed(string dir) {
        const string at = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + Name; var rd = "";
        foreach (var d in Ours) rd += "rd /s /q \"" + dir + "\\" + d + "\" & ";
        using (var k = Registry.CurrentUser.CreateSubKey(at)) {
            k.SetValue("DisplayName", Name); k.SetValue("DisplayIcon", dir + "\\DungeonClips.ico"); k.SetValue("InstallLocation", dir);
            k.SetValue("UninstallString", "cmd.exe /d /c \"" + rd + "del /q \"" + dir + "\\DungeonClips.pyw\" \"" + Link + "\" & reg delete \"HKCU\\" + at + "\" /f\""); k.SetValue("NoModify", 1); k.SetValue("NoRepair", 1); k.SetValue("EstimatedSize", 750000);
        }
    }

    [STAThread] static int Main(string[] args) {
        SetProcessDPIAware(); Application.EnableVisualStyles();
        if (args.Length == 2 && args[0] == "/test") { try { Unpack(args[1], p => { }); return 0; } catch (Exception e) { File.WriteAllText(args[1].TrimEnd('\\') + "-error.txt", e.ToString()); return 1; } }
        bool busy = false, ready = false; int code = 1; var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), Name);
        var f = new Form { Text = "DungeonClips Setup", AutoScaleDimensions = new SizeF(96, 96), AutoScaleMode = AutoScaleMode.Dpi, ClientSize = new Size(480, 190), FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false, MinimizeBox = false, StartPosition = FormStartPosition.CenterScreen, Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath), Font = new Font("Segoe UI", 10) };
        var say = new Label { Text = "This puts DungeonClips in " + dir + ", with a shortcut on your desktop.\n\nThe first VOD downloads about 2 GB more, for the captions.", Left = 20, Top = 16, Width = 440, Height = 84 }; var bar = new ProgressBar { Left = 20, Top = 104, Width = 440, Height = 22 }; var go = new Button { Text = "Install", Left = 340, Top = 140, Width = 120, Height = 34 };
        f.Controls.Add(say); f.Controls.Add(bar); f.Controls.Add(go); f.AcceptButton = go;
        var top = Assembly.GetExecutingAssembly().GetManifestResourceStream("banner.jpg");
        if (top != null) {
            f.ClientSize = new Size(480, 340); foreach (Control c in new Control[] { say, bar, go }) c.Top += 150;
            f.Controls.Add(new PictureBox { Image = Image.FromStream(top), SizeMode = PictureBoxSizeMode.StretchImage, Left = 0, Top = 0, Width = 480, Height = 150 });
            f.BackColor = ColorTranslator.FromHtml(Paper); f.ForeColor = ColorTranslator.FromHtml(Ink); go.BackColor = ColorTranslator.FromHtml(Gold); go.ForeColor = ColorTranslator.FromHtml(Dark); go.FlatStyle = FlatStyle.Flat; go.FlatAppearance.BorderSize = 0; go.Font = new Font("Segoe UI Semibold", 10);
        }
        if (args.Length == 2 && args[0] == "/look") { f.StartPosition = FormStartPosition.Manual; f.Location = new Point(-4000, -4000); f.ShowInTaskbar = false; f.Show(); Application.DoEvents(); using (var b = new Bitmap(f.Width, f.Height)) { f.DrawToBitmap(b, new Rectangle(0, 0, f.Width, f.Height)); b.Save(args[1]); } return 0; }
        var w = new BackgroundWorker { WorkerReportsProgress = true }; w.DoWork += (o, e) => { Unpack(dir, w.ReportProgress); }; w.ProgressChanged += (o, e) => bar.Value = Math.Min(100, e.ProgressPercentage);
        w.RunWorkerCompleted += (o, e) => {
            busy = false; go.Enabled = true;
            if (e.Error != null) { say.Text = "That didn't work. " + e.Error.Message; go.Text = "Try again"; return; }
            try { Shortcut(dir); Listed(dir); } catch (Exception) { }   // it still works from the folder
            code = 0; ready = true; go.Text = "Open it"; say.Text = "Done! DungeonClips is on your desktop.";
            if (!File.Exists(Path.Combine(Environment.SystemDirectory, "msvcp140.dll")) && MessageBox.Show("DungeonClips also needs a free file from Microsoft, the Visual C++ Redistributable. Do you want to open Microsoft's download?", f.Text, MessageBoxButtons.YesNo, MessageBoxIcon.Information) == DialogResult.Yes) Process.Start("https://aka.ms/vs/17/release/vc_redist.x64.exe");
        };
        go.Click += (o, e) => {
            if (busy) return;
            if (ready) { Process.Start(new ProcessStartInfo(dir + "\\engine\\pythonw.exe", "\"" + dir + "\\DungeonClips.pyw\"") { WorkingDirectory = dir, UseShellExecute = false }); f.Close(); return; }
            busy = true; go.Enabled = false; say.Text = "Unpacking. This takes a minute."; w.RunWorkerAsync();
        };
        f.FormClosing += (o, e) => { if (busy) e.Cancel = true; };
        f.ShowDialog(); return code;
    }
}
