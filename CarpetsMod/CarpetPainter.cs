using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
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

        public static Material Get(string pattern, string kind, int colour)
        {
            string key = $"{pattern}|{kind}|{colour}";
            if (Cache.TryGetValue(key, out Material material) && material != null)
                return material;
            material = new Material(_base) { name = $"carpet_{pattern}__{kind}__{Palettes[colour].Id}" };
            material.SetTexture("_MainTex", Paint(pattern, kind, Palettes[colour]));
            material.SetTexture("_BumpMap", _flatNormal);
            Cache[key] = material;
            return material;
        }

        private static string MaskName(string pattern, string kind) => $"carpet_{pattern}__{kind}";

        private static Texture2D Paint(string pattern, string kind, Palette palette)
        {
            Texture2D mask = Masks[MaskName(pattern, kind)];
            byte[] codes = mask.GetRawTextureData();
            byte[] noise = NoiseOf(pattern);
            int w = mask.width, h = mask.height;
            int nw = 256, nh = noise.Length / 256;

            var roles = new Vector3[4];
            for (int r = 0; r < 4; r++)
                roles[r] = new Vector3(palette.Roles[r].r, palette.Roles[r].g, palette.Roles[r].b) * 255f;

            // Paint at mask resolution, averaging s x s blocks into each output pixel.
            int s = Mathf.Max(1, Downscale), ow = w / s, oh = h / s;
            float norm = 1f / (s * s);
            var pixels = new Color32[ow * oh];
            for (int oy = 0; oy < oh; oy++)
            {
                for (int ox = 0; ox < ow; ox++)
                {
                    Vector3 sum = Vector3.zero;
                    for (int y = oy * s; y < oy * s + s; y++)
                    {
                        int row = y * w, nrow = (y % nh) * nw;
                        for (int x = ox * s; x < ox * s + s; x++)
                        {
                            int code = codes[row + x];
                            sum += roles[code >> 6] * ((code & 63) / 32f * (noise[nrow + x % nw] / 255f + 0.5f));
                        }
                    }
                    sum *= norm;
                    pixels[oy * ow + ox] = new Color32(Byte(sum.x), Byte(sum.y), Byte(sum.z), 255);
                }
            }

            var tex = new Texture2D(ow, oh, TextureFormat.RGB24, true, false)   // RGB compresses to DXT1
            {
                name = $"carpet_{pattern}__{kind}__{palette.Id}",
                wrapModeU = TextureWrapMode.Clamp,     // side borders stay at the edges
                wrapModeV = TextureWrapMode.Repeat,    // stair runners repeat the tile 1.5x
                anisoLevel = 4,
                filterMode = FilterMode.Trilinear,
            };
            tex.SetPixels32(pixels);
            tex.Apply(true, false);
            tex.Compress(true);
            tex.Apply(false, true);                    // upload, then drop the CPU copy
            return tex;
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
