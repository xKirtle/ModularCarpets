using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading;
using UnityEngine;

namespace Carpets
{
    /// <summary>One carpet colour: a crafting material and the four colours that fill a pattern's roles.</summary>
    internal sealed class Palette
    {
        public string Id;
        public string Item;      // item prefab whose colour this is (and which dyes the recipe)
        public string Label;
        public Color[] Roles;    // ground, deep, motif, accent (sRGB values)
    }

    /// <summary>
    /// Paints carpet textures when the game loads. The bundle holds, per pattern and piece kind, a
    /// mask of colour roles ("carpet_&lt;pattern&gt;__&lt;kind&gt;", R8: code = role * 64 + shade_level,
    /// shade = level / 32) and one fibre texture per pattern ("carpet_&lt;pattern&gt;__noise", value /
    /// 255 + 0.5). A palette fills the roles in, so the bundle holds each pattern once instead of
    /// once per colour. Mirrors colourise() in carpets/make_carpets.py.
    /// </summary>
    internal static class CarpetPainter
    {
        public static readonly List<Palette> Palettes = new List<Palette>();

        /// <summary>1 = full mask resolution (256 px/m), 2 = half (128 px/m, a quarter of the memory).</summary>
        public static int Downscale = 2;

        private static readonly Dictionary<string, Texture2D> Masks = new Dictionary<string, Texture2D>();
        private static readonly Dictionary<string, byte[]> Noise = new Dictionary<string, byte[]>();
        private static readonly Dictionary<string, Material> Cache = new Dictionary<string, Material>();
        private static Material _base;
        private static Texture2D _flatNormal;

        public static void Init(IEnumerable<Texture2D> masks, Material baseMaterial, string palettesText)
        {
            _base = baseMaterial;
            _flatNormal = CreateFlatNormalMap();
            foreach (Texture2D t in masks)
                Masks[t.name] = t;
            Palettes.Clear();
            Palettes.AddRange(ParsePalettes(palettesText));
        }

        public static IEnumerable<string> Patterns =>
            Masks.Keys.Where(n => n.EndsWith("__noise")).Select(n => n.Substring("carpet_".Length, n.Length - "carpet_".Length - "__noise".Length));

        public static bool HasMask(string pattern, string kind) => Masks.ContainsKey(MaskName(pattern, kind));

        /// <summary>Wall-clock seconds spent painting (worker threads) and uploading (main thread).</summary>
        public static double ReadSeconds, PaintSeconds, UploadSeconds;

        public static Material Get(string pattern, string kind, int colour)
        {
            if (!Cache.TryGetValue(Key(pattern, kind, colour), out Material material) || material == null)
            {
                PaintAll(new[] { new Job(pattern, kind, colour) });
                material = Cache[Key(pattern, kind, colour)];
            }
            return material;
        }

        /// <summary>
        /// Paints every look not painted yet, spread over all CPU cores. Unity's API is main-thread
        /// only, so the main thread reads the masks, the workers paint, build the mipmaps and
        /// DXT1-compress them (pure C#), and the main thread uploads the finished textures. Works in
        /// batches to bound the memory held by finished-but-not-uploaded textures.
        /// </summary>
        public static void PaintAll(IEnumerable<Job> jobs)
        {
            List<Job> todo = jobs.Where(j => !Cache.ContainsKey(Key(j.Pattern, j.Kind, j.Colour)))
                                 .GroupBy(j => Key(j.Pattern, j.Kind, j.Colour)).Select(g => g.First()).ToList();
            const int batch = 240;
            for (int start = 0; start < todo.Count; start += batch)
            {
                List<Job> part = todo.GetRange(start, Math.Min(batch, todo.Count - start));
                var prep = System.Diagnostics.Stopwatch.StartNew();
                var raw = new Dictionary<string, byte[]>();     // one copy per mask, shared by its colours
                foreach (Job job in part)                       // main thread: Unity calls
                {
                    string name = MaskName(job.Pattern, job.Kind);
                    Texture2D mask = Masks[name];
                    if (!raw.TryGetValue(name, out job.Codes))
                        raw[name] = job.Codes = mask.GetRawTextureData();
                    job.Width = mask.width;
                    job.Height = mask.height;
                    job.Noise = NoiseOf(job.Pattern);
                }
                ReadSeconds += prep.Elapsed.TotalSeconds;

                var timer = System.Diagnostics.Stopwatch.StartNew();
                RunOnAllCores(part, Math.Max(1, Downscale));
                PaintSeconds += timer.Elapsed.TotalSeconds;

                timer = System.Diagnostics.Stopwatch.StartNew();
                foreach (Job job in part)                       // main thread: upload
                {
                    Palette palette = Palettes[job.Colour];
                    var tex = new Texture2D(job.OutWidth, job.OutHeight, TextureFormat.DXT1, job.MipCount, false)
                    {
                        name = $"carpet_{job.Pattern}__{job.Kind}__{palette.Id}",
                        wrapModeU = TextureWrapMode.Clamp,      // side borders stay at the edges
                        wrapModeV = TextureWrapMode.Repeat,     // stair runners repeat the tile 1.5x
                        anisoLevel = 4,
                        filterMode = FilterMode.Trilinear,
                    };
                    tex.LoadRawTextureData(job.Dxt);
                    tex.Apply(false, true);                     // upload, then drop the CPU copy
                    var material = new Material(_base) { name = tex.name };
                    material.SetTexture("_MainTex", tex);
                    material.SetTexture("_BumpMap", _flatNormal);
                    Cache[Key(job.Pattern, job.Kind, job.Colour)] = material;
                    job.Codes = job.Noise = job.Dxt = null;
                }
                UploadSeconds += timer.Elapsed.TotalSeconds;
            }
        }

