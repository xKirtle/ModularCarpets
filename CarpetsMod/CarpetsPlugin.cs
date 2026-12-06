using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using BepInEx;
using BepInEx.Configuration;
using HarmonyLib;
using Jotunn.Configs;
using Jotunn.Entities;
using Jotunn.Managers;
using Jotunn.Utils;
using UnityEngine;

namespace Carpets
{
    /// <summary>
    /// Adds modular carpet pieces to the hammer: every pattern in every colour, each as the full
    /// set of piece kinds, one hammer tab per pattern. Every combination is its own prefab, so
    /// schematic / blueprint mods (which record pieces by prefab name) keep colours intact.
    ///
    /// The embedded AssetBundle holds one prefab per mesh (2x2 / 4x2 floor, stair runner) and,
    /// per pattern, one colour-role mask per piece kind; <see cref="CarpetPainter"/> paints them in
    /// each colour of designs/palettes.txt when the game loads. A colour's recipe adds a little of
    /// the material it comes from. A piece is made by cloning the vanilla straw rug and swapping in
    /// our model, collider and snap points, so health, comfort, burning, sounds and effects behave
    /// exactly like a vanilla rug.
    /// </summary>
    [BepInPlugin(PluginGuid, PluginName, PluginVersion)]
    [BepInDependency(Jotunn.Main.ModGuid)]
    [NetworkCompatibility(CompatibilityLevel.EveryoneMustHaveMod, VersionStrictness.Minor)]
    internal class CarpetsPlugin : BaseUnityPlugin
    {
        public const string PluginGuid = "modularcarpets.valheim";
        public const string PluginName = "Modular Carpets";
        public const string PluginVersion = "0.2.0";

        private const string BundleResource = "carpets";
        private const string PalettesResource = "palettes.txt";
        private const string TemplatePrefab = "rug_straw";
        private const string BaseItem = "LeatherScraps";
        private const int IconSize = 64;

        private sealed class Variant
        {
            public readonly string Asset;    // mesh prefab in the bundle
            public readonly string Kind;     // mask kind, see KINDS in make_carpets.py
            public readonly string Label;
            public readonly int Scraps;      // base recipe: leather scraps

            public Variant(string asset, string kind, string label, int scraps)
            {
                Asset = asset;
                Kind = kind;
                Label = label;
                Scraps = scraps;
            }
        }

        // Order = order within a colour in the hammer tab.
        private static readonly Variant[] Variants =
        {
            new Variant("Carpet_Floor_2x2", "straight", "carpet", 4),
            new Variant("Carpet_Floor_2x2", "end", "carpet end", 4),
            new Variant("Carpet_Floor_2x2", "corner", "carpet corner", 4),
            new Variant("Carpet_Floor_2x2", "tee", "carpet T-junction", 4),
            new Variant("Carpet_Floor_2x2", "cross", "carpet crossing", 4),
            // Modular pieces: combine them to build carpets of any width.
            new Variant("Carpet_Floor_2x2", "edge", "carpet edge", 4),
            new Variant("Carpet_Floor_2x2", "outer_corner", "carpet outer corner", 4),
            // edge + inner-corner square; left/right as seen from the border, looking into the carpet
            new Variant("Carpet_Floor_2x2", "edge_inner_se", "carpet edge, inner corner left", 4),
            new Variant("Carpet_Floor_2x2", "edge_inner_ne", "carpet edge, inner corner right", 4),
            new Variant("Carpet_Floor_2x2", "fill", "carpet fill", 4),
            new Variant("Carpet_Floor_2x2", "fill_inner", "carpet fill, inner corner", 4),
            new Variant("Carpet_Floor_4x2", "reducer", "wide-to-narrow reducer", 8),
            new Variant("Carpet_Stair", "straight", "stair runner", 6),
            // left/right as seen walking up the stairs (stairs can't be mirrored by rotation)
            new Variant("Carpet_Stair", "edge_mirror", "stair runner, left edge", 6),
            new Variant("Carpet_Stair", "edge", "stair runner, right edge", 6),
            new Variant("Carpet_Stair", "fill", "stair runner, fill", 6),
        };

