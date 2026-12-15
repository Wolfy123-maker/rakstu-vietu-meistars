// Rakstu vietu meistars -> VEGAS Pro 14 un jaunākas (arī 2026).
// Palaiž: Tools > Scripting > Rakstu vietu meistars. Viss ir viens Undo solis.
using System;
using System.IO;
using System.Text;
using System.Drawing;
using System.Globalization;
using System.Collections.Generic;
using System.Windows.Forms;
using ScriptPortal.Vegas;

public class EntryPoint
{
    class Item { public string Kind, Title, Text; public double A, Z; }
    class Map { public double Start, Len, Offset, Rate; }
    Vegas V;

    public void FromVegas(Vegas vegas)
    {
        V = vegas;
        string auto = Environment.GetEnvironmentVariable("RVM_TESTS");      // tikai automātiskai pārbaudei
        string path = auto, name = "";
        if (path == null)
        {
            OpenFileDialog d = new OpenFileDialog();
            d.Title = "Izvēlies vegas.txt no rezultātu mapes";
            d.Filter = "Rakstu vietu meistars (vegas.txt)|*.txt";
            try
            {
                string last = File.ReadAllText(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RakstuVietuMeistars\\pedejais.txt"), Encoding.UTF8).Trim();
                d.InitialDirectory = Path.GetDirectoryName(last);
                d.FileName = Path.GetFileName(last);
            }
            catch { }
            if (d.ShowDialog() != DialogResult.OK) return;
            path = d.FileName;
        }
        List<Item> items = new List<Item>();
        string[] lines = File.ReadAllLines(path, Encoding.UTF8);
        if (lines.Length == 0 || !lines[0].StartsWith("RVM1\t")) { MessageBox.Show("Šis nav Rakstu vietu meistara fails (vegas.txt)."); return; }
        name = lines[0].Split('\t')[1];
        for (int i = 1; i < lines.Length; i++)
        {
            string[] p = lines[i].Split('\t');
            if (p.Length < 5) continue;
            Item it = new Item();
            it.Kind = p[0]; it.Title = p[3]; it.Text = p[4];
            it.A = double.Parse(p[1], CultureInfo.InvariantCulture);
            it.Z = double.Parse(p[2], CultureInfo.InvariantCulture);
            items.Add(it);
        }
        List<Map> maps = FindMaps(name);
        bool texts = true, marks = true, clips = true;
        if (auto == null && !Ask(name, items, maps, ref texts, ref marks, ref clips)) return;
        if (maps.Count == 0)
        {
            Map m = new Map();
            m.Start = V.Transport.CursorPosition.ToMilliseconds() / 1000; m.Len = 1e9; m.Offset = 0; m.Rate = 1;
            maps.Add(m);
        }
        PlugInNode gen = texts ? Generator() : null;
        int nt = 0, nm = 0, nr = 0, bad = 0;
        using (UndoBlock u = new UndoBlock("Rakstu vietu meistars"))
        {
            VideoTrack track = null;
            foreach (Item it in items)
                foreach (Map m in maps)
                {
                    double a = m.Start + (it.A - m.Offset) / m.Rate, z = m.Start + (it.Z - m.Offset) / m.Rate;
                    bool startsHere = a >= m.Start - 0.001 && a < m.Start + m.Len;
                    a = Math.Max(a, m.Start); z = Math.Min(z, m.Start + m.Len);
                    if (it.Kind == "RV")
                    {
                        if (marks && startsHere) { V.Project.Markers.Add(new Marker(T(a), it.Title)); nm++; }
                        continue;
                    }
                    if (z - a < 0.3) continue;
                    if (it.Kind == "RAKSTVIETA")
                    {
                        if (gen == null) continue;
                        try
                        {
                            if (track == null)
                            {
                                track = new VideoTrack(V.Project, 0, "Rakstvietas");
                                V.Project.Tracks.Add(track);
                            }
                            AddText(track, gen, it, a, z - a);
                            nt++;
                        }
                        catch (Exception e) { bad++; if (auto != null) File.AppendAllText(auto + ".log", e + "\r\n"); }
                    }
                    else if (clips) { V.Project.Regions.Add(new ScriptPortal.Vegas.Region(T(a), T(z - a), (it.Kind == "REEL" ? "Reel: " : "Intro: ") + it.Title)); nr++; }
                }
        }
        string msg = "Teksti: " + nt + "\nMarķieri: " + nm + "\nIntro/reelu reģioni: " + nr;
        if (bad > 0) msg += "\nNeizdevās izveidot tekstus: " + bad + ". Izmanto rakstvietas.srt (File > Import).";
        if (texts && gen == null) msg += "\nNav atrasts Titles & Text ģenerators. Izmanto rakstvietas.srt.";
        if (auto == null) MessageBox.Show(msg, "Rakstu vietu meistars");
        else { File.AppendAllText(auto + ".log", msg + "\r\n"); foreach (Map m in maps) File.AppendAllText(auto + ".log", string.Format("map {0} {1} {2} {3}\r\n", m.Start, m.Len, m.Offset, m.Rate)); }
    }

    Timecode T(double s) { return Timecode.FromMilliseconds(s * 1000); }

    // Kur šis ieraksts atrodas laika līnijā (arī ja tas ir sagriezts vai pārvietots). Var iepriekš iezīmēt vajadzīgos klipus.
    List<Map> FindMaps(string name)
    {
        List<Map> byName = new List<Map>(), sel = new List<Map>();
        string stem = Path.GetFileNameWithoutExtension(name).ToLower();
        foreach (Track t in V.Project.Tracks)
            foreach (TrackEvent e in t.Events)
            {
                Take k = e.ActiveTake;
                if (k == null || k.Media == null || k.Media.IsGenerated()) continue;
                Map m = new Map();
                m.Start = e.Start.ToMilliseconds() / 1000; m.Len = e.Length.ToMilliseconds() / 1000;
                m.Offset = k.Offset.ToMilliseconds() / 1000; m.Rate = e.PlaybackRate;
                if (Path.GetFileNameWithoutExtension(k.Media.FilePath).ToLower() == stem) AddMap(byName, m);
                if (e.Selected) AddMap(sel, m);
            }
        return byName.Count > 0 ? byName : sel;
    }

    void AddMap(List<Map> L, Map m)
    {
        foreach (Map x in L) if (Math.Abs(x.Start - m.Start) < 0.1 && Math.Abs(x.Offset - m.Offset) < 0.1) return;
        L.Add(m);
    }

    PlugInNode Generator()
    {
        foreach (string id in new string[] { "{Svfx:com.vegascreativesoftware:titlesandtext}", "{Svfx:com.borisfx:titlesandtext}" })
        {
            PlugInNode n = V.Generators.GetChildByUniqueID(id);
            if (n != null) return n;
        }
        return Search(V.Generators);
    }

    PlugInNode Search(PlugInNode r)
    {
        foreach (PlugInNode n in r)
        {
            if (n.IsContainer) { PlugInNode x = Search(n); if (x != null) return x; }
            else if (n.Name != null && n.Name.IndexOf("Titles & Text", StringComparison.OrdinalIgnoreCase) >= 0) return n;
        }
        return null;
    }

    void AddText(VideoTrack track, PlugInNode gen, Item it, double a, double len)
    {
        Media media = new Media(gen);
        OFXEffect fx = media.Generator.OFXEffect;
        OFXStringParameter p = (OFXStringParameter)fx.FindParameterByName("Text");
        using (RichTextBox box = new RichTextBox())
        {
            double aspect = (double)V.Project.Video.Width / V.Project.Video.Height;
            int cols = aspect >= 1.2 ? 80 : aspect >= 0.9 ? 30 : 22;            // 16:9, 1:1, 9:16
            box.Font = new Font("Arial", (float)Math.Round(650.0 / cols * aspect / 1.778, 1));
            box.Font = new Font(box.Font, FontStyle.Bold);
            box.Text = aspect >= 1.2 ? it.Text.Replace('|', '\n') : Wrap(it.Text.Replace('|', ' '), cols);
            box.SelectAll();
            box.SelectionAlignment = aspect >= 1.2 ? HorizontalAlignment.Left : HorizontalAlignment.Center;
            p.Value = box.Rtf;
        }
        OFXDouble2DParameter at = fx.FindParameterByName("Location") as OFXDouble2DParameter;
        if (at != null && V.Project.Video.Width >= 1.2 * V.Project.Video.Height)
        {
            OFXDouble2D q = at.Value; q.X = 0.5; q.Y = 0.1; at.Value = q;       // apakšā, kā RV veidnē
        }
        fx.AllParametersChanged();
        VideoEvent ev = track.AddVideoEvent(T(a), T(len));
        ev.AddTake(media.GetVideoStreamByIndex(0), true, it.Text.Split('|')[0]);
    }

    string Wrap(string s, int cols)
    {
        StringBuilder b = new StringBuilder();
        int n = 0;
        foreach (string w in s.Split(' '))
        {
            if (n > 0 && n + w.Length > cols) { b.Append('\n'); n = 0; }
            else if (n > 0) { b.Append(' '); n++; }
            b.Append(w); n += w.Length;
        }
        return b.ToString();
    }

    bool Ask(string name, List<Item> items, List<Map> maps, ref bool texts, ref bool marks, ref bool clips)
    {
        Form f = new Form();
        f.Text = "Rakstu vietu meistars"; f.ClientSize = new Size(460, 230); f.FormBorderStyle = FormBorderStyle.FixedDialog;
        f.StartPosition = FormStartPosition.CenterScreen; f.MaximizeBox = false;
        Label l = new Label();
        l.SetBounds(16, 12, 430, 70);
        l.Text = name + "\n" + (maps.Count > 0 ? "Atrasts laika līnijā (klipi: " + maps.Count + "). Laiki tiks pieskaņoti klipiem."
            : "Šāda faila laika līnijā nav. Sākums būs kursora vieta. Ja video ir citā failā, aizver šo, iezīmē to klipu un palaid vēlreiz.");
        CheckBox a = new CheckBox(), b = new CheckBox(), c = new CheckBox();
        a.SetBounds(16, 88, 430, 24); a.Text = "Rakstvietu teksti jaunā celiņā"; a.Checked = true;
        b.SetBounds(16, 114, 430, 24); b.Text = "Marķieri pie rakstvietām"; b.Checked = true;
        c.SetBounds(16, 140, 430, 24); c.Text = "Intro un reelu reģioni"; c.Checked = true;
        Button ok = new Button(), no = new Button();
        ok.SetBounds(240, 182, 100, 32); ok.Text = "Importēt"; ok.DialogResult = DialogResult.OK;
        no.SetBounds(346, 182, 100, 32); no.Text = "Atcelt"; no.DialogResult = DialogResult.Cancel;
        f.Controls.AddRange(new Control[] { l, a, b, c, ok, no });
        f.AcceptButton = ok; f.CancelButton = no;
        bool r = f.ShowDialog() == DialogResult.OK;
        texts = a.Checked; marks = b.Checked; clips = c.Checked;
        return r;
    }
}