        /// <summary>Threads used by the last paint (for the log).</summary>
        public static int Threads;

        /// <summary>
        /// Renders the jobs on one dedicated thread per core, taking jobs from a shared counter.
        /// Dedicated threads rather than Parallel.For: Unity's Mono thread pool can ramp up slowly.
        /// </summary>
        private static void RunOnAllCores(List<Job> part, int s)
        {
            int next = -1;
            Exception failure = null;
            ThreadStart work = () =>
            {
                try
                {
                    var scratch = new Scratch();
                    int i;
                    while (failure == null && (i = System.Threading.Interlocked.Increment(ref next)) < part.Count)
                        Render(part[i], s, scratch);
                }
                catch (Exception e) { failure = e; }
            };
            Threads = Math.Max(1, Math.Min(Environment.ProcessorCount, part.Count));
            var threads = new Thread[Threads];
            for (int t = 0; t < threads.Length; t++)
            {
                threads[t] = new Thread(work) { IsBackground = true, Name = "CarpetPainter" };
                threads[t].Start();
            }
            foreach (Thread thread in threads)
                thread.Join();
            if (failure != null)
                throw new InvalidOperationException("Painting carpets failed", failure);
        }

        /// <summary>One look to paint: a pattern's mask for a piece kind, in one colour.</summary>
        internal sealed class Job
        {
            public readonly string Pattern, Kind;
            public readonly int Colour;
            internal byte[] Codes, Noise, Dxt;
            internal int Width, Height, OutWidth, OutHeight, MipCount;

            public Job(string pattern, string kind, int colour)
            {
                Pattern = pattern;
                Kind = kind;
                Colour = colour;
            }
        }

        private static string Key(string pattern, string kind, int colour) => $"{pattern}|{kind}|{colour}";

        private static string MaskName(string pattern, string kind) => $"carpet_{pattern}__{kind}";

        /// <summary>Worker thread: colours, mipmaps and DXT1 blocks for one job. No Unity API here.</summary>
        private static void Render(Job job, int s, Scratch scratch)
        {
            // Code -> colour (role colour x shade), 0..255 per channel.
            Palette palette = Palettes[job.Colour];
            float[] lut = scratch.Lut;
            for (int code = 0; code < 256; code++)
            {
                Color role = palette.Roles[code >> 6];
                float shade = (code & 63) / 32f * 255f;
                lut[code * 3] = role.r * shade;
                lut[code * 3 + 1] = role.g * shade;
                lut[code * 3 + 2] = role.b * shade;
            }

            // Paint at mask resolution, averaging s x s blocks into each output pixel. The noise is
            // 256 px wide (checked by the build), so x wraps with & 255.
            byte[] codes = job.Codes, noise = job.Noise;
            int w = job.Width, ow = w / s, oh = job.Height / s;
            int nh = noise.Length / 256;
            float norm = 1f / (s * s);
            byte[] level = scratch.Level(ow * oh * 3);
            for (int oy = 0; oy < oh; oy++)
            {
                for (int ox = 0; ox < ow; ox++)
                {
                    float r = 0f, g = 0f, b = 0f;
                    for (int y = oy * s; y < oy * s + s; y++)
                    {
                        int row = y * w, nrow = (y % nh) * 256;
                        for (int x = ox * s; x < ox * s + s; x++)
                        {
                            int c = codes[row + x] * 3;
                            float k = Fibre[noise[nrow + (x & 255)]];
                            r += lut[c] * k;
                            g += lut[c + 1] * k;
                            b += lut[c + 2] * k;
                        }
                    }
                    int o = (oy * ow + ox) * 3;
                    level[o] = Byte(r * norm);
                    level[o + 1] = Byte(g * norm);
                    level[o + 2] = Byte(b * norm);
                }
            }

            // Full mip chain (box filter), each level DXT1-compressed straight into the job's data.
            int size = 0, mips = 0;
            for (int lw = ow, lh = oh; ; lw = Math.Max(1, lw / 2), lh = Math.Max(1, lh / 2))
            {
                size += Dxt1.Size(lw, lh);
                mips++;
                if (lw == 1 && lh == 1)
                    break;
            }
            job.OutWidth = ow;
            job.OutHeight = oh;
            job.MipCount = mips;
            job.Dxt = new byte[size];
            byte[] other = scratch.Other(ow * oh * 3 / 4 + 3);
            for (int lw = ow, lh = oh, at = 0; ; )
            {
                at += Dxt1.Encode(level, lw, lh, job.Dxt, at, scratch.Block, scratch.Pal);
                if (lw == 1 && lh == 1)
                    break;
                HalfSize(level, lw, lh, other, out lw, out lh);
                byte[] t = level; level = other; other = t;
            }
        }