        // Hammer tab order; patterns not listed here follow alphabetically.
        private static readonly string[] PatternOrder = { "jute", "twill", "tartan", "crosses", "kilim", "jarl", "selbu", "peel", "hail", "cabin", "medallion" };

        private AssetBundle _bundle;
        private ConfigEntry<bool> _fullResolution;

        private void Awake()
        {
            _bundle = LoadEmbeddedBundle(BundleResource);
            if (_bundle == null)
            {
                Logger.LogError($"Embedded AssetBundle '{BundleResource}' not found");
                return;
            }
            _fullResolution = Config.Bind("Graphics", "Full resolution textures", false,
                "Paint carpets at 256 px per metre instead of 128. Uses four times the video memory " +
                "(about 240 MB instead of 60 MB for all carpets). Takes effect after a restart.");
            PrefabManager.OnVanillaPrefabsAvailable += AddPieces;
            new Harmony(PluginGuid).PatchAll(typeof(CarpetsPlugin).Assembly);
        }

        private void AddPieces()
        {
            PrefabManager.OnVanillaPrefabsAvailable -= AddPieces;

            GameObject template = PrefabManager.Instance.GetPrefab(TemplatePrefab);
            if (template == null)
            {
                Logger.LogError($"Vanilla template '{TemplatePrefab}' not found");
                return;
            }
            var timer = Stopwatch.StartNew();
            CarpetPainter.Downscale = _fullResolution.Value ? 1 : 2;
            CarpetPainter.Init(_bundle.LoadAllAssets<Texture2D>(),
                template.GetComponentInChildren<MeshRenderer>(true).sharedMaterial,
                ReadEmbeddedText(PalettesResource));
            double initSeconds = timer.Elapsed.TotalSeconds;

            var patterns = CarpetPainter.Patterns
                .OrderBy(p => System.Array.IndexOf(PatternOrder, p) < 0 ? int.MaxValue : System.Array.IndexOf(PatternOrder, p))
                .ThenBy(p => p).ToList();
            CarpetPainter.PaintAll(
                from pattern in patterns
                from colour in Enumerable.Range(0, CarpetPainter.Palettes.Count)
                from variant in Variants
                where CarpetPainter.HasMask(pattern, variant.Kind)
                select new CarpetPainter.Job(pattern, variant.Kind, colour));
            Logger.LogInfo($"Carpet textures: bundle {initSeconds:0.00} s, read masks {CarpetPainter.ReadSeconds:0.00} s, " +
                           $"paint {CarpetPainter.PaintSeconds:0.00} s on {CarpetPainter.Threads} threads, upload {CarpetPainter.UploadSeconds:0.00} s");
            double piecesStart = timer.Elapsed.TotalSeconds;
            int count = 0;
            foreach (string pattern in patterns)
            {
                for (int colour = 0; colour < CarpetPainter.Palettes.Count; colour++)
                {
                    foreach (Variant variant in Variants)
                    {
                        if (!CarpetPainter.HasMask(pattern, variant.Kind))
                        {
                            Logger.LogWarning($"Pattern '{pattern}' has no '{variant.Kind}' mask; skipping {variant.Label}");
                            continue;
                        }
                        if (AddPiece(template, variant, pattern, colour))
                            count++;
                    }
                }
            }
            Logger.LogInfo($"Registered {count} carpet pieces ({patterns.Count} patterns x {CarpetPainter.Palettes.Count} colours) " +
                           $"in {timer.Elapsed.TotalSeconds:0.0} s (pieces and icons {timer.Elapsed.TotalSeconds - piecesStart:0.00} s)");
        }

        /// <summary>Prefix of every piece's prefab name, unique to this mod.</summary>
        public const string PrefabPrefix = "ModularCarpets_";

        /// <summary>
        /// e.g. "ModularCarpets_Floor_2x2_straight_jarl_redjute". Worlds and schematics store pieces
        /// by this name: never change it for a released piece, or placed carpets disappear.
        /// </summary>
        private static string PrefabName(Variant variant, string pattern, Palette palette) =>
            $"{PrefabPrefix}{variant.Asset.Substring("Carpet_".Length)}_{variant.Kind}_{pattern}_{palette.Id}";