        /// <summary>
        /// Per-thread buffers, reused from job to job: Unity's garbage collector stops every thread
        /// and scans the whole game heap, so the workers allocate as little as they can.
        /// </summary>
        private sealed class Scratch
        {
            public readonly float[] Lut = new float[256 * 3];
            public readonly int[] Block = new int[48];
            public readonly int[] Pal = new int[6];
            private byte[] _level = new byte[0], _other = new byte[0];

            public byte[] Level(int n) => _level.Length >= n ? _level : _level = new byte[n];
            public byte[] Other(int n) => _other.Length >= n ? _other : _other = new byte[n];
        }

        /// <summary>Fibre brightness for a noise value: value / 255 + 0.5.</summary>
        private static readonly float[] Fibre = Enumerable.Range(0, 256).Select(v => v / 255f + 0.5f).ToArray();

        private static void HalfSize(byte[] src, int w, int h, byte[] dst, out int nw, out int nh)
        {
            nw = Math.Max(1, w / 2);
            nh = Math.Max(1, h / 2);
            for (int y = 0; y < nh; y++)
            {
                int y0 = Math.Min(y * 2, h - 1), y1 = Math.Min(y * 2 + 1, h - 1);
                for (int x = 0; x < nw; x++)
                {
                    int x0 = Math.Min(x * 2, w - 1), x1 = Math.Min(x * 2 + 1, w - 1);
                    for (int c = 0; c < 3; c++)
                        dst[(y * nw + x) * 3 + c] = (byte)((src[(y0 * w + x0) * 3 + c] + src[(y0 * w + x1) * 3 + c] +
                                                            src[(y1 * w + x0) * 3 + c] + src[(y1 * w + x1) * 3 + c] + 2) >> 2);
                }
            }
        }

        private static byte[] NoiseOf(string pattern)
        {
            if (!Noise.TryGetValue(pattern, out byte[] data))
                Noise[pattern] = data = Masks.TryGetValue(MaskName(pattern, "noise"), out Texture2D t)
                    ? t.GetRawTextureData()
                    : Enumerable.Repeat((byte)128, 256).ToArray();
            return data;
        }

        private static byte Byte(float v) => (byte)(v < 0f ? 0 : v > 255f ? 255 : v + 0.5f);

        /// <summary>palettes.txt: "id item label... ground deep motif accent" (hex), # comments.</summary>
        private static IEnumerable<Palette> ParsePalettes(string text)
        {
            foreach (string raw in text.Split('\n'))
            {
                string line = raw.Split('#')[0].Trim();
                if (line.Length == 0)
                    continue;
                string[] t = line.Split(new[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
                if (t.Length < 7)
                    throw new FormatException($"palettes.txt: bad line '{raw.Trim()}'");
                yield return new Palette
                {
                    Id = t[0],
                    Item = t[1],
                    Label = string.Join(" ", t.Skip(2).Take(t.Length - 6)),
                    Roles = t.Skip(t.Length - 4).Select(Hex).ToArray(),
                };
            }
        }

        private static Color Hex(string h) => new Color(
            int.Parse(h.Substring(0, 2), NumberStyles.HexNumber) / 255f,
            int.Parse(h.Substring(2, 2), NumberStyles.HexNumber) / 255f,
            int.Parse(h.Substring(4, 2), NumberStyles.HexNumber) / 255f);

        private static Texture2D CreateFlatNormalMap()
        {
            var tex = new Texture2D(4, 4, TextureFormat.RGBA32, false, true) { name = "carpet_flat_normal" };
            tex.SetPixels(Enumerable.Repeat(new Color(0.5f, 0.5f, 1f, 1f), 16).ToArray());
            tex.Apply(false, true);
            return tex;
        }
    }
}