        private bool AddPiece(GameObject template, Variant variant, string pattern, int colour)
        {
            var source = _bundle.LoadAsset<GameObject>(variant.Asset);
            if (source == null)
            {
                Logger.LogError($"Prefab '{variant.Asset}' missing from bundle");
                return false;
            }
            Palette palette = CarpetPainter.Palettes[colour];

            // Prefab names are saved in worlds and schematics: renaming one makes placed pieces vanish.
            GameObject prefab = PrefabManager.Instance.CreateClonedPrefab(
                PrefabName(variant, pattern, palette), template);

            // Replace the straw rug's model and collider with ours.
            foreach (Transform child in prefab.transform.Cast<Transform>().ToList())
                DestroyImmediate(child.gameObject);
            foreach (Transform child in source.transform)
            {
                GameObject copy = Instantiate(child.gameObject, prefab.transform, false);
                copy.name = child.name;
            }

            var renderer = prefab.transform.Find("model").GetComponent<MeshRenderer>();
            renderer.sharedMaterial = CarpetPainter.Get(pattern, variant.Kind, colour);

            // The vanilla rug's LODGroup pointed at the renderer we just removed.
            LODGroup lod = prefab.GetComponent<LODGroup>();
            if (lod != null)
                lod.SetLODs(new[] { new LOD(0.02f, new Renderer[] { renderer }) });

            var requirements = new[] { new RequirementConfig(BaseItem, variant.Scraps, 0, true) };
            if (palette.Item != BaseItem)
                requirements = requirements.Append(new RequirementConfig(palette.Item, DyeAmount(variant.Scraps), 0, true)).ToArray();

            var config = new PieceConfig
            {
                Name = $"{Title(pattern)} {variant.Label} ({palette.Label.ToLowerInvariant()})",
                Description = $"A {pattern.Replace('_', ' ')} {variant.Label} in {palette.Label.ToLowerInvariant()} colours.",
                PieceTable = "Hammer",
                Category = $"{PluginName} - {Title(pattern)}",
                CraftingStation = "piece_workbench",
                Requirements = requirements,
            };
            Sprite icon = RenderManager.Instance.Render(new RenderManager.RenderRequest(prefab)
            {
                Rotation = RenderManager.IsometricRotation,
                Width = IconSize,
                Height = IconSize,
                UseCache = true,                 // keyed by prefab name and this plugin's version
                TargetPlugin = Info.Metadata,
            });
            if (icon != null)
                config.Icon = icon;

            PieceManager.Instance.AddPiece(new CustomPiece(prefab, false, config));
            return true;
        }

        /// <summary>Colour material per piece: 1 for 2x2 pieces, 2 for the reducer and stair runners.</summary>
        private static int DyeAmount(int scraps) => (scraps + 3) / 4;

        // Load from a byte copy, not from the resource stream: a chunk-compressed bundle reads its
        // stream lazily, and a stream that is already closed crashed Unity (bogus allocation size).
        private static AssetBundle LoadEmbeddedBundle(string resourceName)
        {
            byte[] bytes = ReadEmbedded(resourceName);
            return bytes == null ? null : AssetBundle.LoadFromMemory(bytes);
        }

        private static string ReadEmbeddedText(string resourceName) =>
            System.Text.Encoding.UTF8.GetString(ReadEmbedded(resourceName) ?? new byte[0]);

        private static byte[] ReadEmbedded(string resourceName)
        {
            using (Stream stream = typeof(CarpetsPlugin).Assembly.GetManifestResourceStream(resourceName))
            {
                if (stream == null)
                    return null;
                var bytes = new byte[stream.Length];
                int read = 0;
                while (read < bytes.Length)
                {
                    int n = stream.Read(bytes, read, bytes.Length - read);
                    if (n <= 0)
                        break;
                    read += n;
                }
                return bytes;
            }
        }

        private static string Title(string pattern) =>
            CultureInfo.InvariantCulture.TextInfo.ToTitleCase(pattern.Replace('_', ' '));
    }
}
